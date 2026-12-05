import type { DataSource } from "./core";

export type AudioOrigin = "browser" | "twin" | "hardware";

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
  | "other";

export type Severity = "info" | "warning" | "alert";

export type HomeEvent = { kind: HomeEventKind; severity: Severity; message: string };

export type AudioEventSource = { nodeId: string; nodeName: string; room: string; confidence: number; levelDb?: number };

export type AudioEvent = {
  id: string;
  t: string;
  room: string;
  label: string;
  confidence: number;
  origin: AudioOrigin;
  homeEvent?: HomeEvent;
  topk?: { label: string; confidence: number }[];
  fewShot?: boolean;
  sources?: AudioEventSource[];
  source: DataSource;
};

export type AudioClass = { id: string; label: string; homeEvent?: HomeEventKind; severity: Severity };

export type AudioClassesResponse = { classes: AudioClass[]; model?: string };

export type AudioEventRequest = {
  room?: string;
  label: string;
  confidence: number;
  topk?: { label: string; confidence: number }[];
  fewShot?: boolean;
  device?: string;
  classId?: string;
  nodeId?: string;
  nodeName?: string;
  levelDb?: number;
  t?: number;
};

export type AudioEventResponse = { event: AudioEvent; traceId: string };

export type AudioNodeHeartbeat = { nodeId: string; nodeName?: string; room?: string; levelDb?: number; listening?: boolean };

export type AudioNode = {
  nodeId: string;
  nodeName: string;
  room: string;
  lastSeen: string;
  levelDb?: number;
  lastLabel?: string;
  lastConfidence?: number;
  lastHeard?: string;
};

export type AudioNodesResponse = { nodes: AudioNode[]; windowS: number; staleS: number };
