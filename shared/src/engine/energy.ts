import type { DataSource } from "./core";

export type CurrencyCode = "PLN" | "GBP";

/** Display currency. Money fields without a currency suffix are in `code` (amounts in major units, unit prices in major units per kWh); fields suffixed Gbp / P stay in the tariff's own GBP / pence. */
export type CurrencyInfo = {
  code: CurrencyCode;
  symbol: string;
  minor: string;
  unitPrice: string;
  rate: number;
  rateDate: string;
  base: "GBP";
  source: DataSource;
};

export type EnergySettings = { currency: CurrencyInfo; available: CurrencyCode[] };
export type EnergySettingsRequest = { currency: CurrencyCode };

export type Carrier = "electricity" | "gas" | "heat" | "water";

export type FlowNodeKind = "source" | "carrier" | "appliance" | "room" | "person" | "sink";

export type FlowNode = { id: string; label: string; kind: FlowNodeKind; carrier?: Carrier };

export type FlowLink = { source: string; target: string; value: number; unit: string; carrier: Carrier };

export type FlowRates = {
  electricityKw: number;
  gasKw: number;
  heatKw: number;
  waterLpm: number;
  costGbpPerH: number;
  co2KgPerH: number;
  priceP: number;
  carbonG: number;
  costPerH?: number;
  price?: number;
};

export type FlowAttribution = {
  person: string;
  electricityKw: number;
  heatKw: number;
  waterLpm: number;
  costGbpPerH: number;
  co2KgPerH: number;
  costPerH?: number;
};

export type FlowGraph = {
  t: string;
  nodes: FlowNode[];
  links: FlowLink[];
  source: DataSource;
  rates?: FlowRates;
  attribution?: FlowAttribution[];
  currency?: CurrencyInfo;
};

export type MarketSlot = { start: string; priceP: number; carbonG: number; forecast?: boolean; price?: number };

export type MarketResponse = {
  date: string;
  region: string;
  slots: MarketSlot[];
  priceSource: DataSource;
  carbonSource: DataSource;
  product?: string;
  gasP?: number;
  gasCarbonG?: number;
  gasSource?: DataSource;
  outdoorC?: number[];
  weatherSource?: DataSource;
  carbonNationalG?: number[];
  fetchedAt?: Record<string, string>;
  forecasts?: ForecastSeries[];
  forecastCard?: Record<string, unknown>;
  gasPrice?: number;
  currency?: CurrencyInfo;
};

export type PlanSlot = MarketSlot & {
  baselineKw: number;
  plannedKw: number;
  baseLoadKw?: number;
  plannedP10Kw?: number;
  plannedP90Kw?: number;
  baselineP10Kw?: number;
  baselineP90Kw?: number;
  baselineGasKw?: number;
  plannedGasKw?: number;
  baselineHeatKw?: number;
  plannedHeatKw?: number;
  outdoorC?: number;
};

export type ScheduledLoad = {
  appliance: string;
  label: string;
  baselineStart: string;
  plannedStart: string;
  durationMin: number;
  kwh: number;
  flexible: boolean;
  room?: string;
  windowStart?: string;
  deadline?: string;
  reason?: string;
  baselineCostP?: number;
  plannedCostP?: number;
  baselineCost?: number;
  plannedCost?: number;
  baselineCarbonG?: number;
  plannedCarbonG?: number;
};

export type RoomHeatingPlan = {
  room: string;
  baselineC: number[];
  plannedC: number[];
  baselineKw?: number[];
  plannedKw?: number[];
  occupied?: boolean[];
  minC?: number[];
  maxC?: number[];
  reason?: string;
};

export type HotWaterPlan = {
  baselineKw: number[];
  plannedKw: number[];
  baselineTankKwh: number[];
  plannedTankKwh: number[];
  drawKwh: number[];
};

export type HeatSource = "gas-boiler" | "heat-pump";

export type PlanSavings = {
  costGbp: number;
  carbonKg: number;
  baselineCostGbp: number;
  plannedCostGbp: number;
  baselineCarbonKg: number;
  plannedCarbonKg: number;
  baselineComfort?: number;
  plannedComfort?: number;
  baselineDegreeHoursOutside?: number;
  plannedDegreeHoursOutside?: number;
  cost?: number;
  baselineCost?: number;
  plannedCost?: number;
};

export type SolverStats = {
  name: string;
  status: string;
  timeMs: number;
  variables: number;
  constraints: number;
  objective: number;
  binaries?: number;
  mipGap?: number;
};

export type DayPlan = {
  id: string;
  date: string;
  eco: number;
  slots: PlanSlot[];
  loads: ScheduledLoad[];
  heating: RoomHeatingPlan[];
  savings: PlanSavings;
  solver: SolverStats;
  headline: string;
  applied: boolean;
  source: DataSource;
  heatSource?: HeatSource;
  hotWater?: HotWaterPlan;
  inputs?: Record<string, DataSource>;
  assumptions?: string[];
  currency?: CurrencyInfo;
};

export type PlanResponse = { plan: DayPlan };
export type PlanApplyRequest = { eco: number; heatSource?: HeatSource };

export type ForecastSeries = {
  label: string;
  unit: string;
  t: string[];
  actual: (number | null)[];
  p10: number[];
  p50: number[];
  p90: number[];
  model: string;
  source: DataSource;
  datasetDay?: string;
};
