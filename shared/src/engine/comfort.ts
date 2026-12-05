import type { DataSource } from "./core";

export type Carried = "phone" | "watch" | "beacon";

export type Clothing = { label: string; clo: number };

export type ComfortDimension = "temperature" | "light" | "volume";

export type PreferenceSummary = { tempC: number; light: number; volume: number };

export type PrefUpdate = {
  t: string;
  room: string;
  dimension: ComfortDimension;
  direction: -1 | 1;
  magnitude: number;
  text?: string;
  before: number[];
  after: number[];
  summaryBefore: PreferenceSummary;
  summaryAfter: PreferenceSummary;
  traceId?: string;
};

export type PreferenceVector = {
  latent: number[];
  summary: PreferenceSummary;
  confidence: number;
  updates: PrefUpdate[];
};

export type Person = {
  id: string;
  name: string;
  color: string;
  carries: Carried[];
  clothing: Clothing;
  prefs: PreferenceVector;
  traits?: string[];
  bio?: string;
  sleepsIn?: string;
};

export type ComfortMethod = "empty" | "single" | "compromise";

export type PersonComfort = {
  person: string;
  ideal: number;
  tolerance: number;
  weight: number;
  dissatisfaction: number;
  contextShift?: { reason: string; delta: number };
};

export type ComfortDecision = {
  room: string;
  dimension: ComfortDimension;
  target: number;
  unit: string;
  method: ComfortMethod;
  perPerson: PersonComfort[];
  explanation: string;
  traceId: string;
  source?: DataSource;
};

export type ComfortCurves = {
  grid: number[];
  /** per person: weight * |x - ideal| / tolerance sampled on grid */
  curves: Record<string, number[]>;
};

export type FairnessEntry = { balance: number; weight: number };

/** GET /comfort and POST /feedback return this superset; the `comfort` WS message carries plain ComfortDecision. */
export type ComfortDecisionDetail = ComfortDecision & {
  measured?: number | null;
  curves?: ComfortCurves;
  ledger?: Record<string, FairnessEntry>;
};

export type ComfortResponse = { decisions: ComfortDecisionDetail[] };

export type FeedbackRequest = { person: string; text: string; room?: string };

export type FeedbackIntent = {
  person: string;
  dimension: ComfortDimension;
  direction: -1 | 1;
  magnitude: number;
  parser: "claude-cli" | "gemini" | "deterministic";
};

export type FeedbackResponse = {
  intent: FeedbackIntent;
  room: string;
  before: PreferenceVector;
  after: PreferenceVector;
  traceId: string;
  changed?: boolean;
  idealBefore?: number;
  idealAfter?: number;
  measured?: number;
  unit?: string;
  /** light/volume context bucket `roomKind|timeBucket|activityGroup` that was updated */
  bucket?: string;
  /** why the Worker parser was not used, if it was not */
  parserNote?: string;
  decisions?: ComfortDecisionDetail[];
};

export type LevelPreferenceDump = {
  dimension: ComfortDimension;
  unit: string;
  personBias: number;
  toleranceFrac: number;
  globalOffset: number;
  offsets: Record<string, number>;
  observations: number;
};

export type ComfortPreferencesResponse = {
  people: Record<
    string,
    {
      latent: number[];
      summary: PreferenceSummary;
      confidence: number;
      light: LevelPreferenceDump;
      volume: LevelPreferenceDump;
      updates: PrefUpdate[];
    }
  >;
  ledger: Record<string, Record<string, FairnessEntry>>;
  units: Record<string, string>;
};

export type CreatePersonRequest = {
  id?: string;
  name: string;
  color?: string;
  carries?: Carried[];
  clothing?: Clothing;
  traits?: string[];
};
export type UpdatePersonRequest = Partial<Omit<Person, "id" | "prefs">>;
export type PeopleResponse = { people: Person[] };
