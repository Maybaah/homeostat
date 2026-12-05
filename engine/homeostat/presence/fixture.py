from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .graph import AWAY, RoomGraph, RoomSpec
from .sim import Device

ROOMS = [
    RoomSpec("hall", "hall", 0, 0.0, 0.0, 2.0, 6.5),
    RoomSpec("living", "living", 0, 2.0, 0.0, 4.5, 3.6),
    RoomSpec("kitchen", "kitchen", 0, 2.0, 3.6, 4.5, 2.9),
    RoomSpec("landing", "landing", 1, 0.0, 0.0, 2.0, 4.2),
    RoomSpec("bedroom", "bedroom", 1, 2.0, 0.0, 4.5, 3.6),
    RoomSpec("study", "study", 1, 2.0, 3.6, 3.0, 2.9),
    RoomSpec("bathroom", "bathroom", 1, 0.0, 4.2, 2.0, 2.3),
]
EDGES = [
    ("hall", "living", "door"),
    ("hall", "kitchen", "door"),
    ("living", "kitchen", "door"),
    ("hall", "landing", "stairs"),
    ("landing", "bedroom", "door"),
    ("landing", "study", "door"),
    ("landing", "bathroom", "door"),
]
PEOPLE = {"ava": ["phone", "watch"], "ben": ["phone"], "cleo": ["phone"]}


def fixture_graph() -> RoomGraph:
    return RoomGraph(ROOMS, EDGES)


def fixture_devices() -> list[Device]:
    return [Device(f"{p}-{k}", p, k) for p, kinds in PEOPLE.items() for k in kinds]


def full_install(graph: RoomGraph) -> dict[str, set[str]]:
    rooms = set(graph.ids)
    return {
        "ble": set(rooms),
        "thermal": set(rooms),
        "motion": set(rooms),
        "csi": set(rooms),
        "microphone": set(rooms),
        "power": {"hall"},
    }


ACTIVITY_POSTURE = {
    "sleep": "lying",
    "wash": "standing",
    "dress": "standing",
    "breakfast": "standing",
    "cook": "standing",
    "eat": "sitting",
    "work": "sitting",
    "study": "sitting",
    "tv": "sitting",
    "read": "sitting",
    "relax": "sitting",
    "clean": "standing",
    "out": "standing",
    "toilet": "standing",
    "snack": "standing",
}

TEMPLATES = {
    "ava": [
        (0.0, "bedroom", "sleep"),
        (6.75, "bathroom", "wash"),
        (7.0, "bedroom", "dress"),
        (7.25, "kitchen", "breakfast"),
        (7.75, "study", "work"),
        (10.5, "kitchen", "snack"),
        (10.75, "study", "work"),
        (12.5, "kitchen", "cook"),
        (13.0, "living", "eat"),
        (13.5, "study", "work"),
        (17.5, "living", "relax"),
        (18.5, "kitchen", "cook"),
        (19.25, "living", "eat"),
        (20.0, "living", "tv"),
        (22.5, "bathroom", "wash"),
        (22.75, "bedroom", "sleep"),
    ],
    "ben": [
        (0.0, "bedroom", "sleep"),
        (6.5, "bathroom", "wash"),
        (6.85, "kitchen", "breakfast"),
        (7.3, "bedroom", "dress"),
        (7.6, "hall", "out"),
        (7.65, AWAY, "out"),
        (17.75, "kitchen", "snack"),
        (18.0, "living", "relax"),
        (19.0, "living", "eat"),
        (19.75, "kitchen", "clean"),
        (20.25, "living", "tv"),
        (23.0, "bathroom", "wash"),
        (23.25, "bedroom", "sleep"),
    ],
    "cleo": [
        (0.0, "bedroom", "sleep"),
        (8.0, "bathroom", "wash"),
        (8.3, "kitchen", "breakfast"),
        (8.8, "living", "read"),
        (9.5, AWAY, "out"),
        (13.0, "kitchen", "snack"),
        (13.4, "study", "study"),
        (16.0, "living", "tv"),
        (18.0, "kitchen", "cook"),
        (19.0, "living", "eat"),
        (20.0, "study", "study"),
        (22.0, "bathroom", "wash"),
        (22.3, "bedroom", "sleep"),
    ],
}

APPLIANCE_FOR = {"breakfast": "kettle", "cook": "hob", "snack": "kettle", "tv": "tv", "wash": "shower"}
SOUND_FOR = {"breakfast": "kettle", "cook": "dishes", "wash": "water", "clean": "dishes", "snack": "pour"}


@dataclass
class Day:
    graph: RoomGraph
    people: list[str]
    t0: float
    rooms: np.ndarray
    activities: list[list[str]]
    events: dict[int, list[dict]] = field(default_factory=dict)
    postures: list[list[str]] | None = None

    @property
    def n_steps(self) -> int:
        return self.rooms.shape[1]


def _segments(person: str, rng: np.random.Generator) -> list[tuple[float, str, str]]:
    segs = []
    for h, room, act in TEMPLATES[person]:
        jitter = 0.0 if h == 0.0 else rng.normal(0, 10 * 60)
        segs.append((h * 3600 + jitter, room, act))
    segs.sort(key=lambda s: s[0])
    extra = []
    for (s0, room, act), (s1, _, _) in zip(segs, segs[1:] + [(86400.0, "", "")], strict=False):
        if act in ("sleep", "out") or room == AWAY:
            continue
        t = s0 + 600
        while t < s1 - 900:
            if rng.random() < 0.35:
                kind = rng.choice(["bathroom", "kitchen", "living", "study"], p=[0.45, 0.35, 0.1, 0.1])
                if kind != room:
                    dur = rng.uniform(60, 300)
                    extra.append((t, str(kind), "toilet" if kind == "bathroom" else "snack"))
                    extra.append((t + dur, room, act))
            t += rng.uniform(1500, 3000)
    if rng.random() < 0.6:
        t = rng.uniform(2.5, 4.0) * 3600
        extra.append((t, "bathroom", "toilet"))
        extra.append((t + rng.uniform(90, 240), "bedroom", "sleep"))
    segs = sorted(segs + extra, key=lambda s: s[0])
    return [(max(0.0, s), r, a) for s, r, a in segs]


def make_day(seed: int, graph: RoomGraph | None = None, start_h: float = 0.0, hours: float = 24.0) -> Day:
    graph = graph or fixture_graph()
    rng = np.random.default_rng(seed)
    people = list(PEOPLE)
    t0 = start_h * 3600
    n = int(hours * 3600)
    rooms = np.zeros((len(people), n), dtype=int)
    acts = [["" for _ in range(n)] for _ in people]
    events: dict[int, list[dict]] = {}
    for pi, p in enumerate(people):
        segs = _segments(p, rng)
        timeline: list[tuple[int, str, str]] = []
        cur = segs[0][1]
        for s, room, act in segs:
            k = int(s - t0)
            if room != cur and cur is not None:
                path = graph.path(cur, room)
                for mid in path[1:-1]:
                    timeline.append((k, mid, "walk"))
                    k += int(rng.uniform(3, 6))
            timeline.append((k, room, act))
            if act in APPLIANCE_FOR and room != AWAY:
                k_on = max(k + 20, 0)
                if 0 <= k_on < n:
                    events.setdefault(k_on, []).append(
                        {"kind": "appliance", "appliance": APPLIANCE_FOR[act], "room": room, "on": True, "person": p}
                    )
                    off = k_on + (180 if APPLIANCE_FOR[act] in ("kettle", "shower") else 1200)
                    if off < n:
                        events.setdefault(off, []).append(
                            {"kind": "appliance", "appliance": APPLIANCE_FOR[act], "room": room, "on": False}
                        )
            if act in SOUND_FOR and room != AWAY:
                k_s = k + int(rng.uniform(30, 120))
                if 0 <= k_s < n:
                    events.setdefault(k_s, []).append({"kind": "sound", "sound": SOUND_FOR[act], "room": room})
            cur = room
        idx = 0
        room_i, act = graph.index[timeline[0][1]], timeline[0][2]
        for k in range(n):
            while idx < len(timeline) and timeline[idx][0] <= k:
                room_i, act = graph.index[timeline[idx][1]], timeline[idx][2]
                idx += 1
            rooms[pi, k] = room_i
            acts[pi][k] = act
    return Day(graph=graph, people=people, t0=t0, rooms=rooms, activities=acts, events=events)
