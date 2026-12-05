from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .ble import TX_DBM_AT_1M, BleModel, Receiver, RssiSmoother, receivers_for_rooms
from .fusion import StepEvidence
from .graph import RoomGraph
from .hints import CsiHint, HintTracker
from .motion import PirTracker, pir_bucket
from .sim import Device, Readings
from .tables import K_MAX, EvidenceTables
from .thermal import ThermalCounter

THERMAL_STALE_S = 5.0
CSI_STALE_S = 10.0


@dataclass
class Observation:
    thermal: dict[str, dict] = field(default_factory=dict)
    motion: dict[str, float | None] = field(default_factory=dict)
    csi: dict[str, CsiHint] = field(default_factory=dict)
    hints: dict[str, dict[str, float]] = field(default_factory=dict)
    ble: dict[str, dict[str, float]] = field(default_factory=dict)


class EvidenceBuilder:
    """Turns raw readings (simulated or from hardware ingest) into per-method likelihoods.
    `active[method]` is the set of rooms whose device for that method is installed and enabled."""

    def __init__(
        self,
        graph: RoomGraph,
        people: list[str],
        devices: list[Device],
        active: dict[str, set[str]],
        tables: EvidenceTables,
    ):
        self.graph = graph
        self.people = list(people)
        self.devices = devices
        self.tables = tables
        self.smoother = RssiSmoother()
        self.counters: dict[str, ThermalCounter] = {}
        self.thermal_last: dict[str, tuple[float, int, list]] = {}
        self.pir = PirTracker()
        self.csi_last: dict[str, CsiHint] = {}
        self.hints = HintTracker()
        self.fingerprint_samples: dict[str, list[np.ndarray]] = {}
        self.calibrating: str | None = None
        self.set_active(active)

    def set_active(self, active: dict[str, set[str]]) -> None:
        self.active = {m: set(r for r in rooms if r in self.graph.spec) for m, rooms in active.items()}
        rx_rooms = sorted(self.active.get("ble", set()))
        old = getattr(self, "ble", None)
        if old is None or [r.room for r in old.receivers] != rx_rooms:
            fp = old.fingerprint if old is not None and [r.room for r in old.receivers] == rx_rooms else None
            self.ble = BleModel(self.graph, receivers_for_rooms(self.graph, rx_rooms))
            self.ble.fingerprint = fp
            self.fingerprint_samples = {}

    def set_receivers(self, receivers: list[Receiver]) -> None:
        self.ble = BleModel(self.graph, receivers)

    def ingest(self, r: Readings) -> None:
        t = r.t
        for dev, rx, rssi in r.ble:
            self.smoother.push(dev, rx, t, rssi)
        for room, frame in r.thermal.items():
            if room not in self.active.get("thermal", set()):
                continue
            counter = self.counters.setdefault(room, ThermalCounter())
            n, blobs = counter.count(frame)
            self.thermal_last[room] = (t, n, blobs)
        for room, m in r.motion.items():
            if room in self.active.get("motion", set()):
                self.pir.update(room, t, m)
        for h in r.csi:
            if h.room in self.active.get("csi", set()):
                self.csi_last[h.room] = h
        for method, room, label in r.hints:
            if room in self.graph.spec and self._hint_enabled(method, room):
                self.hints.add(method, room, t, label)
        if self.calibrating:
            for d in self.devices:
                vec = self.smoother.vector(d.id, self.ble.rx_ids, t)
                if np.isfinite(vec).any():
                    self.fingerprint_samples.setdefault(self.calibrating, []).append(vec)

    def _hint_enabled(self, method: str, room: str) -> bool:
        if method == "nilm":
            return bool(self.active.get("nilm"))
        return room in self.active.get(method, set())

    def evidence(self, t: float, obs: Observation | None = None) -> StepEvidence:
        g = self.graph
        R, P, S = g.n_rooms, len(self.people), g.n_states
        ev = StepEvidence()
        if self.ble.receivers:
            LL = np.zeros((P, S))
            any_dev = False
            for d in self.devices:
                if d.person not in self.people:
                    continue
                vec = self.smoother.vector(d.id, self.ble.rx_ids, t)
                ll = self.ble.loglik(vec, TX_DBM_AT_1M.get(d.kind, -60.0))
                LL[self.people.index(d.person)] += ll
                any_dev = True
                if obs is not None:
                    pairs = zip(self.ble.rx_ids, vec, strict=False)
                    obs.ble[d.id] = {rx: float(v) for rx, v in pairs if np.isfinite(v)}
            if any_dev:
                ev.identity["ble"] = LL
        tab = self.tables
        if self.active.get("thermal"):
            A = np.ones((R, K_MAX + 1))
            for room in self.active["thermal"]:
                last = self.thermal_last.get(room)
                if last is None or t - last[0] > THERMAL_STALE_S:
                    continue
                A[g.index[room]] = tab.thermal_lik(last[1])
                if obs is not None:
                    obs.thermal[room] = {"count": last[1], "blobs": last[2]}
            ev.anon["thermal"] = A
        if self.active.get("motion"):
            A = np.ones((R, K_MAX + 1))
            for room in self.active["motion"]:
                since = self.pir.since(room, t)
                A[g.index[room]] = tab.pir_lik(pir_bucket(since))
                if obs is not None:
                    obs.motion[room] = since
            ev.anon["motion"] = A
        if self.active.get("csi"):
            A = np.ones((R, K_MAX + 1))
            for room in self.active["csi"]:
                h = self.csi_last.get(room)
                if h is None or t - h.t > CSI_STALE_S:
                    continue
                A[g.index[room]] = tab.csi_lik(h.presence_prob)
                if obs is not None:
                    obs.csi[room] = h
            ev.anon["csi"] = A
        for method in ("nilm", "audio"):
            if not self.active.get(method):
                continue
            A = np.ones((R, K_MAX + 1))
            used = False
            for room in g.ids:
                lik = tab.hint_lik(method, self.hints.age(method, room, t))
                if lik is not None:
                    A[g.index[room]] = lik
                    used = True
                    if obs is not None:
                        obs.hints.setdefault(method, {})[room] = float(self.hints.age(method, room, t) or 0.0)
            if used:
                ev.anon[method] = A
        return ev

    def start_calibration(self, room: str) -> None:
        self.calibrating = room

    def stop_calibration(self) -> int:
        self.calibrating = None
        fp = self.ble.fit_fingerprint(self.fingerprint_samples)
        return 0 if fp is None else fp.samples
