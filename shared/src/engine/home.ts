import type { ClockState, DataSource, ModuleInfo } from "./core";
import type { ComfortDecision, Person } from "./comfort";
import type { PresenceBelief, SensingMethod } from "./presence";
import type { PersonTruth } from "./twin";

export type RoomKind = "hall" | "living" | "kitchen" | "landing" | "bedroom" | "study" | "bathroom" | "other";

export type RoomPlan = { x: number; y: number; w: number; h: number };

export type Room = { id: string; name: string; kind: RoomKind; floor: number; plan: RoomPlan };

export type EdgeVia = "door" | "open" | "stairs";

export type Edge = { id: string; a: string; b: string; via: EdgeVia };

export type InputKind =
  | "ble"
  | "thermal"
  | "motion"
  | "csi"
  | "power"
  | "microphone"
  | "temperature"
  | "humidity"
  | "illuminance"
  | "door"
  | "water"
  | "camera";

export type OutputKind = "light" | "heating" | "speaker" | "tv" | "blind" | "alert" | "plug" | "fan";

export type InputValue = number | string | boolean | null;

export type RoomInput = {
  id: string;
  room: string;
  kind: InputKind;
  method?: SensingMethod;
  label: string;
  value: InputValue;
  unit?: string;
  confidence?: number;
  source: DataSource;
  device?: string;
};

export type OutputMode = "auto" | "manual";

export type RoomOutput = {
  id: string;
  room: string;
  kind: OutputKind;
  label: string;
  on: boolean;
  level?: number;
  target?: number;
  unit?: string;
  reasonTraceId?: string;
  mode?: OutputMode;
};

export type Skill = {
  id: string;
  label: string;
  description: string;
  requires: string[];
  missing: string[];
  unlocked: boolean;
  active: boolean;
  weight?: number;
};

export type RoomIntelligence = {
  room: string;
  iq: number;
  skills: Skill[];
  observations: number;
  calibration: number;
};

export type RoomDynamics = {
  room: string;
  tempC: number;
  humidity: number;
  lux: number;
  noiseDb: number;
  powerW: number;
  occupancy: number;
};

export type HomePreset = "bare" | "uk-terrace";

export type HomeState = {
  version: number;
  preset: HomePreset | "custom";
  clock: ClockState;
  rooms: Room[];
  edges: Edge[];
  people: Person[];
  inputs: RoomInput[];
  outputs: RoomOutput[];
  methods: Record<SensingMethod, boolean>;
  beliefs: PresenceBelief[];
  truth: PersonTruth[];
  dynamics: RoomDynamics[];
  intelligence: RoomIntelligence[];
  comfort: ComfortDecision[];
  modules: ModuleInfo[];
};

export type HomeResetRequest = { preset: HomePreset };

export type CreateRoomRequest = {
  id?: string;
  name: string;
  kind?: RoomKind;
  floor?: number;
  plan?: RoomPlan;
  connectTo?: string[];
};
export type UpdateRoomRequest = Partial<Omit<Room, "id">>;

export type CreateEdgeRequest = { a: string; b: string; via?: EdgeVia };

export type CreateInputRequest = {
  room: string;
  kind: InputKind;
  method?: SensingMethod;
  label?: string;
  device?: string;
};
export type UpdateInputRequest = Partial<Pick<RoomInput, "label" | "value" | "confidence" | "method">>;

export type CreateOutputRequest = { room: string; kind: OutputKind; label?: string };
export type UpdateOutputRequest = {
  label?: string;
  on?: boolean;
  level?: number;
  target?: number;
  mode?: OutputMode;
};

export type RoomsResponse = { rooms: Room[] };
export type EdgesResponse = { edges: Edge[] };
export type InputsResponse = { inputs: RoomInput[] };
export type OutputsResponse = { outputs: RoomOutput[] };
export type SkillsResponse = { rooms: RoomIntelligence[] };

export type SkillDefinition = {
  id: string;
  label: string;
  description: string;
  weight: number;
  requires: { label: string; anyOf: string[] }[];
};
export type SkillCatalogResponse = { skills: SkillDefinition[] };
