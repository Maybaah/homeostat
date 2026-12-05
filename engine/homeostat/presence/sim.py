from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .ble import TX_DBM_AT_1M, PathLoss, Receiver, receivers_for_rooms
from .graph import AWAY, RoomGraph
from .hints import CsiHint, CsiSim, appliance_implies_person, sound_implies_person
from .motion import MOTION_INTENSITY, PirSim
from .thermal import BODY_DELTA_C, ThermalArraySim

SYNTHETIC_NOTE = (
    "Simulated sensor readings generated from the twin's ground truth; "
    "the fusion that consumes them is the same code as in hardware mode."
)

HOT_APPLIANCES = {
    "kettle": 7.0,
    "oven": 6.0,
    "hob": 8.0,
    "toaster": 5.0,
    "shower": 4.0,
    "electric_shower": 4.0,
    "hairdryer": 3.0,
}


@dataclass
class Device:
    id: str
    person: str
    kind: str


@dataclass
class TruthPerson:
    room: str
    activity: str = "idle"
    posture: str = "standing"


@dataclass
class Readings:
    t: float
    ble: list[tuple[str, str, float]] = field(default_factory=list)
    thermal: dict[str, np.ndarray] = field(default_factory=dict)
    motion: dict[str, bool] = field(default_factory=dict)
    csi: list[CsiHint] = field(default_factory=list)
    hints: list[tuple[str, str, str]] = field(default_factory=list)


def intensity_for(activity: str, posture: str, walking: bool) -> str:
    if walking:
        return "walking"
    if posture in ("lying", "fallen") or activity in ("sleep", "sleeping"):
        return "lying"
    if posture == "sitting":
        return "sitting"
    return "active"


class PresenceSim:
    """Generates per-second sensor readings from the twin's per-person room truth. Everything here
    is synthetic and labelled as such; the evidence models and fusion it feeds are not."""

    def __init__(
        self,
        graph: RoomGraph,
        devices: list[Device],
        installed: dict[str, set[str]],
        seed: int = 0,
        phone_left_rate_per_h: float = 0.25,
    ):
        self.graph = graph
        self.rng = np.random.default_rng(seed)
        self.devices = devices
        self.installed = installed
        self.pl = PathLoss()
        self.receivers: list[Receiver] = receivers_for_rooms(graph, sorted(installed.get("ble", set())))
        self.tx_offset = {d.id: self.rng.normal(0, 2.0) for d in devices}
        self.pair_offset: dict[tuple[str, str], float] = {}
        for room in graph.ids:
            for rx in self.receivers:
                walls, floors = graph.walls_between(room, rx.room)
                self.pair_offset[(room, rx.id)] = self.rng.normal(0, 1.5 + 1.5 * (walls + floors))
        self.shadow: dict[tuple[str, str], float] = {}
        self.visit_offset: dict[str, float] = {}
        self._geo: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        self.thermal = {
            r: ThermalArraySim(graph.spec[r], self.rng) for r in installed.get("thermal", set()) if r in graph.spec
        }
        self.pir = PirSim(self.rng)
        self.csi = CsiSim(self.rng)
        self.pos: dict[str, tuple[float, float]] = {}
        self.target: dict[str, tuple[float, float]] = {}
        self.room: dict[str, str] = {}
        self.entered: dict[str, float] = {}
        self.device_room: dict[str, tuple[str, tuple[float, float]] | None] = {}
        self.phone_left_rate = phone_left_rate_per_h / 3600.0
        self.hot: dict[str, tuple[str, float, float, float]] = {}

    def _mu(self, room: str, xy: tuple[float, float], tx_dbm: float) -> np.ndarray:
        geo = self._geo.get(room)
        if geo is None:
            rxy = np.array([rx.xy for rx in self.receivers]).reshape(-1, 2)
            dz = np.array(
                [(self.graph.spec[room].floor - self.graph.spec[rx.room].floor) * 2.6 for rx in self.receivers]
            )
            wf = np.array([self.graph.walls_between(room, rx.room) for rx in self.receivers]).reshape(-1, 2)
            att = self.pl.wall_db * wf[:, 0] + self.pl.floor_db * wf[:, 1]
            geo = (rxy, dz, att)
            self._geo[room] = geo
        rxy, dz, att = geo
        d = np.sqrt((rxy[:, 0] - xy[0]) ** 2 + (rxy[:, 1] - xy[1]) ** 2 + dz**2)
        return tx_dbm - 10 * self.pl.exponent * np.log10(np.maximum(d, 0.5)) - att

    def _spot(self, room: str) -> tuple[float, float]:
        r = self.graph.spec[room]
        return r.clamp(self.rng.uniform(r.x, r.x + r.w), self.rng.uniform(r.y, r.y + r.h), margin=0.4)

    def _move_people(self, t: float, dt: float, truth: dict[str, TruthPerson]) -> dict[str, bool]:
        walking = {}
        for p, tp in truth.items():
            prev = self.room.get(p)
            if tp.room == AWAY:
                self.room[p] = AWAY
                walking[p] = False
                continue
            if prev != tp.room:
                if prev is not None and prev != AWAY and prev in self.graph.spec:
                    self.pos[p] = self.graph.door_point(tp.room, prev)
                else:
                    entry = self.graph.entries[0] if self.graph.entries else tp.room
                    self.pos[p] = self.graph.door_point(tp.room, entry) if entry != tp.room else self._spot(tp.room)
                transit = self.graph.is_transit(tp.room)
                self.target[p] = self.graph.spec[tp.room].center if transit else self._spot(tp.room)
                self.room[p] = tp.room
                self.entered[p] = t
                for d in self.devices:
                    if d.person == p:
                        self.visit_offset[d.id] = float(self.rng.normal(-4.0, 3.0))
            x, y = self.pos[p]
            tx, ty = self.target[p]
            d = float(np.hypot(tx - x, ty - y))
            step = 1.0 * dt
            if d > 0.05:
                f = min(1.0, step / d)
                self.pos[p] = (x + f * (tx - x), y + f * (ty - y))
                walking[p] = True
            else:
                walking[p] = False
                if tp.posture == "standing" and self.rng.random() < 0.02 * dt:
                    self.target[p] = self._spot(tp.room)
        return walking

    def _devices(self, t: float, dt: float, truth: dict[str, TruthPerson]) -> None:
        carried_kinds: dict[str, set[str]] = {}
        for d in self.devices:
            carried_kinds.setdefault(d.person, set()).add(d.kind)
        for d in self.devices:
            tp = truth.get(d.person)
            if tp is None:
                continue
            left = self.device_room.get(d.id)
            if left is not None:
                room, _ = left
                if tp.room == room and self.rng.random() < 0.02 * dt:
                    self.device_room[d.id] = None
                continue
            if (
                d.kind == "phone"
                and "watch" not in carried_kinds[d.person]
                and tp.room not in (AWAY,)
                and not self.graph.is_transit(tp.room)
                and tp.posture != "lying"
                and self.rng.random() < self.phone_left_rate * dt
            ):
                self.device_room[d.id] = (tp.room, self.pos.get(d.person, self.graph.spec[tp.room].center))

    def device_location(self, d: Device, truth: dict[str, TruthPerson]) -> tuple[str, tuple[float, float]] | None:
        left = self.device_room.get(d.id)
        if left is not None:
            return left
        tp = truth.get(d.person)
        if tp is None or tp.room == AWAY or d.person not in self.pos:
            return None
        return tp.room, self.pos[d.person]

    def step(
        self, t: float, dt: float, truth: dict[str, TruthPerson], events: list[dict] | None = None, hints: bool = True
    ) -> Readings:
        out = Readings(t=t)
        walking = self._move_people(t, dt, truth)
        self._devices(t, dt, truth)
        rho = float(np.exp(-dt / 8.0))
        n_rx = len(self.receivers)
        for d in self.devices:
            loc = self.device_location(d, truth)
            keys = [(d.id, rx.id) for rx in self.receivers]
            s = np.array([self.shadow.get(k, 0.0) for k in keys])
            s = rho * s + np.sqrt(1 - rho**2) * self.rng.normal(0, 5.0, n_rx)
            for k, v in zip(keys, s, strict=False):
                self.shadow[k] = float(v)
            if loc is None or n_rx == 0:
                continue
            room, xy = loc
            carried = self.device_room.get(d.id) is None
            body = self.visit_offset.get(d.id, -3.0) if carried else 0.0
            mu = self._mu(room, xy, TX_DBM_AT_1M.get(d.kind, -60.0))
            pair = np.array([self.pair_offset[(room, rx.id)] for rx in self.receivers])
            rssi = mu + self.tx_offset[d.id] + pair + body + s + self.rng.normal(0, 3.0, n_rx)
            heard = (rssi >= self.pl.sensitivity_dbm) & (self.rng.random(n_rx) < self.pl.p_adv)
            for rx, v, h in zip(self.receivers, rssi, heard, strict=False):
                if h:
                    out.ble.append((d.id, rx.id, round(float(v), 1)))
        occupants: dict[str, list[str]] = {}
        for p, tp in truth.items():
            if tp.room != AWAY:
                occupants.setdefault(tp.room, []).append(p)
        intens: dict[str, list[float]] = {}
        for room, ps in occupants.items():
            intens[room] = [
                MOTION_INTENSITY[intensity_for(truth[p].activity, truth[p].posture, walking.get(p, False))] for p in ps
            ]
        for ev in events or []:
            name = str(ev.get("appliance") or ev.get("sound") or "")
            room = ev.get("room")
            if ev.get("kind") == "appliance" and name in HOT_APPLIANCES and room in self.thermal:
                if ev.get("on", True):
                    r = self.graph.spec[room]
                    self.hot[name] = (room, r.x + 0.15 * r.w, r.y + 0.85 * r.h, HOT_APPLIANCES[name])
                else:
                    self.hot.pop(name, None)
        for room, sim in self.thermal.items():
            bodies = []
            for p in occupants.get(room, []):
                x, y = self.pos.get(p, self.graph.spec[room].center)
                delta = BODY_DELTA_C.get(truth[p].posture, 2.8) * self.rng.uniform(0.85, 1.15)
                bodies.append((x, y, delta))
            hot = [(x, y, a) for (r, x, y, a) in self.hot.values() if r == room]
            out.thermal[room] = sim.frame(bodies, hot)
        for room in self.installed.get("motion", set()):
            out.motion[room] = self.pir.triggered(intens.get(room, []))
        for room in self.installed.get("csi", set()):
            nb_moving = any(max(intens.get(n, [0.0]) or [0.0]) >= 0.45 for n in self.graph.neighbors(room) if n != AWAY)
            acts = [truth[p].activity for p in occupants.get(room, [])]
            out.csi.append(self.csi.hint(room, intens.get(room, []), nb_moving, acts[0] if acts else None, t))
        for ev in events if hints else []:
            room = ev.get("room")
            if room is None:
                continue
            if (
                ev.get("kind") == "appliance"
                and ev.get("on", True)
                and appliance_implies_person(str(ev.get("appliance", "")))
            ):
                if self.installed.get("power") and self.rng.random() < 0.88:
                    out.hints.append(("nilm", room, str(ev.get("appliance"))))
            if ev.get("kind") == "sound" and sound_implies_person(str(ev.get("sound", ""))):
                if room in self.installed.get("microphone", set()) and self.rng.random() < 0.8:
                    out.hints.append(("audio", room, str(ev.get("sound"))))
        mics = sorted(self.installed.get("microphone", set()))
        if hints and mics and self.rng.random() < dt / 5400.0:
            out.hints.append(("audio", mics[int(self.rng.integers(len(mics)))], "door"))
        return out
