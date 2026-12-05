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

export type ComfortResponse = { decisions: ComfortDecision[] };

export type FeedbackRequest = { person: string; text: string; room?: string };

export type FeedbackIntent = {
  person: string;
  dimension: ComfortDimension;
  direction: -1 | 1;
  magnitude: number;
  parser: "gemini" | "deterministic";
};

export type FeedbackResponse = {
  intent: FeedbackIntent;
  room: string;
  before: PreferenceVector;
  after: PreferenceVector;
  traceId: string;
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
