import type { AudioEvent } from "./audio";
import type { ComfortDecision } from "./comfort";
import type { CsiWindow } from "./csi";
import type { DayPlan, FlowGraph } from "./energy";
import type { HardwareDevice } from "./hardware";
import type { HomeState, RoomDynamics, RoomInput, RoomIntelligence, RoomOutput } from "./home";
import type { PresenceBelief } from "./presence";
import type { PowerFrame } from "./power";
import type { TraceEvent } from "./trace";
import type { PersonTruth } from "./twin";

export type DataSourceKind = "dataset" | "synthetic" | "live-hardware" | "browser" | "api" | "cache";

export type DataSource = { kind: DataSourceKind; name: string; note?: string };

export type EngineMode = "twin" | "hardware";

export type ClockState = {
  t: string;
  speed: number;
  playing: boolean;
  mode: EngineMode;
  seed: number;
  day: string;
  scenario: string | null;
};

export type ModuleKind = "model" | "algorithm" | "simulator" | "io";
export type ModuleStatus = "ready" | "degraded" | "stub";

export type ModelCard = {
  architecture: string;
  params?: number;
  trainedOn: string;
  split: string;
  metrics: Record<string, number>;
  artifact?: string;
};

export type ModuleStats = { calls: number; avgLatencyMs: number; lastRunAt?: string };

export type ModuleInfo = {
  id: string;
  area: string;
  label: string;
  kind: ModuleKind;
  description: string;
  status: ModuleStatus;
  source: DataSource;
  card?: ModelCard;
  stats: ModuleStats;
};

export type PluginInfo = { area: string; kind: "real" | "stub"; module: string; error?: string };

export type EngineHealthResponse = {
  ok: true;
  version: string;
  mode: EngineMode;
  uptimeS: number;
  clients: number;
  plugins: PluginInfo[];
};

export type ModulesResponse = { modules: ModuleInfo[] };
export type TraceResponse = { events: TraceEvent[] };
export type EngineErrorResponse = { detail: string };

export type Tick = {
  t: string;
  speed: number;
  playing: boolean;
  rooms: RoomDynamics[];
  outputs: RoomOutput[];
  inputs: RoomInput[];
  beliefs: PresenceBelief[];
  truth: PersonTruth[];
};

export type SnapshotMessage = { type: "snapshot"; state: HomeState };
export type TickMessage = { type: "tick"; tick: Tick };
export type TraceMessage = { type: "trace"; event: TraceEvent };
export type CsiWindowMessage = { type: "csi.window"; window: CsiWindow };
export type PowerFrameMessage = { type: "power.frame"; frame: PowerFrame };
export type FlowsMessage = { type: "flows"; graph: FlowGraph };
export type AudioEventMessage = { type: "audio.event"; event: AudioEvent };
export type ComfortMessage = { type: "comfort"; decisions: ComfortDecision[] };
export type PlanMessage = { type: "plan"; plan: DayPlan };
export type HardwareMessage = { type: "hardware"; devices: HardwareDevice[] };
export type ModulesMessage = { type: "modules"; modules: ModuleInfo[] };
export type IntelligenceMessage = { type: "intelligence"; rooms: RoomIntelligence[] };

export type EngineMessage =
  | SnapshotMessage
  | TickMessage
  | TraceMessage
  | CsiWindowMessage
  | PowerFrameMessage
  | FlowsMessage
  | AudioEventMessage
  | ComfortMessage
  | PlanMessage
  | HardwareMessage
  | ModulesMessage
  | IntelligenceMessage;

export type EngineMessageType = EngineMessage["type"];

export type EngineMessageOf<T extends EngineMessageType> = Extract<EngineMessage, { type: T }>;

export type ClientMessage = { type: "focus"; room: string | null } | { type: "ping"; t?: number };

export type ModeRequest = { mode: EngineMode };
