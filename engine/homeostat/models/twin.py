from typing import Literal

from .base import Model
from .comfort import Clothing
from .core import ClockState, DataSource

Posture = Literal["standing", "sitting", "lying", "fallen"]
ScenarioId = Literal[
    "demo-day", "morning-rush", "hoodie-day", "light-conflict", "kettle", "leak", "fall", "empty-house"
]
TwinTriggerKind = Literal["appliance", "sound", "water", "fall"]


class PersonTruth(Model):
    person: str
    room: str
    activity: str
    posture: Posture
    clothing: Clothing
    since: str


class ScenarioInfo(Model):
    id: ScenarioId
    label: str
    description: str
    starts_at: str
    beats: list[str]


class TwinControlRequest(Model):
    action: Literal["play", "pause", "speed", "seek", "scenario", "reset"]
    speed: float | None = None
    t: str | None = None
    scenario: ScenarioId | None = None
    seed: int | None = None


class TwinControlResponse(Model):
    clock: ClockState
    scenario: ScenarioInfo | None = None


class TwinMoveRequest(Model):
    person: str
    room: str


class TwinMoveResponse(Model):
    truth: PersonTruth


class TwinTriggerRequest(Model):
    kind: TwinTriggerKind
    room: str | None = None
    person: str | None = None
    appliance: str | None = None
    sound: str | None = None
    on: bool | None = None
    duration_s: float | None = None


class TwinTriggerResponse(Model):
    ok: Literal[True] = True
    trace_id: str


class TwinAppliance(Model):
    id: str
    label: str
    room: str
    nominal_w: float
    on: bool


class TwinStateResponse(Model):
    clock: ClockState
    truth: list[PersonTruth]
    appliances: list[TwinAppliance]
    scenarios: list[ScenarioInfo]
    source: DataSource


class ScheduleSegment(Model):
    start: str
    end: str
    room: str
    activity: str
    posture: Posture


class PersonSchedule(Model):
    person: str
    segments: list[ScheduleSegment]


class TwinScheduleResponse(Model):
    day: str
    seed: int
    people: list[PersonSchedule]


class ScenariosResponse(Model):
    scenarios: list[ScenarioInfo]
