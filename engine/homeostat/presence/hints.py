from __future__ import annotations

from dataclasses import dataclass

import numpy as np

PERSON_APPLIANCES = {
    "kettle": "kitchen",
    "microwave": "kitchen",
    "toaster": "kitchen",
    "hob": "kitchen",
    "oven": "kitchen",
    "tv": "living",
    "hairdryer": "bathroom",
    "shower": "bathroom",
    "electric_shower": "bathroom",
    "computer": "study",
    "desk_lamp": "study",
    "laptop": "study",
    "console": "living",
    "dishwasher": "kitchen",
    "washing_machine": "kitchen",
}

PERSON_SOUNDS = {
    "kettle",
    "door",
    "water",
    "tap",
    "pour",
    "running_water",
    "footsteps",
    "dishes",
    "cutlery",
    "toilet_flush",
    "shower",
    "speech",
    "glass",
    "impact",
    "fall",
    "drip",
}

SOUND_FROM_HOME_EVENT = {
    "kettle": True,
    "door": True,
    "fall": True,
    "glass": True,
    "speech": True,
    "leak": False,
    "drip": False,
    "washing": False,
    "washing_done": False,
    "fridge": False,
    "fridge_anomaly": False,
    "smoke": False,
    "other": False,
}


def appliance_room(appliance: str, room: str | None, kind_to_room: dict[str, str]) -> str | None:
    if room:
        return room
    kind = PERSON_APPLIANCES.get(appliance)
    return kind_to_room.get(kind) if kind else None


def appliance_implies_person(appliance: str) -> bool:
    return appliance.lower() in PERSON_APPLIANCES


def sound_implies_person(label: str, home_event: str | None = None) -> bool:
    if home_event is not None and home_event in SOUND_FROM_HOME_EVENT:
        return SOUND_FROM_HOME_EVENT[home_event]
    lab = label.lower().replace(" ", "_")
    return any(s in lab for s in PERSON_SOUNDS)


@dataclass
class CsiHint:
    room: str
    presence_prob: float
    activity: str | None = None
    confidence: float = 1.0
    t: float = 0.0
    synthetic: bool = True


class CsiSim:
    """Stand-in for the CSI presence classifier output on one room link (labelled synthetic).
    Moving people are detected well, still people weakly, and motion in an adjacent room leaks in."""

    def __init__(
        self,
        rng: np.random.Generator,
        p_moving: float = 0.9,
        p_still: float = 0.7,
        p_empty: float = 0.12,
        leak: float = 0.15,
    ):
        self.rng = rng
        self.p_moving = p_moving
        self.p_still = p_still
        self.p_empty = p_empty
        self.leak = leak

    def hint(
        self, room: str, intensities: list[float], neighbour_moving: bool, activity: str | None, t: float
    ) -> CsiHint:
        if intensities:
            moving = max(intensities)
            mean = self.p_still + (self.p_moving - self.p_still) * min(1.0, moving / 0.45)
        else:
            mean = self.p_empty + (self.leak if neighbour_moving else 0.0)
        conc = 8.0
        p = float(self.rng.beta(mean * conc, (1 - mean) * conc))
        return CsiHint(room=room, presence_prob=p, activity=activity if intensities else "empty", confidence=0.8, t=t)


class HintTracker:
    """Last time an anonymous 'someone is here' hint was seen per (method, room)."""

    def __init__(self):
        self.last: dict[tuple[str, str], float] = {}
        self.labels: dict[tuple[str, str], str] = {}

    def add(self, method: str, room: str, t: float, label: str = "") -> None:
        self.last[(method, room)] = t
        self.labels[(method, room)] = label

    def age(self, method: str, room: str, t: float) -> float | None:
        last = self.last.get((method, room))
        return None if last is None else max(0.0, t - last)
