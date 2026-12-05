import type { ClockState, DataSource } from "./core";
import type { Clothing } from "./comfort";

export type Posture = "standing" | "sitting" | "lying" | "fallen";

export type PersonTruth = {
  person: string;
  room: string;
  activity: string;
  posture: Posture;
  clothing: Clothing;
  since: string;
};

export type ScenarioId =
  | "demo-day"
  | "morning-rush"
  | "hoodie-day"
  | "light-conflict"
  | "kettle"
  | "leak"
  | "fall"
  | "empty-house";

export type ScenarioInfo = { id: ScenarioId; label: string; description: string; startsAt: string; beats: string[] };

export type TwinControlRequest =
  | { action: "play" }
  | { action: "pause" }
  | { action: "speed"; speed: number }
  | { action: "seek"; t: string }
  | { action: "scenario"; scenario: ScenarioId }
  | { action: "reset"; seed?: number };

export type TwinControlResponse = { clock: ClockState; scenario?: ScenarioInfo };

export type TwinMoveRequest = { person: string; room: string };
export type TwinMoveResponse = { truth: PersonTruth };

export type TwinTriggerKind = "appliance" | "sound" | "water" | "fall";

export type TwinTriggerRequest = {
  kind: TwinTriggerKind;
  room?: string;
  person?: string;
  appliance?: string;
  sound?: string;
  on?: boolean;
  durationS?: number;
};
export type TwinTriggerResponse = { ok: true; traceId: string };

export type TwinAppliance = { id: string; label: string; room: string; nominalW: number; on: boolean };

export type TwinStateResponse = {
  clock: ClockState;
  truth: PersonTruth[];
  appliances: TwinAppliance[];
  scenarios: ScenarioInfo[];
  source: DataSource;
};

export type ScheduleSegment = { start: string; end: string; room: string; activity: string; posture: Posture };
export type PersonSchedule = { person: string; segments: ScheduleSegment[] };
export type TwinScheduleResponse = { day: string; seed: number; people: PersonSchedule[] };
export type ScenariosResponse = { scenarios: ScenarioInfo[] };
