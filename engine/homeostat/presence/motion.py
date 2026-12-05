from __future__ import annotations

import numpy as np

PIR_EDGES_S = (3.0, 10.0, 30.0, 60.0, 120.0, 300.0)
N_PIR_BUCKETS = len(PIR_EDGES_S) + 1

MOTION_INTENSITY = {"walking": 0.9, "active": 0.45, "sitting": 0.06, "lying": 0.01}


def pir_bucket(since_s: float | None) -> int:
    if since_s is None or not np.isfinite(since_s):
        return N_PIR_BUCKETS - 1
    return int(np.searchsorted(PIR_EDGES_S, since_s, side="right"))


class PirSim:
    """Passive infrared sensor: per-second trigger probability from occupants' motion, plus rare false triggers."""

    def __init__(self, rng: np.random.Generator, false_rate: float = 0.0015):
        self.rng = rng
        self.false_rate = false_rate

    def triggered(self, intensities: list[float]) -> bool:
        p_quiet = 1.0 - self.false_rate
        for q in intensities:
            p_quiet *= 1.0 - q
        return bool(self.rng.random() > p_quiet)


class PirTracker:
    """Binary PIR events turned into a decaying 'time since last motion' per room."""

    def __init__(self):
        self.last: dict[str, float] = {}

    def update(self, room: str, t: float, motion: bool) -> None:
        if motion:
            self.last[room] = t

    def since(self, room: str, t: float) -> float | None:
        last = self.last.get(room)
        return None if last is None else max(0.0, t - last)

    def level(self, room: str, t: float, tau_s: float = 30.0) -> float:
        s = self.since(room, t)
        return 0.0 if s is None else float(np.exp(-s / tau_s))
