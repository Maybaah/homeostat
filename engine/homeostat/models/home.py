from typing import Literal

from .base import Model
from .comfort import ComfortDecision, Person
from .core import ClockState, DataSource, ModuleInfo
from .presence import PresenceBelief, SensingMethod
from .twin import PersonTruth

RoomKind = Literal["hall", "living", "kitchen", "landing", "bedroom", "study", "bathroom", "other"]
EdgeVia = Literal["door", "open", "stairs"]
InputKind = Literal[
    "ble",
    "thermal",
    "motion",
    "csi",
    "power",
    "microphone",
    "temperature",
    "humidity",
    "illuminance",
    "door",
    "water",
    "camera",
]
OutputKind = Literal["light", "heating", "speaker", "tv", "blind", "alert", "plug", "fan"]
OutputMode = Literal["auto", "manual"]
HomePreset = Literal["bare", "uk-terrace"]
InputValue = float | int | str | bool | None


class RoomPlan(Model):
    x: float
    y: float
    w: float
    h: float


class Room(Model):
    id: str
    name: str
    kind: RoomKind
    floor: int
    plan: RoomPlan


class Edge(Model):
    id: str
    a: str
    b: str
    via: EdgeVia


class RoomInput(Model):
    keep_null = frozenset({"value"})
    id: str
    room: str
    kind: InputKind
    method: SensingMethod | None = None
    label: str
    value: InputValue = None
    unit: str | None = None
    confidence: float | None = None
    source: DataSource
    device: str | None = None


class RoomOutput(Model):
    id: str
    room: str
    kind: OutputKind
    label: str
    on: bool = False
    level: float | None = None
    target: float | None = None
    unit: str | None = None
    reason_trace_id: str | None = None
    mode: OutputMode | None = None


class Skill(Model):
    id: str
    label: str
    description: str
    requires: list[str]
    missing: list[str]
    unlocked: bool
    active: bool
    weight: float | None = None


class RoomIntelligence(Model):
    room: str
    iq: float
    skills: list[Skill]
    observations: int
    calibration: float


class RoomDynamics(Model):
    room: str
    temp_c: float
    humidity: float
    lux: float
    noise_db: float
    power_w: float
    occupancy: int


class HomeState(Model):
    version: int
    preset: Literal["bare", "uk-terrace", "custom"]
    clock: ClockState
    rooms: list[Room]
    edges: list[Edge]
    people: list[Person]
    inputs: list[RoomInput]
    outputs: list[RoomOutput]
    methods: dict[SensingMethod, bool]
    beliefs: list[PresenceBelief]
    truth: list[PersonTruth]
    dynamics: list[RoomDynamics]
    intelligence: list[RoomIntelligence]
    comfort: list[ComfortDecision]
    modules: list[ModuleInfo]


class HomeResetRequest(Model):
    preset: HomePreset


class CreateRoomRequest(Model):
    id: str | None = None
    name: str
    kind: RoomKind = "other"
    floor: int = 0
    plan: RoomPlan | None = None
    connect_to: list[str] | None = None


class UpdateRoomRequest(Model):
    name: str | None = None
    kind: RoomKind | None = None
    floor: int | None = None
    plan: RoomPlan | None = None


class CreateEdgeRequest(Model):
    a: str
    b: str
    via: EdgeVia = "door"


class CreateInputRequest(Model):
    room: str
    kind: InputKind
    method: SensingMethod | None = None
    label: str | None = None
    device: str | None = None


class UpdateInputRequest(Model):
    label: str | None = None
    value: InputValue = None
    confidence: float | None = None
    method: SensingMethod | None = None


class CreateOutputRequest(Model):
    room: str
    kind: OutputKind
    label: str | None = None


class UpdateOutputRequest(Model):
    label: str | None = None
    on: bool | None = None
    level: float | None = None
    target: float | None = None
    mode: OutputMode | None = None


class RoomsResponse(Model):
    rooms: list[Room]


class EdgesResponse(Model):
    edges: list[Edge]


class InputsResponse(Model):
    inputs: list[RoomInput]


class OutputsResponse(Model):
    outputs: list[RoomOutput]


class SkillsResponse(Model):
    rooms: list[RoomIntelligence]


class SkillRequirement(Model):
    label: str
    any_of: list[str]


class SkillDefinition(Model):
    id: str
    label: str
    description: str
    weight: float
    requires: list[SkillRequirement]


class SkillCatalogResponse(Model):
    skills: list[SkillDefinition]
