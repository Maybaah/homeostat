from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..models.home import RoomIntelligence, Skill, SkillDefinition, SkillRequirement

if TYPE_CHECKING:
    from ..core import Engine

PRESENCE = ("method:ble", "method:thermal", "method:motion", "method:csi")
COMFORT_OUT = ("out:light", "out:heating", "out:speaker", "out:tv")
CALIBRATION_SCALE = 400.0


@dataclass(frozen=True)
class Req:
    label: str
    any_of: tuple[str, ...]


@dataclass(frozen=True)
class SkillDef:
    id: str
    label: str
    description: str
    weight: float
    requires: tuple[Req, ...]


P = Req("presence sensing (BLE, thermal, motion or CSI)", PRESENCE)

SKILLS: tuple[SkillDef, ...] = (
    SkillDef(
        "lights_follow",
        "Lights follow people",
        "Lights switch on where someone is and off when they leave.",
        3.0,
        (P, Req("a light", ("out:light",))),
    ),
    SkillDef(
        "daylight_dimming",
        "Daylight-aware dimming",
        "Dims or skips the light when there is enough daylight.",
        1.5,
        (P, Req("a light", ("out:light",)), Req("illuminance sensor", ("in:illuminance",))),
    ),
    SkillDef(
        "personal_prefs",
        "Personal preferences",
        "Knows who is in the room and uses their light, heat and volume preferences.",
        2.0,
        (Req("identity (BLE phone or watch)", ("method:ble",)), Req("a light, radiator, speaker or TV", COMFORT_OUT)),
    ),
    SkillDef(
        "fair_compromise",
        "Fair compromise",
        "With two or more people, picks the setting that minimises the worst dissatisfaction.",
        1.5,
        (
            Req("identity (BLE phone or watch)", ("method:ble",)),
            Req("a light, radiator, speaker or TV", COMFORT_OUT),
            Req("2+ people in the home", ("people:2",)),
        ),
    ),
    SkillDef(
        "pre_condition",
        "Pre-light and pre-warm",
        "Lights or warms the room someone is heading to.",
        1.5,
        (
            P,
            Req("a door, opening or stairs to another room", ("edge",)),
            Req("a light or radiator", ("out:light", "out:heating")),
        ),
    ),
    SkillDef(
        "heat_occupied",
        "Heat only occupied rooms",
        "Heats rooms that are in use and sets back empty ones.",
        2.0,
        (P, Req("a radiator valve", ("out:heating",)), Req("temperature sensor", ("in:temperature",))),
    ),
    SkillDef(
        "appliance_activity",
        "Activity from appliances",
        "Infers activity (cooking, laundry) from the power meter.",
        1.0,
        (Req("power meter", ("in:power",)),),
    ),
    SkillDef(
        "leak_fall",
        "Leak and fall alerts",
        "Hears running water with nobody there and impacts that may be a fall.",
        1.5,
        (Req("microphone", ("in:microphone",)),),
    ),
    SkillDef(
        "volume_follows",
        "Volume follows people and quiet hours",
        "Sets speaker and TV volume to whoever is listening and caps it at night.",
        1.0,
        (P, Req("a speaker or TV", ("out:speaker", "out:tv"))),
    ),
    SkillDef(
        "csi_activity",
        "Activity without cameras",
        "Wi-Fi CSI shows sitting, walking or a fall.",
        1.0,
        (Req("Wi-Fi CSI link", ("in:csi",)),),
    ),
)
SKILL_BY_ID = {s.id: s for s in SKILLS}


def catalog() -> list[SkillDefinition]:
    return [
        SkillDefinition(
            id=s.id,
            label=s.label,
            description=s.description,
            weight=s.weight,
            requires=[SkillRequirement(label=r.label, any_of=list(r.any_of)) for r in s.requires],
        )
        for s in SKILLS
    ]


def capabilities(engine: Engine, room: str) -> set[str]:
    st = engine.state
    caps: set[str] = set()
    for i in st.inputs_in(room):
        caps.add(f"in:{i.kind}")
        if i.method and st.methods.get(i.method, True):
            caps.add(f"method:{i.method}")
    for o in st.outputs_in(room):
        caps.add(f"out:{o.kind}")
    if st.neighbors(room):
        caps.add("edge")
    if len(st.people) >= 2:
        caps.add("people:2")
    return caps


def unlocked(engine: Engine, room: str) -> set[str]:
    caps = capabilities(engine, room)
    return {s.id for s in SKILLS if all(any(t in caps for t in r.any_of) for r in s.requires)}


class SkillsLadder:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.observations: dict[str, int] = {}

    def observe(self, room: str, n: int = 1) -> None:
        self.observations[room] = self.observations.get(room, 0) + n

    def calibration(self, room: str) -> float:
        return round(1 - math.exp(-self.observations.get(room, 0) / CALIBRATION_SCALE), 3)

    def evaluate(self, room: str, active: set[str]) -> RoomIntelligence:
        caps = capabilities(self.e, room)
        skills = []
        total = sum(s.weight for s in SKILLS)
        got = 0.0
        for s in SKILLS:
            missing = [r.label for r in s.requires if not any(t in caps for t in r.any_of)]
            ok = not missing
            if ok:
                got += s.weight
            skills.append(
                Skill(
                    id=s.id,
                    label=s.label,
                    description=s.description,
                    requires=[r.label for r in s.requires],
                    missing=missing,
                    unlocked=ok,
                    active=ok and s.id in active,
                    weight=s.weight,
                )
            )
        cal = self.calibration(room)
        iq = round(100 * (got / total) * (0.6 + 0.4 * cal), 1)
        return RoomIntelligence(
            room=room, iq=iq, skills=skills, observations=self.observations.get(room, 0), calibration=cal
        )
