import type { DataSource } from "./core";

export type KnownAppliance = "kettle" | "fridge" | "washing_machine" | "dishwasher" | "microwave";

export type ApplianceEstimate = {
  id: string;
  label: string;
  room?: string;
  estimateW: number;
  truthW?: number;
  on: boolean;
  confidence?: number;
  source: DataSource;
};

export type PowerFrame = {
  t: string;
  aggregateW: number;
  residualW: number;
  appliances: ApplianceEstimate[];
  truth?: { totalW: number; perAppliance: Record<string, number> };
  model: string;
  source: DataSource;
};

export type PowerHistoryResponse = { frames: PowerFrame[] };
