export type SensingMethod = "ble" | "thermal" | "motion" | "csi" | "nilm" | "audio";

export const SENSING_METHODS: readonly SensingMethod[] = ["ble", "thermal", "motion", "csi", "nilm", "audio"];

export type MethodPosterior = { probs: Record<string, number>; weight: number; enabled: boolean };

export type PresenceBelief = {
  person: string;
  room: string;
  probs: Record<string, number>;
  headingTo?: { room: string; prob: number; etaS: number };
  perMethod: Partial<Record<SensingMethod, MethodPosterior>>;
  activity?: { label: string; confidence: number; via: SensingMethod };
  truthRoom?: string;
};

export type PatchMethodsRequest = { methods: Partial<Record<SensingMethod, boolean>> };
export type MethodsResponse = { methods: Record<SensingMethod, boolean> };
export type BeliefsResponse = { beliefs: PresenceBelief[] };

export type PresencePatchMethodsRequest = PatchMethodsRequest & { room?: string };
export type PatchMethodsResponse = { methods: Record<SensingMethod, boolean>; roomMethods: RoomMethods };
export type RoomMethods = Partial<Record<SensingMethod, Record<string, boolean>>>;

export type ThermalBlob = { x: number; y: number; area: number; peakC: number; count: number };
export type PresenceObservations = {
  thermal: Record<string, { count: number; blobs: ThermalBlob[] }>;
  motionSinceS: Record<string, number | null>;
  csi: Record<string, { presenceProb: number; activity?: string | null; synthetic: boolean }>;
  hintsAgeS: Partial<Record<"nilm" | "audio", Record<string, number>>>;
  bleRssi: Record<string, Record<string, number>>;
};

export type PresenceCalibrateRequest = { action: "start" | "stop" | "status"; room?: string };
export type PresenceCalibrationState = { active: boolean; room: string | null; samples: number; fitted: boolean; error?: string };

export type PresenceResponse = {
  beliefs: PresenceBelief[];
  methods: Record<SensingMethod, boolean>;
  roomMethods: RoomMethods;
  weights: Partial<Record<SensingMethod, number>>;
  observations: PresenceObservations;
  calibration: PresenceCalibrationState;
  mode: "twin" | "hardware";
  source: { kind: "dataset" | "synthetic" | "live-hardware" | "browser" | "api" | "cache"; name: string; note?: string };
};

export type PresenceCsiHint = { room: string; presenceProb: number; activity?: string; confidence: number };

export type PresenceEvalRow = {
  methods: string;
  size: number;
  accuracy: number;
  transitionAccuracy: number;
  logScore: number;
  latency: { medianS: number | null; p90S: number | null; missedPct: number; changes: number };
};
export type HeadingEval = {
  hybrid: number | null;
  motion_only: number | null;
  habit_only: number | null;
  chance: number | null;
  samples: number;
  etaMedianAbsErrS: number | null;
};
export type PresenceCard = {
  architecture: string;
  params: number;
  trainedOn: string;
  split: string;
  metrics: Record<string, number>;
  artifact: string;
  date: string;
  source: { kind: string; name: string; note?: string };
  table: PresenceEvalRow[];
  heading: Record<"10s" | "30s", HeadingEval>;
  weights: Partial<Record<SensingMethod, number>>;
  singleWeights: Partial<Record<SensingMethod, number>>;
};
