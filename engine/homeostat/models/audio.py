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


class AudioEventResponse(Model):
    event: AudioEvent
    trace_id: str
