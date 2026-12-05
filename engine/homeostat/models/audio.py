from typing import Literal

from .base import Model
from .core import DataSource

AudioOrigin = Literal["browser", "twin", "hardware"]
HomeEventKind = Literal[
    "leak",
    "drip",
    "kettle",
    "door",
    "fall",
    "washing",
    "washing_done",
    "fridge",
    "fridge_anomaly",
    "glass",
    "smoke",
    "speech",
    "other",
]
Severity = Literal["info", "warning", "alert"]


class HomeEvent(Model):
    kind: HomeEventKind
    severity: Severity
    message: str


class LabelScore(Model):
    label: str
    confidence: float


class AudioEventSource(Model):
    node_id: str
    node_name: str
    room: str
    confidence: float
    level_db: float | None = None


class AudioEvent(Model):
    id: str
    t: str
    room: str
    label: str
    confidence: float
    origin: AudioOrigin
    home_event: HomeEvent | None = None
    topk: list[LabelScore] | None = None
    few_shot: bool | None = None
    sources: list[AudioEventSource] | None = None
    source: DataSource


class AudioClass(Model):
    id: str
    label: str
    home_event: HomeEventKind | None = None
    severity: Severity


class AudioClassesResponse(Model):
    classes: list[AudioClass]
    model: str | None = None


class AudioEventRequest(Model):
    room: str | None = None
    label: str
    confidence: float
    topk: list[LabelScore] | None = None
    few_shot: bool | None = None
    node_id: str | None = None
    node_name: str | None = None
    level_db: float | None = None
    t: float | None = None


class AudioEventResponse(Model):
    event: AudioEvent
    trace_id: str


class AudioNodeHeartbeat(Model):
    node_id: str
    node_name: str | None = None
    room: str | None = None
    level_db: float | None = None
    listening: bool | None = None


class AudioNode(Model):
    node_id: str
    node_name: str
    room: str
    last_seen: str
    level_db: float | None = None
    last_label: str | None = None
    last_confidence: float | None = None
    last_heard: str | None = None


class AudioNodesResponse(Model):
    nodes: list[AudioNode]
    window_s: float
    stale_s: float
