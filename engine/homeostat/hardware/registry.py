from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from pathlib import Path
from typing import Any

from ..models.core import DataSource
from ..models.hardware import HardwareDevice

log = logging.getLogger("homeostat.hardware")

ROOT = Path(__file__).resolve().parents[3]
RATE_WINDOW_S = 60.0
OFFLINE_AFTER_S = {"esp32-cam": 200.0}
DEFAULT_OFFLINE_S = 15.0


def state_path() -> Path | None:
    raw = os.environ.get("HOMEOSTAT_HARDWARE_STATE")
    if raw == "":
        return None
    return Path(raw) if raw else ROOT / "data" / "hardware" / "devices.json"


def device_source(kind: str, device_id: str, simulated: bool) -> DataSource:
    if simulated:
        return DataSource(kind="synthetic", name="device simulator", note=f"tools/sim-devices {kind} {device_id}")
    return DataSource(kind="live-hardware", name=f"{kind} {device_id}")


class DeviceRegistry:
    """Devices, their last contact and reading rate. Wall-clock based: readings come from real time."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.devices: dict[str, HardwareDevice] = {}
        self.seen: dict[str, float] = {}
        self.times: dict[str, deque[float]] = {}
        self.load()

    def load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for d in data.get("devices", []):
                dev = HardwareDevice.model_validate(d)
                dev.status = "offline"
                dev.rate_per_min = 0.0
                self.devices[dev.id] = dev
        except Exception:  # noqa: BLE001
            log.exception("could not load %s", self.path)

    def save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            keep = []
            for d in self.devices.values():
                row = d.model_dump(mode="json")
                row.update(status="offline", readings=0)
                row.pop("lastReading", None)
                row.pop("ratePerMin", None)
                keep.append(row)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"devices": keep}, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except Exception:  # noqa: BLE001
            log.exception("could not save %s", self.path)

    def get(self, device_id: str) -> HardwareDevice | None:
        return self.devices.get(device_id)

    def upsert(self, device_id: str, kind: str, now_iso: str, **fields: Any) -> tuple[HardwareDevice, bool]:
        dev = self.devices.get(device_id)
        new = dev is None
        simulated = (
            bool(fields.get("simulated"))
            if fields.get("simulated") is not None
            else (bool(dev.simulated) if dev else False)
        )
        if dev is None:
            dev = HardwareDevice(
                id=device_id,
                kind=kind,  # type: ignore[arg-type]
                label=fields.get("label") or device_id,
                room=fields.get("room"),
                status="pending",
                first_seen=now_iso,
                source=device_source(kind, device_id, simulated),
            )
            self.devices[device_id] = dev
        for key in ("label", "firmware", "ip", "capabilities", "simulated"):
            if fields.get(key) is not None:
                setattr(dev, key, fields[key])
        if fields.get("room") is not None:
            dev.room = fields["room"]
        dev.source = device_source(dev.kind, device_id, simulated)
        return dev, new

    def touch(self, dev: HardwareDevice, now_iso: str, reading: dict[str, Any] | None, count: int = 1) -> bool:
        """Mark contact; returns True when the status changed (so the device list should be republished)."""
        now = time.monotonic()
        self.seen[dev.id] = now
        q = self.times.setdefault(dev.id, deque())
        for _ in range(count):
            q.append(now)
        while q and now - q[0] > RATE_WINDOW_S:
            q.popleft()
        if dev.first_seen is None:
            dev.first_seen = now_iso
        dev.last_seen = now_iso
        dev.readings += count
        if reading is not None:
            dev.last_reading = reading
        dev.rate_per_min = self.rate(dev.id)
        changed = dev.status not in ("online", "calibrating")
        if changed:
            dev.status = "online"
        return changed

    def rate(self, device_id: str) -> float:
        q = self.times.get(device_id)
        if not q:
            return 0.0
        now = time.monotonic()
        while q and now - q[0] > RATE_WINDOW_S:
            q.popleft()
        span = min(RATE_WINDOW_S, max(1.0, now - q[0])) if q else RATE_WINDOW_S
        return round(len(q) * 60.0 / span, 1)

    def sweep(self) -> bool:
        """Mark silent devices offline and refresh rates. Returns True if anything visible changed."""
        changed = False
        now = time.monotonic()
        for dev in self.devices.values():
            last = self.seen.get(dev.id)
            limit = OFFLINE_AFTER_S.get(dev.kind, DEFAULT_OFFLINE_S)
            if dev.status in ("online", "calibrating") and (last is None or now - last > limit):
                dev.status = "offline"
                changed = True
            r = self.rate(dev.id)
            if r != dev.rate_per_min:
                dev.rate_per_min = r
                changed = True
        return changed

    def all(self) -> list[HardwareDevice]:
        return sorted(self.devices.values(), key=lambda d: (d.kind, d.id))
