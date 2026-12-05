import type {
  AudioEvent,
  ClockState,
  ComfortDecision,
  CsiWindow,
  DayPlan,
  Edge,
  EngineMessage,
  FlowGraph,
  HardwareDevice,
  HomeState,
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
import { create } from "zustand";
import type { ClientKind, ConnectionStatus, TimeRange } from "./client";
import { parseTime } from "@/lib/format";

export const LIMITS = {
  trace: 400,
  ticks: 360,
  power: 900,
  audio: 120,
  csiPerRoom: 24,
  flows: 120,
} as const;

export type Connection = {
  kind: ClientKind | null;
  status: ConnectionStatus;
  label: string;
  range: TimeRange | null;
  lastMessageAt: number | null;
  messages: number;
};

export type HomeMeta = Pick<HomeState, "version" | "preset">;

export type EngineState = {
  connection: Connection;
  clock: ClockState | null;
  home: HomeMeta | null;
  rooms: Room[];
  edges: Edge[];
  people: Person[];
  inputs: RoomInput[];
  outputs: RoomOutput[];
  methods: Record<SensingMethod, boolean> | null;
  dynamics: Record<string, RoomDynamics>;
  beliefs: Record<string, PresenceBelief>;
  truth: Record<string, PersonTruth>;
  intelligence: Record<string, RoomIntelligence>;
  comfort: Record<string, ComfortDecision>;
  modules: ModuleInfo[];
  hardware: HardwareDevice[];
  plan: DayPlan | null;
  flows: FlowGraph | null;
  flowHistory: FlowGraph[];
  trace: TraceEvent[];
  ticks: Tick[];
  power: PowerFrame[];
  audio: AudioEvent[];
  csi: Record<string, CsiWindow[]>;
  csiLatest: CsiWindow | null;
};

export type EngineActions = {
  reduce: (message: EngineMessage) => void;
  setConnection: (patch: Partial<Connection>) => void;
  resetStreams: () => void;
  resetAll: () => void;
};

const emptyStreams = {
  flowHistory: [] as FlowGraph[],
  trace: [] as TraceEvent[],
  ticks: [] as Tick[],
  power: [] as PowerFrame[],
  audio: [] as AudioEvent[],
  csi: {} as Record<string, CsiWindow[]>,
  csiLatest: null as CsiWindow | null,
};

const initialState: EngineState = {
  connection: { kind: null, status: "connecting", label: "", range: null, lastMessageAt: null, messages: 0 },
  clock: null,
  home: null,
  rooms: [],
  edges: [],
  people: [],
  inputs: [],
  outputs: [],
  methods: null,
  dynamics: {},
  beliefs: {},
  truth: {},
  intelligence: {},
  comfort: {},
  modules: [],
  hardware: [],
  plan: null,
  flows: null,
  ...emptyStreams,
};

function pushBounded<T>(list: T[], item: T, limit: number): T[] {
  const next = list.length >= limit ? list.slice(list.length - limit + 1) : list.slice();
  next.push(item);
  return next;
}

function indexBy<T>(items: T[], key: (item: T) => string): Record<string, T> {
  const out: Record<string, T> = {};
  for (const item of items) out[key(item)] = item;
  return out;
}

export function comfortKey(room: string, dimension: string): string {
  return `${room}:${dimension}`;
}

export function reduceMessage(state: EngineState, message: EngineMessage): Partial<EngineState> {
  switch (message.type) {
    case "snapshot": {
      const s = message.state;
      return {
        clock: s.clock,
        home: { version: s.version, preset: s.preset },
        rooms: s.rooms,
        edges: s.edges,
        people: s.people,
        inputs: s.inputs,
        outputs: s.outputs,
        methods: s.methods,
        dynamics: indexBy(s.dynamics, (d) => d.room),
        beliefs: indexBy(s.beliefs, (b) => b.person),
        truth: indexBy(s.truth, (t) => t.person),
        intelligence: indexBy(s.intelligence, (i) => i.room),
        comfort: indexBy(s.comfort, (c) => comfortKey(c.room, c.dimension)),
        modules: s.modules,
      };
    }
    case "tick": {
      const tick = message.tick;
      const clock = state.clock
        ? { ...state.clock, t: tick.t, speed: tick.speed, playing: tick.playing }
        : null;
      const last = state.ticks[state.ticks.length - 1];
      const rewound = last !== undefined && parseTime(tick.t) < parseTime(last.t) - 1000;
      return {
        ...(rewound ? { ...emptyStreams, flows: null } : {}),
        clock,
        dynamics: indexBy(tick.rooms, (d) => d.room),
        outputs: tick.outputs,
        inputs: tick.inputs ?? state.inputs,
        beliefs: indexBy(tick.beliefs, (b) => b.person),
        truth: indexBy(tick.truth, (t) => t.person),
        ticks: pushBounded(rewound ? [] : state.ticks, tick, LIMITS.ticks),
      };
    }
    case "trace": {
      if (state.trace.some((event) => event.id === message.event.id)) return {};
      const last = state.trace[state.trace.length - 1];
      if (!last || last.t <= message.event.t) return { trace: pushBounded(state.trace, message.event, LIMITS.trace) };
      const at = state.trace.findIndex((event) => event.t > message.event.t);
      const merged = [...state.trace.slice(0, at), message.event, ...state.trace.slice(at)];
      return { trace: merged.slice(-LIMITS.trace) };
    }
    case "csi.window": {
      const room = message.window.room;
      return {
        csiLatest: message.window,
        csi: { ...state.csi, [room]: pushBounded(state.csi[room] ?? [], message.window, LIMITS.csiPerRoom) },
      };
    }
    case "power.frame":
      return { power: pushBounded(state.power, message.frame, LIMITS.power) };
    case "flows":
      return { flows: message.graph, flowHistory: pushBounded(state.flowHistory, message.graph, LIMITS.flows) };
    case "audio.event":
      return { audio: pushBounded(state.audio, message.event, LIMITS.audio) };
    case "comfort": {
      const comfort = { ...state.comfort };
      for (const decision of message.decisions) comfort[comfortKey(decision.room, decision.dimension)] = decision;
      return { comfort };
    }
    case "plan":
      return { plan: message.plan };
    case "hardware":
      return { hardware: message.devices };
    case "modules":
      return { modules: message.modules };
    case "intelligence": {
      const intelligence = { ...state.intelligence };
      for (const room of message.rooms) intelligence[room.room] = room;
      return { intelligence };
    }
    default:
      return {};
  }
}

export const useEngine = create<EngineState & EngineActions>((set) => ({
  ...initialState,
  reduce: (message) =>
    set((state) => ({
      ...reduceMessage(state, message),
      connection: { ...state.connection, lastMessageAt: Date.now(), messages: state.connection.messages + 1 },
    })),
  setConnection: (patch) => set((state) => ({ connection: { ...state.connection, ...patch } })),
  resetStreams: () => set({ ...emptyStreams, flows: null }),
  resetAll: () => set((state) => ({ ...initialState, connection: state.connection })),
}));
