from typing import Literal

from .base import Model
from .core import DataSource

Carrier = Literal["electricity", "gas", "heat", "water"]
FlowNodeKind = Literal["source", "carrier", "appliance", "room", "person"]


class FlowNode(Model):
    id: str
    label: str
    kind: FlowNodeKind
    carrier: Carrier | None = None


class FlowLink(Model):
    source: str
    target: str
    value: float
    unit: str
    carrier: Carrier


class FlowGraph(Model):
    t: str
    nodes: list[FlowNode]
    links: list[FlowLink]
    source: DataSource


class MarketSlot(Model):
    start: str
    price_p: float
    carbon_g: float
    forecast: bool | None = None


class MarketResponse(Model):
    date: str
    region: str
    slots: list[MarketSlot]
    price_source: DataSource
    carbon_source: DataSource


class PlanSlot(MarketSlot):
    baseline_kw: float
    planned_kw: float


class ScheduledLoad(Model):
    appliance: str
    label: str
    baseline_start: str
    planned_start: str
    duration_min: float
    kwh: float
    flexible: bool


class RoomHeatingPlan(Model):
    room: str
    baseline_c: list[float]
    planned_c: list[float]


class PlanSavings(Model):
    cost_gbp: float
    carbon_kg: float
    baseline_cost_gbp: float
    planned_cost_gbp: float
    baseline_carbon_kg: float
    planned_carbon_kg: float


class SolverStats(Model):
    name: str
    status: str
    time_ms: float
    variables: int
    constraints: int
    objective: float


class DayPlan(Model):
    id: str
    date: str
    eco: float
    slots: list[PlanSlot]
    loads: list[ScheduledLoad]
    heating: list[RoomHeatingPlan]
    savings: PlanSavings
    solver: SolverStats
    headline: str
    applied: bool
    source: DataSource


class PlanResponse(Model):
    plan: DayPlan


class PlanApplyRequest(Model):
    eco: float


class ForecastSeries(Model):
    label: str
    unit: str
    t: list[str]
    actual: list[float | None]
    p10: list[float]
    p50: list[float]
    p90: list[float]
    model: str
    source: DataSource
