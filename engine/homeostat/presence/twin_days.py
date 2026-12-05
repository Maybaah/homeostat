from __future__ import annotations

import numpy as np

from .fixture import Day
from .graph import AWAY, RoomGraph, graph_from_state
from .sim import Device

WATER_SOUND = {"kitchen_tap": "water", "shower": "shower", "basin": "water", "toilet": "toilet_flush"}


def twin_graph() -> RoomGraph:
    from ..twin.house import EDGES, ROOMS

    return graph_from_state([r.model_dump() for r in ROOMS], [e.model_dump() for e in EDGES])


def twin_devices(seed: int = 418) -> list[Device]:
    from ..twin.people import make_people

    return [Device(f"{p.id}-{k}", p.id, k) for p in make_people(seed) for k in p.carries]


def twin_install(graph: RoomGraph, preset_name: str = "uk-terrace") -> dict[str, set[str]]:
    from ..home.presets import preset

    _, _, inputs, _ = preset(preset_name)
    out: dict[str, set[str]] = {}
    for i in inputs:
        if i.room in graph.spec:
            out.setdefault(i.kind, set()).add(i.room)
    return out


def day_from_plan(plan, graph: RoomGraph, start_h: float = 0.0, hours: float = 24.0) -> Day:
    people = sorted(plan.segments)
    t0 = start_h * 3600
    n = int(hours * 3600)
    rooms = np.full((len(people), n), graph.away, dtype=int)
    acts = [["" for _ in range(n)] for _ in people]
    postures = [["standing" for _ in range(n)] for _ in people]
    for pi, p in enumerate(people):
        for s in plan.segments[p]:
            a = max(0, int(round(s.start * 60 - t0)))
            b = min(n, int(round(s.end * 60 - t0)))
            if b <= a:
                continue
            room = s.room if s.room in graph.index else AWAY
            rooms[pi, a:b] = graph.index[room]
            for k in range(a, b):
                acts[pi][k] = s.activity
                postures[pi][k] = s.posture
    events: dict[int, list[dict]] = {}

    def add(minute: float, ev: dict) -> None:
        k = int(round(minute * 60 - t0))
        if 0 <= k < n:
            events.setdefault(k, []).append(ev)

    for iv in plan.intervals:
        if iv.kind == "appliance":
            add(iv.start, {"kind": "appliance", "appliance": iv.id, "room": iv.room, "on": True, "person": iv.person})
            add(iv.end, {"kind": "appliance", "appliance": iv.id, "room": iv.room, "on": False})
        elif iv.kind == "water" and iv.id in WATER_SOUND:
            add(iv.start + 0.2, {"kind": "sound", "sound": WATER_SOUND[iv.id], "room": iv.room, "person": iv.person})
    for snd in plan.sounds:
        add(
            snd.minute,
            {
                "kind": "sound",
                "sound": "door" if "door" in snd.sound else snd.sound,
                "room": snd.room,
                "person": snd.person,
            },
        )
    return Day(graph=graph, people=people, t0=t0, rooms=rooms, activities=acts, events=events, postures=postures)


def twin_day(seed: int, graph: RoomGraph | None = None, start_h: float = 0.0, hours: float = 24.0) -> Day:
    from ..twin.schedule import build_day

    graph = graph or twin_graph()
    return day_from_plan(build_day(seed), graph, start_h=start_h, hours=hours)


def twin_setup(hours: float = 24.0, train_days: int = 7, start_h: float = 0.0, test_seed: int = 418):
    from .eval import EvalSetup

    g = twin_graph()
    return EvalSetup(
        calib_day=twin_day(101, g, start_h, hours),
        test_day=twin_day(test_seed, g, start_h, hours),
        train_days=[twin_day(200 + i, g) for i in range(train_days)],
        devices=twin_devices(test_seed),
        installed=twin_install(g),
        source=f"Homeostat twin schedule (build_day), uk-terrace sensor layout, test seed {test_seed}",
        split=f"sensor tables and method weights fitted on twin day seed 101; habits from {train_days} twin days "
        f"(seeds 200-{199 + train_days}); metrics on held-out twin day seed {test_seed}, "
        f"{start_h:g}h-{start_h + hours:g}h, 1 s steps",
    )
