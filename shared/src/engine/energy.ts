import type { DataSource } from "./core";

export type Carrier = "electricity" | "gas" | "heat" | "water";

export type FlowNodeKind = "source" | "carrier" | "appliance" | "room" | "person";

export type FlowNode = { id: string; label: string; kind: FlowNodeKind; carrier?: Carrier };

export type FlowLink = { source: string; target: string; value: number; unit: string; carrier: Carrier };

export type FlowGraph = { t: string; nodes: FlowNode[]; links: FlowLink[]; source: DataSource };

export type MarketSlot = { start: string; priceP: number; carbonG: number; forecast?: boolean };

export type MarketResponse = {
  date: string;
  region: string;
  slots: MarketSlot[];
  priceSource: DataSource;
  carbonSource: DataSource;
};

export type PlanSlot = MarketSlot & { baselineKw: number; plannedKw: number };

export type ScheduledLoad = {
  appliance: string;
  label: string;
  baselineStart: string;
  plannedStart: string;
  durationMin: number;
  kwh: number;
  flexible: boolean;
};

export type RoomHeatingPlan = { room: string; baselineC: number[]; plannedC: number[] };

export type PlanSavings = {
  costGbp: number;
  carbonKg: number;
  baselineCostGbp: number;
  plannedCostGbp: number;
  baselineCarbonKg: number;
  plannedCarbonKg: number;
};

export type SolverStats = {
  name: string;
  status: string;
  timeMs: number;
  variables: number;
  constraints: number;
  objective: number;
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
};

export type PlanResponse = { plan: DayPlan };
export type PlanApplyRequest = { eco: number };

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
};
