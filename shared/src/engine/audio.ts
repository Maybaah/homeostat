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
};

export type AudioEventResponse = { event: AudioEvent; traceId: string };
