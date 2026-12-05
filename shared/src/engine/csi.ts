import type { DataSource } from "./core";

export type Keypoint = { name: string; x: number; y: number; c?: number };

export type CsiPose = {
  kind: "regressed" | "prior";
  label: string;
  keypoints: Keypoint[];
  edges: [number, number][];
  source: DataSource;
  frames?: Keypoint[][];
  fps?: number;
};

export type CsiBreathing = {
  bpm: number;
  confidence: number;
  trace: number[];
  sampleRateHz: number;
  source: DataSource;
  referenceBpm?: number | null;
};

export type CsiInference = {
  presence: { occupied: boolean; prob: number };
  activity: { label: string; confidence: number; probs: Record<string, number> };
  pose?: CsiPose;
  breathing?: CsiBreathing;
  model: string;
  latencyMs: number;
  sources?: Record<string, DataSource>;
};

export type CsiWindow = {
  id: string;
  t: string;
  room: string;
  link: string;
  subcarriers: number;
  samples: number;
  sampleRateHz: number;
  amplitude: number[][];
  inference: CsiInference;
  truth?: { activity?: string; person?: string; sampleId?: string };
  source: DataSource;
};

export type CsiSample = {
  id: string;
  activity: string;
  dataset: string;
  durationS: number;
  subcarriers: number;
  source: DataSource;
  family?: string;
  model?: string;
  split?: string;
  recording?: string;
};

export type CsiHint = {
  room: string;
  presenceProb: number;
  activity: string;
  confidence: number;
  person?: string;
  windowId: string;
  model: string;
  t: string;
};

export type CsiSamplesResponse = { samples: CsiSample[]; activities: string[] };

export type CsiInferRequest = { sampleId?: string; room?: string; activity?: string };
export type CsiInferResponse = { window: CsiWindow };
