from __future__ import annotations

import asyncio
import math
import random
import time
from pathlib import Path

from .client import EngineClient, log
from .world import World

FIRMWARE = "sim-devices/0.1.0"
ASSETS = Path(__file__).resolve().parent.parent / "assets" / "fridge"
NULL_SUBCARRIERS = {0, *range(27, 38)}


class SimDevice:
    kind = ""
    ingest = ""
    capabilities: tuple[str, ...] = ()
    interval = 1.0

    def __init__(self, device_id: str, room: str, label: str | None = None, seed: int = 1):
        self.id = device_id
        self.room = room
        self.label = label or f"Simulated {self.kind} ({room})"
        self.rng = random.Random(seed)
        self.sent = 0
        self.errors = 0

    def registration(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
            "firmware": FIRMWARE,
            "capabilities": list(self.capabilities),
            "ip": "127.0.0.1",
            "simulated": True,
        }

    def payload(self, world: World, t: float) -> dict | None:
        raise NotImplementedError

    async def send(self, client: EngineClient, world: World, t: float) -> int:
        body = self.payload(world, t)
        if body is None:
            return 200
        body["device"] = self.id
        return await client.ingest(self.ingest, body)

    async def run(self, client: EngineClient, world: World, t0: float, stop: asyncio.Event) -> None:
        await client.register(self.registration())
        while not stop.is_set():
            t = time.monotonic() - t0
            code = await self.send(client, world, t)
            if 200 <= code < 300:
                self.sent += 1
            else:
                self.errors += 1
                if code in (404, 409):
                    await client.register(self.registration())
                elif code:
                    log.warning("%s -> HTTP %s", self.id, code)
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.interval)
            except TimeoutError:
                pass


class BleScanner(SimDevice):
    kind = "ble-scanner"
    ingest = "ble"
    capabilities = ("ble-rssi", "ibeacon", "eddystone-uid")

    def payload(self, world: World, t: float) -> dict:
        readings = []
        for p in world.people:
            samples = [world.rssi(p, self.room, t) for _ in range(self.rng.randint(3, 9))]
            heard = [s for s in samples if s > -98]
            if not heard:
                continue
            readings.append(
                {
                    "beacon": f"{p.id}-phone",
                    "rssi": round(sum(heard) / len(heard), 1),
                    "max": round(max(heard)),
                    "n": len(heard),
                }
            )
        return {"windowMs": int(self.interval * 1000), "readings": readings}


class CsiNode(SimDevice):
    kind = "csi-node"
    ingest = "csi"
    capabilities = ("csi-amplitude", "lltf")
    subcarriers = 64

    def __init__(self, *args, rate_hz: int = 20, **kwargs):
        super().__init__(*args, **kwargs)
        self.rate_hz = rate_hz
        self.base = [
            0.0
            if k in NULL_SUBCARRIERS
            else 18
            + 7 * math.sin(2 * math.pi * k / 17 + 0.4)
            + 4 * math.cos(2 * math.pi * k / 7)
            + self.rng.uniform(-1, 1)
            for k in range(self.subcarriers)
        ]
        self.drift = [0.0] * self.subcarriers

    def payload(self, world: World, t: float) -> dict:
        here = world.occupants(self.room, t)
        near = [p for p in world.people if p not in here and world.rssi(p, self.room, t) > -75]
        frames = []
        for i in range(self.rate_hz):
            ts = t + i / self.rate_hz
            moving = any(p.moving(ts) for p in here)
            sigma = 0.3 + (3.5 if moving else 0.6 if here else 0) + 0.6 * len(near)
            row = []
            for k, b in enumerate(self.base):
                if k in NULL_SUBCARRIERS:
                    row.append(0)
                    continue
                self.drift[k] = 0.85 * self.drift[k] + self.rng.gauss(0, sigma * 0.55)
                breath = 0.9 * math.sin(2 * math.pi * 0.25 * ts + k / 9) if here and not moving else 0.0
                row.append(max(0, min(255, round(b + self.drift[k] + breath + self.rng.gauss(0, 0.3)))))
            frames.append(row)
        return {
            "rateHz": self.rate_hz,
            "channel": 6,
            "mac": "02:00:00:00:00:01",
            "rssi": round(-48 - 3 * len(here) + self.rng.gauss(0, 1), 1),
            "subcarriers": self.subcarriers,
            "amplitude": frames,
        }


class Thermal(SimDevice):
    kind = "thermal"
    ingest = "thermal"
    capabilities = ("thermal-8x8",)
    interval = 1.0

    def payload(self, world: World, t: float) -> dict:
        w = h = 8
        ambient = 20.5 + 0.4 * math.sin(t / 60)
        pixels = [ambient + self.rng.gauss(0, 0.25) for _ in range(w * h)]
        for p in world.occupants(self.room, t):
            x, y, _ = p.position(t)
            cx = 3.5 + 2.5 * math.sin(x)
            cy = 3.5 + 2.5 * math.cos(y)
            for j in range(h):
                for i in range(w):
                    d2 = (i - cx) ** 2 + (j - cy) ** 2
                    pixels[j * w + i] += 9.5 * math.exp(-d2 / (2 * 0.9**2))
        return {"w": w, "h": h, "unit": "C", "pixels": [round(v, 2) for v in pixels]}


class Motion(SimDevice):
    kind = "motion"
    ingest = "motion"
    capabilities = ("pir",)
    interval = 1.0

    def payload(self, world: World, t: float) -> dict:
        here = world.occupants(self.room, t)
        motion = any(p.moving(t) for p in here) and self.rng.random() < 0.9
        return {"motion": motion}


class PowerMeter(SimDevice):
    kind = "power-meter"
    ingest = "power"
    capabilities = ("mains-watts", "voltage", "energy")
    interval = 1.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.kwh = 1234.5

    def payload(self, world: World, t: float) -> dict:
        watts = 115 + self.rng.gauss(0, 4)
        if (t % 100) < 40:
            watts += 92
        if world.entered("kitchen", t, 14):
            watts += 2850
        if world.occupants("living", t):
            watts += 85
        if world.occupants("study", t):
            watts += 60
        self.kwh += watts * self.interval / 3_600_000
        return {"watts": round(watts, 1), "voltage": round(240 + self.rng.gauss(0, 1.5), 1), "kwh": round(self.kwh, 4)}


class Camera(SimDevice):
    kind = "esp32-cam"
    ingest = "camera"
    capabilities = ("capture", "flash", "door-trigger")

    def __init__(self, *args, interval: float = 10.0, **kwargs):
        super().__init__(*args, **kwargs)
        self.interval = interval
        self.images = sorted(p for p in ASSETS.glob("*.jpg"))
        self.index = 0

    async def send(self, client: EngineClient, world: World, t: float) -> int:
        if not self.images:
            log.warning("no fridge images in %s", ASSETS)
            return 200
        path = self.images[self.index % len(self.images)]
        self.index += 1
        trigger = "door" if world.entered(self.room, t, self.interval) else "interval"
        return await client.frame(self.id, path.read_bytes(), trigger)


def default_fleet(rate_hz: int = 20, camera_interval: float = 10.0) -> list[SimDevice]:
    return [
        BleScanner("sim-ble-hall", "hall", seed=11),
        BleScanner("sim-ble-kitchen", "kitchen", seed=12),
        BleScanner("sim-ble-living", "living", seed=13),
        BleScanner("sim-ble-bedroom", "bedroom", seed=14),
        BleScanner("sim-ble-study", "study", seed=15),
        CsiNode("sim-csi-living", "living", seed=21, rate_hz=rate_hz),
        Thermal("sim-thermal-kitchen", "kitchen", seed=31),
        Motion("sim-pir-hall", "hall", seed=41),
        Motion("sim-pir-bathroom", "bathroom", seed=42),
        PowerMeter("sim-power-mains", "kitchen", label="Simulated mains power meter", seed=51),
        Camera("sim-cam-fridge", "kitchen", label="Simulated fridge camera", seed=61, interval=camera_interval),
    ]


KIND_ALIASES = {
    "ble": BleScanner,
    "csi": CsiNode,
    "thermal": Thermal,
    "motion": Motion,
    "power": PowerMeter,
    "camera": Camera,
}
