from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..models.twin import ScenarioInfo
from .people import HOODIE
from .sim import Twin


@dataclass
class Scenario:
    info: ScenarioInfo
    speed: float
    apply: Callable[[Twin], None]


def _noop(_: Twin) -> None:
    return None


def _hoodie(t: Twin) -> None:
    if "ava" in t.e.state.people:
        t.set_clothing("ava", HOODIE)


def _light_conflict(t: Twin) -> None:
    for pid in ("ben", "cleo"):
        if pid in t.e.state.people:
            t.set_activity(pid, "living", "watching TV", "sitting", 150)
    if "ava" in t.e.state.people:
        t.set_activity("ava", "bedroom", "reading", "sitting", 150)


def _kettle(t: Twin) -> None:
    if "ben" in t.e.state.people:
        t.set_activity("ben", "kitchen", "making tea", "standing", 10)
    t.resync()
    t.trigger("appliance", appliance="kettle", person="ben", duration_s=180)


def _leak(t: Twin) -> None:
    t.trigger("water", room="kitchen", duration_s=3600)


def _fall(t: Twin) -> None:
    if "ben" in t.e.state.people:
        t.set_activity("ben", "hall", "walking", "standing", 2)
        t.resync()
        t.trigger("fall", person="ben", room="hall")


def _info(id_: str, label: str, starts_at: str, description: str, beats: list[str]) -> ScenarioInfo:
    return ScenarioInfo(id=id_, label=label, description=description, starts_at=starts_at, beats=beats)  # type: ignore[arg-type]


SCENARIOS: dict[str, Scenario] = {
    s.info.id: s
    for s in [
        Scenario(
            _info(
                "demo-day",
                "Demo day",
                "06:30",
                "The whole seeded weekday from wake-up, at 10x.",
                [
                    "06:30 Ava showers",
                    "07:00-07:45 morning rush",
                    "12:15-13:30 house empty",
                    "19:15 everyone in the living room",
                    "22:15-23:10 bedtimes",
                ],
            ),
            10,
            _noop,
        ),
        Scenario(
            _info(
                "morning-rush",
                "Morning rush",
                "06:55",
                "Three people, one bathroom: showers back to back, kettle and toaster, Ava leaves on the bike.",
                [
                    "07:05 Cleo showers (8.5 kW electric shower)",
                    "07:00 Ava's kettle and toast",
                    "07:20 Ben showers",
                    "07:44 front door: Ava leaves",
                ],
            ),
            4,
            _noop,
        ),
        Scenario(
            _info(
                "hoodie-day",
                "Hoodie day",
                "19:15",
                "Ava usually likes it cool in a T-shirt; today she wears a hoodie (1.0 clo), so her ideal "
                "temperature shifts while she sits in the living room with Ben and Cleo.",
                ["Ava clothing = hoodie", "living room comfort re-decided with Ava's context shift"],
            ),
            2,
            _hoodie,
        ),
        Scenario(
            _info(
                "light-conflict",
                "Light conflict",
                "20:30",
                "Ben (loves light) and Cleo (hates it) watch TV in the living room; Ava reads upstairs. The "
                "living room picks a fair light level and shows the math.",
                ["Ben and Cleo in the living room", "light compromise between 90% and 25%"],
            ),
            1,
            _light_conflict,
        ),
        Scenario(
            _info(
                "kettle",
                "Kettle",
                "16:00",
                "Ben makes tea: a 2.8 kW kettle appears in the mains total, NILM separates it and the boil is heard.",
                ["Ben in the kitchen", "kettle on for 3 minutes", "kettle boil sound"],
            ),
            1,
            _kettle,
        ),
        Scenario(
            _info(
                "leak",
                "Leak",
                "12:40",
                "Nobody is home and water runs in the kitchen: running-water sound plus flow with no one "
                "there means a leak.",
                ["house empty", "kitchen water 2.5 L/min", "running water sound"],
            ),
            1,
            _leak,
        ),
        Scenario(
            _info(
                "fall",
                "Fall",
                "15:00",
                "Ben is home alone and falls in the hall: impact sound, lying posture, alert.",
                ["Ben walks into the hall", "impact sound", "Ben fallen in the hall"],
            ),
            1,
            _fall,
        ),
        Scenario(
            _info(
                "empty-house",
                "Empty house",
                "12:25",
                "Everyone is out between about 12:15 and 13:30: lights off, heating set back.",
                ["all three away", "outputs off", "Ben returns around 13:30"],
            ),
            5,
            _noop,
        ),
    ]
}


def apply_scenario(twin: Twin, scenario_id: str) -> ScenarioInfo:
    sc = SCENARIOS.get(scenario_id)
    if sc is None:
        raise KeyError(f"unknown scenario: {scenario_id}")
    clock = twin.e.clock
    twin.reset()
    clock.seek(sc.info.starts_at)
    clock.set_speed(sc.speed)
    clock.play()
    twin.resync()
    sc.apply(twin)
    twin.resync()
    twin.scenario = scenario_id
    clock.scenario = scenario_id
    twin.e.trace("plan", "twin.sim", f"scenario: {sc.info.label}", data={"scenario": scenario_id})
    twin.e.request_snapshot()
    return sc.info
