from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field

ROOMS: dict[str, tuple[float, float, int]] = {
    "hall": (1.5, 1.5, 0),
    "living": (1.5, 5.5, 0),
    "kitchen": (5.5, 4.5, 0),
    "landing": (1.5, 1.5, 1),
    "bedroom": (1.5, 5.5, 1),
    "study": (5.5, 5.0, 1),
    "bathroom": (5.5, 1.5, 1),
}

EDGES: list[tuple[str, str]] = [
    ("hall", "living"),
    ("hall", "kitchen"),
    ("living", "kitchen"),
    ("hall", "landing"),
    ("landing", "bedroom"),
    ("landing", "study"),
    ("landing", "bathroom"),
]

FLOOR_HEIGHT_M = 2.7
WALL_LOSS_DB = 4.0
FLOOR_LOSS_DB = 9.0
DEFAULT_WALKS: dict[str, str] = {
    "ava": "hall:4,kitchen:8,living:6,hall:3,landing:3,bedroom:6,study:4,bathroom:4,landing:2,hall:3,kitchen:6",
    "ben": "study:20,landing:3,hall:3,kitchen:10,living:14",
    "cleo": "bedroom:14,bathroom:6,landing:3,hall:3,living:24",
}


def _stable(text: str) -> int:
    return sum((i + 1) * ord(c) for i, c in enumerate(text))


def parse_walk(spec: str) -> list[tuple[str, float]]:
    steps = []
    for part in spec.split(","):
        room, _, secs = part.strip().partition(":")
        if room not in ROOMS:
            raise ValueError(f"unknown room {room!r}")
        steps.append((room, float(secs or 5)))
    return steps


def hops(a: str, b: str) -> int:
    if a == b:
        return 0
    adj: dict[str, set[str]] = {r: set() for r in ROOMS}
    for x, y in EDGES:
        adj[x].add(y)
        adj[y].add(x)
    seen = {a}
    q = deque([(a, 0)])
    while q:
        r, d = q.popleft()
        for n in adj[r]:
            if n == b:
                return d + 1
            if n not in seen:
                seen.add(n)
                q.append((n, d + 1))
    return 99


@dataclass
class Person:
    id: str
    walk: list[tuple[str, float]]
    rng: random.Random = field(default_factory=random.Random)

    @property
    def period(self) -> float:
        return sum(s for _, s in self.walk)

    def at(self, t: float) -> tuple[str, float]:
        """Room and seconds since arrival at time t (walk loops)."""
        t = t % self.period
        for room, secs in self.walk:
            if t < secs:
                return room, t
            t -= secs
        return self.walk[-1][0], 0.0

    def position(self, t: float) -> tuple[float, float, int]:
        room, since = self.at(t)
        x, y, floor = ROOMS[room]
        phase = _stable(self.id) % 100
        return (
            x + 0.8 * math.sin(0.3 * t + phase),
            y + 0.8 * math.cos(0.23 * t + phase),
            floor,
        )

    def moving(self, t: float) -> bool:
        _, since = self.at(t)
        return since < 3.0 or (math.sin(0.7 * t + _stable(self.id) % 7) > 0.6)


class World:
    def __init__(self, walks: dict[str, str] | None = None, seed: int = 7):
        self.rng = random.Random(seed)
        walks = walks or DEFAULT_WALKS
        self.people = [Person(pid, parse_walk(spec), random.Random(seed + i)) for i, (pid, spec) in enumerate(walks.items())]

    def occupants(self, room: str, t: float) -> list[Person]:
        return [p for p in self.people if p.at(t)[0] == room]

    def entered(self, room: str, t: float, within: float) -> bool:
        return any(p.at(t)[0] == room and p.at(t)[1] < within for p in self.people)

    def rssi(self, person: Person, scanner_room: str, t: float, tx_at_1m: float = -59.0, n: float = 2.2) -> float:
        px, py, pf = person.position(t)
        sx, sy, sf = ROOMS[scanner_room]
        dz = (pf - sf) * FLOOR_HEIGHT_M
        d = max(0.5, math.sqrt((px - sx) ** 2 + (py - sy) ** 2 + dz**2))
        room, _ = person.at(t)
        walls = hops(room, scanner_room)
        floors = abs(pf - sf)
        loss = walls * WALL_LOSS_DB + floors * FLOOR_LOSS_DB
        return tx_at_1m - 10 * n * math.log10(d) - loss + self.rng.gauss(0, 2.5)
