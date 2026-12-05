from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from .audio import AudioEvent
from .base import Model
from .comfort import ComfortDecision
from .core import ModuleInfo
from .csi import CsiWindow
from .energy import DayPlan, FlowGraph
from .hardware import HardwareDevice
from .home import HomeState, RoomDynamics, RoomInput, RoomIntelligence, RoomOutput
from .power import PowerFrame
from .presence import PresenceBelief
from .trace import TraceEvent
from .twin import PersonTruth


class Tick(Model):
    t: str
    speed: float
    playing: bool
    rooms: list[RoomDynamics]
    outputs: list[RoomOutput]
    inputs: list[RoomInput]
    beliefs: list[PresenceBelief]
    truth: list[PersonTruth]


class SnapshotMessage(Model):
    type: Literal["snapshot"] = "snapshot"
    state: HomeState


class TickMessage(Model):
    type: Literal["tick"] = "tick"
    tick: Tick


class TraceMessage(Model):
    type: Literal["trace"] = "trace"
    event: TraceEvent


class CsiWindowMessage(Model):
    type: Literal["csi.window"] = "csi.window"
    window: CsiWindow


class PowerFrameMessage(Model):
    type: Literal["power.frame"] = "power.frame"
    frame: PowerFrame


class FlowsMessage(Model):
    type: Literal["flows"] = "flows"
    graph: FlowGraph


class AudioEventMessage(Model):
    type: Literal["audio.event"] = "audio.event"
    event: AudioEvent


class ComfortMessage(Model):
    type: Literal["comfort"] = "comfort"
    decisions: list[ComfortDecision]


class PlanMessage(Model):
    type: Literal["plan"] = "plan"
    plan: DayPlan


class HardwareMessage(Model):
    type: Literal["hardware"] = "hardware"
    devices: list[HardwareDevice]


class ModulesMessage(Model):
    type: Literal["modules"] = "modules"
    modules: list[ModuleInfo]


class IntelligenceMessage(Model):
    type: Literal["intelligence"] = "intelligence"
    rooms: list[RoomIntelligence]


EngineMessage = Annotated[
    SnapshotMessage
    | TickMessage
    | TraceMessage
    | CsiWindowMessage
    | PowerFrameMessage
    | FlowsMessage
    | AudioEventMessage
    | ComfortMessage
    | PlanMessage
    | HardwareMessage
    | ModulesMessage
    | IntelligenceMessage,
    Field(discriminator="type"),
]

ENGINE_MESSAGE = TypeAdapter(EngineMessage)

MESSAGE_TYPES: tuple[str, ...] = (
    "snapshot",
    "tick",
    "trace",
    "csi.window",
    "power.frame",
    "flows",
    "audio.event",
    "comfort",
    "plan",
    "hardware",
    "modules",
    "intelligence",
)
