from typing import Literal

from pydantic import Field

from .base import Model

DataSourceKind = Literal["dataset", "synthetic", "live-hardware", "browser", "api", "cache"]
EngineMode = Literal["twin", "hardware"]
ModuleKind = Literal["model", "algorithm", "simulator", "io"]
ModuleStatus = Literal["ready", "degraded", "stub"]


class DataSource(Model):
    kind: DataSourceKind
    name: str
    note: str | None = None


def synthetic(name: str, note: str | None = None) -> DataSource:
    return DataSource(kind="synthetic", name=name, note=note)


class ClockState(Model):
    keep_null = frozenset({"scenario"})
    t: str
    speed: float
    playing: bool
    mode: EngineMode
    seed: int
    day: str
    scenario: str | None = None


class ModelCard(Model):
    architecture: str
    params: int | None = None
    trained_on: str
    split: str
    metrics: dict[str, float]
    artifact: str | None = None


class ModuleStats(Model):
    calls: int = 0
    avg_latency_ms: float = 0.0
    last_run_at: str | None = None


class ModuleInfo(Model):
    id: str
    area: str
    label: str
    kind: ModuleKind
    description: str
    status: ModuleStatus
    source: DataSource
    card: ModelCard | None = None
    stats: ModuleStats = Field(default_factory=ModuleStats)


class PluginInfo(Model):
    area: str
    kind: Literal["real", "stub"]
    module: str
    error: str | None = None


class EngineHealthResponse(Model):
    ok: Literal[True] = True
    version: str
    mode: EngineMode
    uptime_s: float
    clients: int
    plugins: list[PluginInfo]


class ModulesResponse(Model):
    modules: list[ModuleInfo]


class ModeRequest(Model):
    mode: EngineMode
