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

export type NilmApplianceEvent = {
  appliance: KnownAppliance;
  label: string;
  room?: string;
  on: boolean;
  estimate_w: number;
  confidence: number;
  t: string;
  trace_id: string;
};

export type NilmMetrics = { maeW: number; sae: number; f1: number; precision: number; recall: number; windows?: number };

export type NilmApplianceCard = {
  label: string;
  artifact: string;
  artifactBytes: number;
  params: number;
  onW: number;
  maxW: number;
  trainedOn: Record<string, string>;
  testedOn: string;
  metrics: NilmMetrics & { testWindows: number; onFractionTruth: number };
  onlineMetrics?: Record<string, NilmMetrics | number>;
  trainMinutes: number;
  epochs: number;
};

export type PowerCardResponse = {
  architecture: string;
  data: string;
  split: string;
  metricsNote: string;
  runtimeMode: string;
  sampleS: number;
  window: number;
  date: string;
  appliances: Partial<Record<KnownAppliance, NilmApplianceCard>>;
};
