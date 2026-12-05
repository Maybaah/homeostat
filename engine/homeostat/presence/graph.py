from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
from scipy.linalg import expm

AWAY = "away"
FLOOR_HEIGHT_M = 2.6
TRANSIT_KINDS = {"hall", "landing"}


@dataclass(frozen=True)
class RoomSpec:
    id: str
    kind: str
    floor: int
    x: float
    y: float
    w: float
    h: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def clamp(self, px: float, py: float, margin: float = 0.3) -> tuple[float, float]:
        m = min(margin, self.w / 4, self.h / 4)
        return (min(max(px, self.x + m), self.x + self.w - m), min(max(py, self.y + m), self.y + self.h - m))


@dataclass
class MotionParams:
    dwell_s: float = 240.0
    transit_dwell_s: float = 12.0
    away_dwell_s: float = 3600.0
    leave_share: float = 0.15
    teleport: float = 1e-6


class RoomGraph:
    def __init__(
        self,
        rooms: list[RoomSpec],
        edges: list[tuple[str, str, str]],
        entries: list[str] | None = None,
        motion: MotionParams | None = None,
    ):
        self.rooms = list(rooms)
        self.ids = [r.id for r in self.rooms]
        self.spec = {r.id: r for r in self.rooms}
        self.states = self.ids + [AWAY]
        self.index = {s: i for i, s in enumerate(self.states)}
        self.n_rooms = len(self.rooms)
        self.n_states = self.n_rooms + 1
        self.away = self.n_rooms
        self.motion = motion or MotionParams()
        seen: set[frozenset[str]] = set()
        self.edges: list[tuple[str, str, str]] = []
        for a, b, via in edges:
            key = frozenset((a, b))
            if a in self.spec and b in self.spec and a != b and key not in seen:
                seen.add(key)
                self.edges.append((a, b, via))
        n = self.n_rooms
        self.adj = np.zeros((n, n), dtype=bool)
        self.via: dict[frozenset[str], str] = {}
        for a, b, via in self.edges:
            i, j = self.index[a], self.index[b]
            self.adj[i, j] = self.adj[j, i] = True
            self.via[frozenset((a, b))] = via
        if entries is None:
            entries = [r.id for r in self.rooms if r.kind == "hall"] or ([self.ids[0]] if self.ids else [])
        self.entries = [e for e in entries if e in self.spec]
        self.hops = self._hops()
        self.state_adj = np.zeros((self.n_states, self.n_states), dtype=bool)
        self.state_adj[:n, :n] = self.adj
        for e in self.entries:
            k = self.index[e]
            self.state_adj[k, self.away] = self.state_adj[self.away, k] = True
        self.Q = self._generator()
        self._cache: dict[int, np.ndarray] = {}
        self._grid: dict[tuple[str, int], np.ndarray] = {}

    def _hops(self) -> np.ndarray:
        n = self.n_rooms
        hops = np.full((n, n), np.inf)
        for s in range(n):
            hops[s, s] = 0
            dq = deque([s])
            while dq:
                u = dq.popleft()
                for v in np.flatnonzero(self.adj[u]):
                    if hops[s, v] == np.inf:
                        hops[s, v] = hops[s, u] + 1
                        dq.append(v)
        return hops

    def path(self, a: str, b: str) -> list[str]:
        if a == b:
            return [a]
        sa = self.index[a]
        sb = self.index[b]
        prev = {sa: -1}
        dq = deque([sa])
        while dq:
            u = dq.popleft()
            if u == sb:
                break
            for v in np.flatnonzero(self.state_adj[u]):
                v = int(v)
                if v not in prev:
                    prev[v] = u
                    dq.append(v)
        if sb not in prev:
            return [a, b]
        out = []
        u = sb
        while u != -1:
            out.append(self.states[u])
            u = prev[u]
        return out[::-1]

    def neighbors(self, state: str) -> list[str]:
        i = self.index[state]
        return [self.states[j] for j in np.flatnonzero(self.state_adj[i])]

    def is_transit(self, room: str) -> bool:
        spec = self.spec.get(room)
        return spec is not None and spec.kind in TRANSIT_KINDS

    def _generator(self) -> np.ndarray:
        S = self.n_states
        Q = np.zeros((S, S))
        m = self.motion
        for i in range(S):
            nb = np.flatnonzero(self.state_adj[i])
            if len(nb) == 0:
                continue
            if i == self.away:
                rate = 1.0 / m.away_dwell_s
                weights = np.ones(len(nb))
            else:
                rate = 1.0 / (m.transit_dwell_s if self.is_transit(self.states[i]) else m.dwell_s)
                weights = np.array([m.leave_share * len(nb) if j == self.away else 1.0 for j in nb])
            weights = weights / weights.sum()
            Q[i, nb] = rate * weights
            Q[i, i] = -rate
        return Q

    def transition(self, dt: float) -> np.ndarray:
        key = max(1, int(round(dt * 10)))
        T = self._cache.get(key)
        if T is None:
            T = expm(self.Q * (key / 10.0))
            T = np.clip(T, 0.0, None)
            T = (1 - self.motion.teleport) * T + self.motion.teleport / self.n_states
            T /= T.sum(axis=1, keepdims=True)
            self._cache[key] = T
        return T

    def door_point(self, a: str, b: str) -> tuple[float, float]:
        ra, rb = self.spec[a], self.spec[b]
        if ra.floor == rb.floor:
            ox0, ox1 = max(ra.x, rb.x), min(ra.x + ra.w, rb.x + rb.w)
            oy0, oy1 = max(ra.y, rb.y), min(ra.y + ra.h, rb.y + rb.h)
            if ox1 >= ox0 - 0.05 and oy1 >= oy0 - 0.05:
                return ra.clamp((ox0 + ox1) / 2, (oy0 + oy1) / 2)
        cx, cy = rb.center
        return ra.clamp(cx, cy)

    def position3d(self, room: str, px: float, py: float) -> np.ndarray:
        return np.array([px, py, self.spec[room].floor * FLOOR_HEIGHT_M + 1.0])

    def walls_between(self, a: str, b: str) -> tuple[int, int]:
        ia, ib = self.index[a], self.index[b]
        h = self.hops[ia, ib]
        floors = abs(self.spec[a].floor - self.spec[b].floor)
        if not np.isfinite(h):
            h = 4
        return int(h) - floors if h >= floors else int(h), floors

    def grid_points(self, room: str, k: int = 4) -> np.ndarray:
        key = (room, k)
        if key in self._grid:
            return self._grid[key]
        r = self.spec[room]
        xs = r.x + (np.arange(k) + 0.5) * r.w / k
        ys = r.y + (np.arange(k) + 0.5) * r.h / k
        self._grid[key] = np.array([(x, y) for x in xs for y in ys])
        return self._grid[key]


def graph_from_state(rooms: list[dict], edges: list[dict], motion: MotionParams | None = None) -> RoomGraph:
    specs = []
    for r in rooms:
        plan = r.get("plan") or {}
        specs.append(
            RoomSpec(
                id=r["id"],
                kind=r.get("kind", "other"),
                floor=int(r.get("floor", 0)),
                x=float(plan.get("x", 0.0)),
                y=float(plan.get("y", 0.0)),
                w=float(plan.get("w", 3.0)) or 3.0,
                h=float(plan.get("h", 3.0)) or 3.0,
            )
        )
    es = [(e["a"], e["b"], e.get("via", "door")) for e in edges]
    return RoomGraph(specs, es, motion=motion)
