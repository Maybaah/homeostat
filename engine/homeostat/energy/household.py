from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SLOTS = 48

DEFAULT_ROOMS = [
    {"id": "hall", "name": "Hall", "kind": "hall", "floor": 0},
    {"id": "living", "name": "Living room", "kind": "living", "floor": 0},
    {"id": "kitchen", "name": "Kitchen", "kind": "kitchen", "floor": 0},
    {"id": "landing", "name": "Landing", "kind": "landing", "floor": 1},
    {"id": "bedroom", "name": "Bedroom", "kind": "bedroom", "floor": 1},
    {"id": "study", "name": "Study", "kind": "study", "floor": 1},
    {"id": "bathroom", "name": "Bathroom", "kind": "bathroom", "floor": 1},
]

DEFAULT_EDGES = [
    {"a": "hall", "b": "living", "via": "door"},
    {"a": "hall", "b": "kitchen", "via": "door"},
    {"a": "living", "b": "kitchen", "via": "door"},
    {"a": "hall", "b": "landing", "via": "stairs"},
    {"a": "landing", "b": "bedroom", "via": "door"},
    {"a": "landing", "b": "study", "via": "door"},
    {"a": "landing", "b": "bathroom", "via": "door"},
]

DEFAULT_SCHEDULE: dict[str, list[tuple[str, str, str]]] = {
    "ava": [
        ("00:00", "06:30", "bedroom"),
        ("06:30", "07:00", "bathroom"),
        ("07:00", "07:30", "kitchen"),
        ("08:00", "12:30", "study"),
        ("12:30", "13:00", "kitchen"),
        ("13:00", "17:30", "study"),
        ("17:30", "18:30", "living"),
        ("18:30", "19:30", "kitchen"),
        ("19:30", "22:30", "living"),
        ("22:30", "23:00", "bathroom"),
        ("23:00", "24:00", "bedroom"),
    ],
    "ben": [
        ("00:00", "07:00", "bedroom"),
        ("07:00", "07:30", "bathroom"),
        ("07:30", "08:00", "kitchen"),
        ("18:00", "19:30", "kitchen"),
        ("19:30", "23:00", "living"),
        ("23:00", "24:00", "bedroom"),
    ],
    "cleo": [
        ("00:00", "07:30", "bedroom"),
        ("07:30", "08:00", "bathroom"),
        ("08:00", "08:30", "kitchen"),
        ("16:00", "17:00", "living"),
        ("17:00", "18:30", "bedroom"),
        ("18:30", "19:30", "kitchen"),
        ("19:30", "21:00", "bedroom"),
        ("21:00", "21:30", "bathroom"),
        ("21:30", "24:00", "bedroom"),
    ],
}

SCHEDULE_SOURCE = {
    "kind": "synthetic",
    "name": "Default family weekday schedule (energy area fallback)",
    "note": "used when the twin schedule is not available",
}

COMFORT_DEFAULTS = {
    "living": (20.0, 23.5),
    "kitchen": (19.0, 23.5),
    "study": (20.0, 23.5),
    "bedroom": (18.0, 22.0),
    "bathroom": (21.0, 25.0),
    "hall": (18.0, 23.5),
    "landing": (18.0, 23.5),
}
SETBACK_C = 15.0
EMPTY_MAX_C = 25.0

BASELINE_TIMER = [("06:30", "22:30")]
BASELINE_REF = (
    "Baseline heating: one fixed timer 06:30-22:30 for every room (someone works from home), each room held at its "
    "comfort minimum, no zoning; night off"
)

HOT_WATER_TIMER = [("05:00", "07:00"), ("16:00", "18:00")]


@dataclass
class FlexTask:
    id: str
    label: str
    room: str
    profile_kwh: list[float]
    baseline_start: int
    window_start: int
    deadline: int
    after: str | None = None
    water_l: float = 0.0
    note: str = ""

    @property
    def length(self) -> int:
        return len(self.profile_kwh)

    @property
    def kwh(self) -> float:
        return float(sum(self.profile_kwh))

    def starts(self) -> list[int]:
        return list(range(self.window_start, self.deadline - self.length + 1))


APPLIANCE_REF = (
    "Cycle energy and slot profiles: typical EU energy-label cycles (washing machine 40 C ~1.1 kWh, dishwasher ~1.15 "
    "kWh, vented tumble dryer ~2.5 kWh); assumption unless measured by NILM"
)

DEFAULT_TASKS = [
    FlexTask(
        "washing_machine",
        "Washing machine",
        "kitchen",
        [0.70, 0.15, 0.10, 0.15],
        baseline_start=36,
        window_start=14,
        deadline=46,
        water_l=50.0,
        note="loaded in the morning, must be done before bedtime",
    ),
    FlexTask(
        "tumble_dryer",
        "Tumble dryer",
        "kitchen",
        [1.00, 1.00, 0.50],
        baseline_start=40,
        window_start=16,
        deadline=48,
        after="washing_machine",
        note="runs after the washing machine",
    ),
    FlexTask(
        "dishwasher",
        "Dishwasher",
        "kitchen",
        [0.60, 0.10, 0.40, 0.05],
        baseline_start=40,
        window_start=39,
        deadline=48,
        water_l=12.0,
        note="loaded after dinner, done by midnight",
    ),
]


@dataclass
class WaterUse:
    id: str
    label: str
    litres: float
    hot_fraction: float
    room: str


WATER_USES = {
    "shower": WaterUse("shower", "Shower", 62.0, 0.67, "bathroom"),
    "basin": WaterUse("basin", "Bathroom taps", 1.5, 0.5, "bathroom"),
    "kitchen_tap": WaterUse("kitchen_tap", "Kitchen taps", 4.0, 0.5, "kitchen"),
    "toilet": WaterUse("toilet", "Toilet", 6.0, 0.0, "bathroom"),
    "kettle": WaterUse("kettle", "Kettle", 1.0, 0.0, "kitchen"),
    "washing_machine": WaterUse("washing_machine", "Washing machine", 50.0, 0.0, "kitchen"),
    "dishwasher": WaterUse("dishwasher", "Dishwasher", 12.0, 0.0, "kitchen"),
}

WATER_REF = (
    "Litres per use: Energy Saving Trust 'At Home with Water' (2013): shower 7.9 min at ~7.8 L/min, toilet 6 L full "
    "flush; tap and kettle volumes typical; hot share of a 40 C shower from a 55 C tank and 10 C mains = "
    "(40-10)/(55-10)"
)

TANK = {"litres": 150.0, "setC": 55.0, "mainsC": 10.0, "minFrac": 0.35, "lossKwhPerDay": 1.6, "heaterKw": 3.0}
TANK_REF = (
    "150 L cylinder at 55 C, standing loss 1.6 kWh/day (typical factory-insulated cylinder declared loss), 3 kW "
    "reheat; assumption"
)
KWH_PER_L_K = 4.186 / 3600.0


def slot_of(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return min(SLOTS, int(h) * 2 + int(m) // 30)


def occupancy_from_schedule(schedule: dict[str, list[tuple[str, str, str]]], rooms: list[str]) -> dict[str, np.ndarray]:
    occ = {r: np.zeros(SLOTS) for r in rooms}
    for _, blocks in schedule.items():
        for a, b, room in blocks:
            if room in occ:
                occ[room][slot_of(a) : slot_of(b)] += 1
    return occ


def person_rooms(schedule: dict[str, list[tuple[str, str, str]]]) -> dict[str, list[str | None]]:
    out: dict[str, list[str | None]] = {}
    for person, blocks in schedule.items():
        row: list[str | None] = [None] * SLOTS
        for a, b, room in blocks:
            for k in range(slot_of(a), slot_of(b)):
                row[k] = room
        out[person] = row
    return out


def default_water_events(
    schedule: dict[str, list[tuple[str, str, str]]], tasks: list[FlexTask]
) -> list[tuple[int, str, str | None]]:
    events: list[tuple[int, str, str | None]] = []
    for person, blocks in schedule.items():
        for a, b, room in blocks:
            s = slot_of(a)
            if room == "bathroom":
                events.append((s, "shower" if s < 20 else "basin", person))
                events.append((s, "toilet", person))
                events.append((s, "basin", person))
            elif room == "kitchen":
                events.append((s, "kettle", person))
                events.append((s, "kitchen_tap", person))
            elif room in ("study", "living") and slot_of(b) - s >= 6:
                events.append((s + 4, "toilet", person))
    return sorted(events)


def baseline_setpoints(hh: Household) -> np.ndarray:
    sp = np.full((SLOTS, len(hh.rooms)), np.nan)
    for a, b in BASELINE_TIMER:
        for i, r in enumerate(hh.rooms):
            sp[slot_of(a) : slot_of(b), i] = hh.band(r)[0]
    return sp


@dataclass
class Household:
    rooms: list[dict] = field(default_factory=lambda: [dict(r) for r in DEFAULT_ROOMS])
    edges: list[dict] = field(default_factory=lambda: [dict(e) for e in DEFAULT_EDGES])
    schedule: dict[str, list[tuple[str, str, str]]] = field(
        default_factory=lambda: {k: list(v) for k, v in DEFAULT_SCHEDULE.items()}
    )
    schedule_source: dict = field(default_factory=lambda: dict(SCHEDULE_SOURCE))
    tasks: list[FlexTask] = field(default_factory=lambda: [FlexTask(**t.__dict__) for t in DEFAULT_TASKS])
    comfort: dict[str, tuple[float, float]] = field(default_factory=dict)
    heat_source: str = "gas-boiler"
    fuse_kw: float = 13.8
    battery_kwh: float = 0.0
    battery_kw: float = 0.0

    def room_ids(self) -> list[str]:
        return [r["id"] for r in self.rooms]

    def occupancy(self) -> dict[str, np.ndarray]:
        return occupancy_from_schedule(self.schedule, self.room_ids())

    def band(self, room: dict) -> tuple[float, float]:
        if room["id"] in self.comfort:
            return self.comfort[room["id"]]
        return COMFORT_DEFAULTS.get(room.get("kind", "other"), (19.0, 23.5))

    def comfort_bands(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        occ = self.occupancy()
        n = len(self.rooms)
        lo = np.full((SLOTS, n), SETBACK_C)
        hi = np.full((SLOTS, n), EMPTY_MAX_C)
        used = np.zeros((SLOTS, n), dtype=bool)
        for i, r in enumerate(self.rooms):
            mn, mx = self.band(r)
            o = occ[r["id"]] > 0
            used[:, i] = o
            lo[o, i] = mn
            hi[o, i] = mx
        return lo, hi, used

    def water_events(self) -> list[tuple[int, str, str | None]]:
        return default_water_events(self.schedule, self.tasks)

    def hot_water_draw_kwh(self) -> np.ndarray:
        draw = np.zeros(SLOTS)
        dt = TANK["setC"] - TANK["mainsC"]
        for s, use, _ in self.water_events():
            u = WATER_USES[use]
            draw[min(s, SLOTS - 1)] += u.litres * u.hot_fraction * KWH_PER_L_K * dt
        return draw

    def gains_w(self) -> np.ndarray:
        occ = self.occupancy()
        return np.stack([occ[r] * 80.0 for r in self.room_ids()], axis=1)
