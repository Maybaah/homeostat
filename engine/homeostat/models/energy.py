from typing import Any, Literal

from .base import Model
from .core import DataSource

Carrier = Literal["electricity", "gas", "heat", "water"]
FlowNodeKind = Literal["source", "carrier", "appliance", "room", "person", "sink"]


class CurrencyInfo(Model):
    code: Literal["PLN", "GBP"]
    symbol: str
    minor: str
    unit_price: str
    rate: float
    rate_date: str
    base: Literal["GBP"]
    source: DataSource


class EnergySettings(Model):
    currency: CurrencyInfo
    available: list[str]


class EnergySettingsRequest(Model):
    currency: Literal["PLN", "GBP"]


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


class FlowRates(Model):
    electricity_kw: float
    gas_kw: float
    heat_kw: float
    water_lpm: float
    cost_gbp_per_h: float
    co2_kg_per_h: float
    price_p: float
    carbon_g: float
    cost_per_h: float | None = None
    price: float | None = None


class FlowAttribution(Model):
    person: str
    electricity_kw: float
    heat_kw: float
    water_lpm: float
    cost_gbp_per_h: float
    co2_kg_per_h: float
    cost_per_h: float | None = None


class FlowGraph(Model):
    t: str
    nodes: list[FlowNode]
    links: list[FlowLink]
    source: DataSource
    rates: FlowRates | None = None
    attribution: list[FlowAttribution] | None = None
    currency: CurrencyInfo | None = None


class MarketSlot(Model):
    start: str
    price_p: float
    carbon_g: float
    forecast: bool | None = None
    price: float | None = None


class MarketResponse(Model):
    date: str
    region: str
    slots: list[MarketSlot]
    price_source: DataSource
    carbon_source: DataSource
    product: str | None = None
    gas_p: float | None = None
    gas_carbon_g: float | None = None
    gas_source: DataSource | None = None
    outdoor_c: list[float] | None = None
    weather_source: DataSource | None = None
    carbon_national_g: list[float] | None = None
    fetched_at: dict[str, str] | None = None
    forecasts: list["ForecastSeries"] | None = None
    forecast_card: dict[str, Any] | None = None
    gas_price: float | None = None
    currency: CurrencyInfo | None = None


class PlanSlot(MarketSlot):
    baseline_kw: float
    planned_kw: float
    base_load_kw: float | None = None
    planned_p10_kw: float | None = None
    planned_p90_kw: float | None = None
    baseline_p10_kw: float | None = None
    baseline_p90_kw: float | None = None
    baseline_gas_kw: float | None = None
    planned_gas_kw: float | None = None
    baseline_heat_kw: float | None = None
    planned_heat_kw: float | None = None
    outdoor_c: float | None = None


class ScheduledLoad(Model):
    appliance: str
    label: str
    baseline_start: str
    planned_start: str
    duration_min: float
    kwh: float
    flexible: bool
    room: str | None = None
    window_start: str | None = None
    deadline: str | None = None
    reason: str | None = None
    baseline_cost_p: float | None = None
    planned_cost_p: float | None = None
    baseline_cost: float | None = None
    planned_cost: float | None = None
    baseline_carbon_g: float | None = None
    planned_carbon_g: float | None = None


class RoomHeatingPlan(Model):
    room: str
    baseline_c: list[float]
    planned_c: list[float]
    baseline_kw: list[float] | None = None
    planned_kw: list[float] | None = None
    occupied: list[bool] | None = None
    min_c: list[float] | None = None
    max_c: list[float] | None = None
    reason: str | None = None


class HotWaterPlan(Model):
    baseline_kw: list[float]
    planned_kw: list[float]
    baseline_tank_kwh: list[float]
    planned_tank_kwh: list[float]
    draw_kwh: list[float]


class PlanSavings(Model):
    cost_gbp: float
    carbon_kg: float
    baseline_cost_gbp: float
    planned_cost_gbp: float
    baseline_carbon_kg: float
    planned_carbon_kg: float
    baseline_comfort: float | None = None
    planned_comfort: float | None = None
    baseline_degree_hours_outside: float | None = None
    planned_degree_hours_outside: float | None = None
    cost: float | None = None
    baseline_cost: float | None = None
    planned_cost: float | None = None


class SolverStats(Model):
    name: str
    status: str
    time_ms: float
    variables: int
    constraints: int
    objective: float
    binaries: int | None = None
    mip_gap: float | None = None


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
    heat_source: Literal["gas-boiler", "heat-pump"] | None = None
    hot_water: HotWaterPlan | None = None
    inputs: dict[str, DataSource] | None = None
    assumptions: list[str] | None = None
    currency: CurrencyInfo | None = None


class PlanResponse(Model):
    plan: DayPlan


class PlanApplyRequest(Model):
    eco: float
    heat_source: Literal["gas-boiler", "heat-pump"] | None = None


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
    dataset_day: str | None = None


MarketResponse.model_rebuild()
