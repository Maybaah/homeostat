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
