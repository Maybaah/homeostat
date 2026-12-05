from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .graph import RoomGraph


@dataclass
class Heading:
    room: str
    prob: float
    eta_s: float
    dist: dict[str, float]


class HabitModel:
    """Per-person, per-hour next-room counts with hierarchical Dirichlet smoothing:
    graph-uniform -> (person, room) -> (person, hour, room) -> (person, hour, previous room, room)."""

    def __init__(self, graph: RoomGraph, alpha: float = 2.0, hour_window: int = 1):
        self.graph = graph
        self.alpha = alpha
        self.hour_window = hour_window
        self.c1: dict[tuple, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.c2: dict[tuple, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.c3: dict[tuple, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.dwell: dict[tuple, list[float]] = defaultdict(list)
        self.departures: dict[tuple, list[float]] = defaultdict(list)
        self.transitions = 0

    def set_graph(self, graph: RoomGraph) -> None:
        self.graph = graph

    def observe(self, person: str, hour: int, prev: str | None, cur: str, nxt: str) -> None:
        self.c1[(person, cur)][nxt] += 1
        for dh in range(-self.hour_window, self.hour_window + 1):
            w = 1.0 if dh == 0 else 0.5
            h = (hour + dh) % 24
            self.c2[(person, h, cur)][nxt] += w
            if prev is not None:
                self.c3[(person, h, prev, cur)][nxt] += w
        self.transitions += 1

    def observe_path(self, person: str, hour: int, prev: str | None, path: list[str]) -> str | None:
        for a, b in zip(path[:-1], path[1:], strict=False):
            self.observe(person, hour, prev, a, b)
            prev = a
        return prev

    def observe_dwell(self, person: str, room: str, hour: int, dur_s: float, depart_min: float | None = None) -> None:
        lst = self.dwell[(person, room, hour)]
        lst.append(float(dur_s))
        if len(lst) > 200:
            del lst[0]
        if depart_min is not None:
            deps = self.departures[(person, room)]
            deps.append(round(float(depart_min) % 1440, 2))
            if len(deps) > 500:
                del deps[0]

    def next_dist(self, person: str, hour: int, prev: str | None, cur: str) -> dict[str, float]:
        nb = [n for n in self.graph.neighbors(cur)] if cur in self.graph.index else []
        if not nb:
            return {}
        p = {n: 1.0 / len(nb) for n in nb}
        keys = [(self.c1, (person, cur)), (self.c2, (person, hour, cur))]
        if prev is not None:
            keys.append((self.c3, (person, hour, prev, cur)))
        for table, key in keys:
            counts = table.get(key)
            if not counts:
                continue
            total = sum(counts.get(n, 0.0) for n in nb)
            p = {n: (counts.get(n, 0.0) + self.alpha * p[n]) / (total + self.alpha) for n in nb}
        return p

    def eta(
        self, person: str, room: str, hour: int, elapsed_s: float, default_dwell_s: float, minute: float | None = None
    ) -> float:
        if minute is not None:
            ahead = sorted((d - minute) % 1440 for d in self.departures.get((person, room), []))
            ahead = [a for a in ahead if 0 < a <= 120]
            if len(ahead) >= 2:
                cluster = [a for a in ahead if a <= ahead[0] + 12]
                if len(cluster) >= 2:
                    return float(np.median(cluster) * 60)
        durs: list[float] = []
        for dh in (0, -1, 1):
            durs += self.dwell.get((person, room, (hour + dh) % 24), [])
        rem = [d - elapsed_s for d in durs if d > elapsed_s]
        if len(rem) >= 3:
            return float(np.median(rem))
        return float(max(3.0, default_dwell_s - elapsed_s) if elapsed_s < default_dwell_s else default_dwell_s * 0.5)

    def to_json(self) -> dict:
        return {
            "transitions": self.transitions,
            "c1": [[list(k), dict(v)] for k, v in self.c1.items()],
            "c2": [[list(k), dict(v)] for k, v in self.c2.items()],
            "c3": [[list(k), dict(v)] for k, v in self.c3.items()],
            "dwell": [[list(k), v] for k, v in self.dwell.items()],
            "departures": [[list(k), v] for k, v in self.departures.items()],
        }

    def load_json(self, data: dict) -> None:
        for name in ("c1", "c2", "c3"):
            table = getattr(self, name)
            for k, v in data.get(name, []):
                d = table[tuple(k)]
                for n, c in v.items():
                    d[n] += c
        for k, v in data.get("dwell", []):
            self.dwell[tuple(k)] += list(v)
        for k, v in data.get("departures", []):
            self.departures[tuple(k)] += list(v)
        self.transitions += int(data.get("transitions", 0))


def predict_heading(
    graph: RoomGraph,
    habits: HabitModel | None,
    person: str,
    hour: int,
    prev: str | None,
    cur: str,
    belief: np.ndarray,
    elapsed_s: float,
    horizon_s: float = 10.0,
    motion_weight: float = 1.0,
    minute: float | None = None,
) -> Heading | None:
    """Next-room distribution: learned habit prior times the filter's motion-model look-ahead
    (belief propagated through the room-graph transition matrix, restricted to the neighbours)."""
    nb = graph.neighbors(cur)
    if not nb:
        return None
    ahead = belief @ graph.transition(horizon_s)
    motion = np.array([ahead[graph.index[n]] for n in nb])
    motion = motion / motion.sum() if motion.sum() > 0 else np.full(len(nb), 1.0 / len(nb))
    if habits is not None:
        hd = habits.next_dist(person, hour, prev, cur)
        habit = np.array([hd.get(n, 1e-6) for n in nb])
    else:
        habit = np.full(len(nb), 1.0 / len(nb))
    score = habit * np.power(motion + 1e-3, motion_weight)
    score /= score.sum()
    k = int(np.argmax(score))
    m = graph.motion
    default = m.transit_dwell_s if graph.is_transit(cur) else (m.away_dwell_s if cur == "away" else m.dwell_s)
    if habits is not None:
        eta = habits.eta(person, cur, hour, elapsed_s, default, minute)
    else:
        eta = max(3.0, default - elapsed_s)
    dist = {n: float(s) for n, s in zip(nb, score, strict=False)}
    return Heading(room=nb[k], prob=float(score[k]), eta_s=float(eta), dist=dist)
