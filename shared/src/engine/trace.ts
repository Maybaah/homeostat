import type { DataSource } from "./core";

export type TraceStage = "sense" | "infer" | "fuse" | "decide" | "act" | "learn" | "plan";

export type TraceEvent = {
  id: string;
  t: string;
  stage: TraceStage;
  module: string;
  title: string;
  detail?: string;
  room?: string;
  person?: string;
  causes?: string[];
  latencyMs?: number;
  data?: Record<string, unknown>;
  source: DataSource;
};

export type TraceChainResponse = { root: string; events: TraceEvent[] };
