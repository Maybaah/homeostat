import type {
  AudioEvent,
  ClockState,
  ComfortDecision,
  ComfortDimension,
  CsiWindow,
  DayPlan,
  Edge,
  FlowGraph,
  HardwareDevice,
  ModuleInfo,
  Person,
  PersonTruth,
  PowerFrame,
  PresenceBelief,
  Room,
  RoomDynamics,
  RoomInput,
  RoomIntelligence,
  RoomOutput,
  SensingMethod,
  Tick,
  TraceEvent,
} from "@hackathon418/shared";
import { useMemo } from "react";
import { comfortKey, useEngine, type Connection } from "./store";
import { parseTime } from "@/lib/format";

export type DisplayMode = "twin" | "hardware" | "replay";

export const useConnection = (): Connection => useEngine((s) => s.connection);
export const useClock = (): ClockState | null => useEngine((s) => s.clock);

export function useMode(): DisplayMode | null {
  return useEngine((s) => {
    if (s.connection.kind === "replay") return "replay";
    return s.clock?.mode ?? null;
  });
}

export const useRooms = (): Room[] => useEngine((s) => s.rooms);
export const useEdges = (): Edge[] => useEngine((s) => s.edges);
export const usePeople = (): Person[] => useEngine((s) => s.people);
export const useMethods = (): Record<SensingMethod, boolean> | null => useEngine((s) => s.methods);
export const useModules = (): ModuleInfo[] => useEngine((s) => s.modules);
export const useHardware = (): HardwareDevice[] => useEngine((s) => s.hardware);
export const usePlan = (): DayPlan | null => useEngine((s) => s.plan);
export const useFlows = (): FlowGraph | null => useEngine((s) => s.flows);
export const useFlowHistory = (): FlowGraph[] => useEngine((s) => s.flowHistory);
export const usePowerFrames = (): PowerFrame[] => useEngine((s) => s.power);
export const useAudioEvents = (): AudioEvent[] => useEngine((s) => s.audio);
export const useTrace = (): TraceEvent[] => useEngine((s) => s.trace);
export const useTicks = (): Tick[] => useEngine((s) => s.ticks);
export const useBeliefs = (): Record<string, PresenceBelief> => useEngine((s) => s.beliefs);
export const useTruth = (): Record<string, PersonTruth> => useEngine((s) => s.truth);
export const useAllDynamics = (): Record<string, RoomDynamics> => useEngine((s) => s.dynamics);
export const useAllIntelligence = (): Record<string, RoomIntelligence> => useEngine((s) => s.intelligence);
export const useAllComfort = (): Record<string, ComfortDecision> => useEngine((s) => s.comfort);

export const useRoom = (id: string | null | undefined): Room | undefined =>
  useEngine((s) => (id ? s.rooms.find((room) => room.id === id) : undefined));

export const usePerson = (id: string | null | undefined): Person | undefined =>
  useEngine((s) => (id ? s.people.find((person) => person.id === id) : undefined));

export const useBelief = (person: string): PresenceBelief | undefined => useEngine((s) => s.beliefs[person]);
export const usePersonTruth = (person: string): PersonTruth | undefined => useEngine((s) => s.truth[person]);
export const useRoomDynamics = (room: string): RoomDynamics | undefined => useEngine((s) => s.dynamics[room]);
export const useRoomIntelligence = (room: string): RoomIntelligence | undefined =>
  useEngine((s) => s.intelligence[room]);

export const useComfort = (room: string, dimension: ComfortDimension): ComfortDecision | undefined =>
  useEngine((s) => s.comfort[comfortKey(room, dimension)]);

export function useRoomInputs(room: string): RoomInput[] {
  const inputs = useEngine((s) => s.inputs);
  return useMemo(() => inputs.filter((input) => input.room === room), [inputs, room]);
}

export function useRoomOutputs(room: string): RoomOutput[] {
  const outputs = useEngine((s) => s.outputs);
  return useMemo(() => outputs.filter((output) => output.room === room), [outputs, room]);
}

export const useInputs = (): RoomInput[] => useEngine((s) => s.inputs);
export const useOutputs = (): RoomOutput[] => useEngine((s) => s.outputs);

export function usePeopleInRoom(room: string): { believed: string[]; actual: string[] } {
  const beliefs = useBeliefs();
  const truth = useTruth();
  return useMemo(
    () => ({
      believed: Object.values(beliefs)
        .filter((belief) => belief.room === room)
        .map((belief) => belief.person),
      actual: Object.values(truth)
        .filter((t) => t.room === room)
        .map((t) => t.person),
    }),
    [beliefs, truth, room],
  );
}

export const useLatestCsi = (): CsiWindow | null => useEngine((s) => s.csiLatest);

export function useCsiWindows(room: string | null | undefined): CsiWindow[] {
  const csi = useEngine((s) => s.csi);
  return useMemo(() => (room ? (csi[room] ?? []) : []), [csi, room]);
}

export function useCsiWindow(room: string | null | undefined): CsiWindow | undefined {
  const windows = useCsiWindows(room);
  return windows[windows.length - 1];
}

export function useLatestPowerFrame(): PowerFrame | undefined {
  return useEngine((s) => s.power[s.power.length - 1]);
}

export function useLatestTrace(limit: number): TraceEvent[] {
  const trace = useTrace();
  return useMemo(() => trace.slice(-limit).reverse(), [trace, limit]);
}

export function useTraceIndex(): Map<string, TraceEvent> {
  const trace = useTrace();
  return useMemo(() => new Map(trace.map((event) => [event.id, event])), [trace]);
}

export function traceChain(index: Map<string, TraceEvent>, rootId: string, maxDepth = 12): TraceEvent[] {
  const chain: TraceEvent[] = [];
  const seen = new Set<string>();
  let frontier = [rootId];
  for (let depth = 0; depth < maxDepth && frontier.length > 0; depth += 1) {
    const next: string[] = [];
    for (const id of frontier) {
      if (seen.has(id)) continue;
      seen.add(id);
      const event = index.get(id);
      if (!event) continue;
      chain.push(event);
      if (event.causes) next.push(...event.causes);
    }
    frontier = next;
  }
  return chain;
}

export function useTraceChain(rootId: string | null | undefined): TraceEvent[] {
  const index = useTraceIndex();
  return useMemo(() => (rootId ? traceChain(index, rootId) : []), [index, rootId]);
}

export type SeriesPoint = { t: number; v: number };

export function useRoomSeries(room: string, key: Exclude<keyof RoomDynamics, "room">): SeriesPoint[] {
  const ticks = useTicks();
  return useMemo(() => {
    const points: SeriesPoint[] = [];
    for (const tick of ticks) {
      const dynamics = tick.rooms.find((d) => d.room === room);
      if (dynamics) points.push({ t: parseTime(tick.t), v: dynamics[key] });
    }
    return points;
  }, [ticks, room, key]);
}

export function usePowerSeries(): SeriesPoint[] {
  const frames = usePowerFrames();
  return useMemo(() => frames.map((frame) => ({ t: parseTime(frame.t), v: frame.aggregateW })), [frames]);
}

export function useApplianceSeries(appliance: string, which: "estimate" | "truth" = "estimate"): SeriesPoint[] {
  const frames = usePowerFrames();
  return useMemo(() => {
    const points: SeriesPoint[] = [];
    for (const frame of frames) {
      const item = frame.appliances.find((a) => a.id === appliance);
      const v = which === "estimate" ? item?.estimateW : (item?.truthW ?? frame.truth?.perAppliance[appliance]);
      if (v !== undefined) points.push({ t: parseTime(frame.t), v });
    }
    return points;
  }, [frames, appliance, which]);
}
