import zlib
from dataclasses import dataclass, field

import numpy as np

from .house import APPLIANCE_SOUND_END, APPLIANCE_WATER, APPLIANCES, EDGES, FIXTURES, adjacency, shortest_path
from .people import CHAINS

DAY_MIN = 24 * 60
HOP_MIN = 0.25


@dataclass(frozen=True)
class Segment:
    person: str
    start: float
    end: float
    room: str
    activity: str
    posture: str


@dataclass(frozen=True)
class Interval:
    kind: str
    id: str
    room: str
    start: float
    end: float
    person: str | None = None


@dataclass(frozen=True)
class SoundAt:
    minute: float
    sound: str
    room: str
    person: str | None = None


@dataclass
class DayPlan:
    seed: int
    segments: dict[str, list[Segment]] = field(default_factory=dict)
    intervals: list[Interval] = field(default_factory=list)
    sounds: list[SoundAt] = field(default_factory=list)

    def segment_at(self, person: str, minute: float) -> Segment | None:
        for s in self.segments.get(person, []):
            if s.start <= minute < s.end:
                return s
        return None

    def next_room_change(self, person: str, minute: float) -> Segment | None:
        current = self.segment_at(person, minute)
        if current is None:
            return None
        for s in self.segments.get(person, []):
            if s.start > minute and s.room != current.room and s.activity != "walking":
                return s
        return None

    def active(self, minute: float) -> list[Interval]:
        return [i for i in self.intervals if i.start <= minute < i.end]


def _hm(s: str) -> float:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def build_day(seed: int) -> DayPlan:
    """Deterministic weekday for a seed: activity chains with jittered start times, walking along the room graph."""
    adj = adjacency(EDGES)
    plan = DayPlan(seed=seed)
    for person, chain in CHAINS.items():
        rng = np.random.default_rng([seed, zlib.crc32(person.encode())])
        starts = [_hm(step[0]) for step in chain]
        for i in range(1, len(starts)):
            starts[i] = max(starts[i - 1] + 2, starts[i] + float(np.clip(rng.normal(0, 3), -6, 6)))
        segs: list[Segment] = []
        prev_room = chain[0][1]
        for i, (_, room, activity, posture, events) in enumerate(chain):
            start = starts[i]
            end = starts[i + 1] if i + 1 < len(chain) else DAY_MIN
            hops = shortest_path(adj, prev_room, room)[1:-1] if i else []
            t = start
            for hop in hops:
                segs.append(Segment(person, t, t + HOP_MIN, hop, "walking", "standing"))
                t += HOP_MIN
            segs.append(Segment(person, t, end, room, activity, posture))
            prev_room = room
            for ev in events:
                kind = ev[0]
                if kind == "appliance":
                    _, aid, off, dur = ev
                    spec = APPLIANCES[aid]
                    s0 = start + off
                    plan.intervals.append(Interval("appliance", aid, spec.room, s0, s0 + dur, person))
                    if aid in APPLIANCE_WATER:
                        fixture, wdur = APPLIANCE_WATER[aid]
                        plan.intervals.append(
                            Interval("water", fixture, FIXTURES[fixture].room, s0, s0 + (wdur or dur), person)
                        )
                    if aid in APPLIANCE_SOUND_END:
                        plan.sounds.append(SoundAt(s0 + dur - 0.1, APPLIANCE_SOUND_END[aid], spec.room, person))
                elif kind == "water":
                    _, fid, off, dur = ev
                    plan.intervals.append(
                        Interval("water", fid, FIXTURES[fid].room, start + off, start + off + dur, person)
                    )
                elif kind == "sound":
                    _, sound, off = ev
                    plan.sounds.append(SoundAt(start + off, sound, room, person))
        plan.segments[person] = segs
    rng = np.random.default_rng([seed, 7])
    phase = float(rng.uniform(0, 40))
    t = phase
    while t < DAY_MIN:
        plan.intervals.append(Interval("appliance", "fridge", "kitchen", t, min(DAY_MIN, t + 15)))
        t += 40 + float(rng.normal(0, 2))
    plan.intervals.sort(key=lambda i: (i.start, i.id))
    plan.sounds.sort(key=lambda s: s.minute)
    return plan
