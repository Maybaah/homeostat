export type HomeEventKind =
  | "leak"
  | "drip"
  | "kettle"
  | "door"
  | "fall"
  | "washing"
  | "washing_done"
  | "fridge"
  | "fridge_anomaly"
  | "glass"
  | "smoke"
  | "speech"
  | "other"
  | "custom";

export type Scored = { label: string; confidence: number };

export type Hysteresis = { on: number; off: number; minOnFrames: number; holdMs: number; cooldownMs: number };

export type ThresholdsFile = {
  classes: string[];
  labels: Record<string, string>;
  homeEvent: Record<string, HomeEventKind>;
  hysteresis: Record<string, Hysteresis>;
  speech: { audiosetIndex: number; threshold: number; headThreshold: number };
  silenceDb: number;
  fewShotThreshold: number;
  fridgeAnomaly: { mu: number[]; sd: number[]; suggestedThreshold?: number } | null;
  temporalState?: number;
  useTemporal?: boolean;
};

export type AudioFrame = {
  t: number;
  rmsDb: number;
  silent: boolean;
  speech: boolean;
  label: string;
  classId: string;
  homeEvent: HomeEventKind;
  confidence: number;
  probs: Record<string, number>;
  topK: Scored[];
  embedding?: Float32Array;
  fewShot?: { label: string; similarity: number };
  fridgeAnomaly?: { score: number; threshold: number; baseline: "dataset" | "calibrated"; experimental: true };
  latencyMs: number;
};

export type AudioDetection = {
  id: string;
  label: string;
  classId: string;
  homeEvent: HomeEventKind;
  confidence: number;
  topK: Scored[];
  t: number;
  at: string;
  fewShot?: boolean;
  experimental?: boolean;
};

export type TimelineEntry = AudioDetection & { endT?: number; peak: number };

export type FewShotPrototype = {
  label: string;
  vector: number[];
  examples: number;
  threshold: number;
  createdAt: string;
};

export type PrototypeStore = {
  load(): Promise<FewShotPrototype[]>;
  save(p: FewShotPrototype): Promise<void>;
  remove(label: string): Promise<void>;
};

export type AudioInput = Float32Array | ArrayBuffer | Uint8Array;

export type AudioEngineOptions = {
  modelBaseUrl?: string;
  wasmPaths?: string;
  fetchBytes?: (url: string) => Promise<ArrayBuffer>;
  topK?: number;
  temporal?: boolean;
  timelineMs?: number;
  store?: PrototypeStore;
  now?: () => number;
};

export type EngineStatus = "idle" | "loading" | "ready" | "listening" | "error";

export type AudioEngineEvents = {
  frame: AudioFrame;
  logmel: { frame: Float32Array; index: number; t: number };
  detection: AudioDetection;
  detectionEnd: TimelineEntry;
  speech: { t: number; confidence: number };
  status: EngineStatus;
  error: Error;
};
