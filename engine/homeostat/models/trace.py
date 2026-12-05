from typing import Any, Literal

from .base import Model
from .core import DataSource

TraceStage = Literal["sense", "infer", "fuse", "decide", "act", "learn", "plan"]


class TraceEvent(Model):
    id: str
    t: str
    stage: TraceStage
    module: str
    title: str
    detail: str | None = None
    room: str | None = None
    person: str | None = None
    causes: list[str] | None = None
    latency_ms: float | None = None
    data: dict[str, Any] | None = None
    source: DataSource


class TraceResponse(Model):
    events: list[TraceEvent]


class TraceChainResponse(Model):
    root: str
    events: list[TraceEvent]
