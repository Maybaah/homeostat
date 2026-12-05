import type { AudioEventResponse, AudioNodesResponse, Room } from "@hackathon418/shared";
import { create } from "zustand";
import { engine } from "@/data";
import { createAudioEngine, type AudioDetection, type AudioEngine } from "@/lib/audio";
import { melBus } from "../hears/audioSession";

const MODEL_BASE = "/models/audio/";
const ID_KEY = "homeostat.node.id";
const NAME_KEY = "homeostat.node.name";
const ROOM_KEY = "homeostat.node.room";
const HEARTBEAT_MS = 3000;
const RETRY_MS = [1000, 2000, 4000, 8000];
const RESEND_WITHIN_MS = 10000;
const LEVEL_WINDOW = 3;

export type Link = "idle" | "connecting" | "online" | "reconnecting";
export type NodeHeard = {
  id: string;
  label: string;
  classId: string;
  confidence: number;
  levelDb: number | null;
  at: number;
  delivery: "sending" | "sent" | "queued";
  message?: string;
  room?: string;
  fusedWith?: string[];
};

type NodeState = {
  nodeId: string;
  name: string;
  room: string | null;
  status: "idle" | "loading" | "listening" | "error";
  error: string | null;
  link: Link;
  levelDb: number | null;
  heard: NodeHeard[];
  wakeLock: "held" | "unsupported" | "released" | null;
  peers: number;
};

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

function initialId(): string {
  const query = new URLSearchParams(location.search).get("id");
  const id = query || stored(ID_KEY) || `node-${Math.random().toString(36).slice(2, 8)}`;
  store(ID_KEY, id);
  return id;
}

const params = new URLSearchParams(location.search);

export const useNode = create<NodeState>(() => ({
  nodeId: initialId(),
  name: params.get("name") || stored(NAME_KEY) || "Phone",
  room: params.get("room") || stored(ROOM_KEY),
  status: "idle",
  error: null,
  link: "idle",
  levelDb: null,
  heard: [],
  wakeLock: null,
  peers: 0,
}));

const set = useNode.setState;
const get = useNode.getState;

let audio: AudioEngine | null = null;
let beat: ReturnType<typeof setTimeout> | undefined;
let failures = 0;
let registered = false;
let lock: { release(): Promise<void>; addEventListener(type: "release", cb: () => void): void } | null = null;
const recentLevels: number[] = [];

function validRoom(rooms: Room[]): string | undefined {
  const room = get().room;
  return room && rooms.some((r) => r.id === room) ? room : undefined;
}

async function register(rooms: Room[]): Promise<void> {
  const { nodeId, name } = get();
  await engine.post("/hardware/register", {
    id: nodeId,
    kind: "microphone",
    label: name,
    room: validRoom(rooms),
    firmware: "browser node",
    capabilities: ["audio-level", "sound-events"],
  });
  registered = true;
}

async function wake(): Promise<void> {
  const nav = navigator as Navigator & { wakeLock?: { request(type: "screen"): Promise<NonNullable<typeof lock>> } };
  if (!nav.wakeLock) {
    set({ wakeLock: "unsupported" });
    return;
  }
  try {
    lock = await nav.wakeLock.request("screen");
    set({ wakeLock: "held" });
    lock.addEventListener("release", () => set({ wakeLock: "released" }));
  } catch {
    set({ wakeLock: "released" });
  }
}

function onVisible(): void {
  if (document.visibilityState === "visible" && get().status === "listening") void wake();
}

async function pulse(rooms: () => Room[]): Promise<void> {
  const { nodeId, name, room, levelDb, status } = get();
  if (status !== "listening") return;
  try {
    if (!registered) await register(rooms());
    const res = await engine.post<AudioNodesResponse>("/audio/nodes/heartbeat", { nodeId, nodeName: name, room: room ?? undefined, levelDb: levelDb ?? undefined });
    const me = res.nodes.find((n) => n.nodeId === nodeId);
    if (me && me.room !== room && rooms().some((r) => r.id === me.room)) {
      set({ room: me.room });
      store(ROOM_KEY, me.room);
    }
    failures = 0;
    set({ link: "online", peers: res.nodes.length - 1 });
    void resendQueued();
  } catch {
    failures += 1;
    registered = false;
    set({ link: "reconnecting" });
  }
  const delay = failures === 0 ? HEARTBEAT_MS : RETRY_MS[Math.min(failures - 1, RETRY_MS.length - 1)];
  beat = setTimeout(() => void pulse(rooms), delay);
}

function patchHeard(id: string, update: Partial<NodeHeard>): void {
  set((s) => ({ heard: s.heard.map((h) => (h.id === id ? { ...h, ...update } : h)) }));
}

async function send(h: NodeHeard): Promise<void> {
  const { nodeId, name, room } = get();
  patchHeard(h.id, { delivery: "sending" });
  try {
    const { event } = await engine.post<AudioEventResponse>("/audio/event", {
      label: h.classId || h.label,
      classId: h.classId || undefined,
      confidence: h.confidence,
      room: room ?? undefined,
      nodeId,
      nodeName: name,
      levelDb: h.levelDb ?? undefined,
      t: h.at,
    });
    patchHeard(h.id, {
      delivery: "sent",
      message: event.homeEvent?.message,
      room: event.room,
      fusedWith: (event.sources ?? []).filter((s) => s.nodeId !== nodeId).map((s) => s.nodeName),
    });
  } catch {
    patchHeard(h.id, { delivery: "queued" });
    set({ link: "reconnecting" });
  }
}

async function resendQueued(): Promise<void> {
  const now = Date.now();
  for (const h of get().heard) if (h.delivery === "queued" && now - h.at < RESEND_WITHIN_MS) await send(h);
}

function onDetection(d: AudioDetection): void {
  if (d.fewShot || d.experimental) return;
  const levelDb = recentLevels.length ? Math.max(...recentLevels) : null;
  const h: NodeHeard = { id: d.id, label: d.label, classId: d.classId, confidence: d.confidence, levelDb, at: Date.now(), delivery: "sending" };
  set((s) => ({ heard: [h, ...s.heard].slice(0, 12) }));
  void send(h);
}

function getAudio(): AudioEngine {
  if (audio) return audio;
  audio = createAudioEngine({ modelBaseUrl: MODEL_BASE, wasmPaths: new URL(`${MODEL_BASE}ort/`, window.location.origin).href });
  audio.on("logmel", ({ frame }) => melBus.emit(frame));
  audio.on("frame", (frame) => {
    recentLevels.push(frame.rmsDb);
    if (recentLevels.length > LEVEL_WINDOW) recentLevels.shift();
    set({ levelDb: frame.rmsDb });
  });
  audio.on("detection", onDetection);
  return audio;
}

export const nodeSession = {
  setName(name: string): void {
    set({ name });
    store(NAME_KEY, name);
    registered = false;
  },

  async setRoom(room: string): Promise<void> {
    set({ room });
    store(ROOM_KEY, room);
    if (registered) await engine.patch(`/hardware/devices/${encodeURIComponent(get().nodeId)}`, { room }).catch(() => {});
  },

  async start(rooms: () => Room[]): Promise<void> {
    if (get().status === "loading" || get().status === "listening") return;
    if (!navigator.mediaDevices?.getUserMedia) {
      set({ status: "error", error: "This page needs https or localhost to open the microphone. Use the address printed by npm run dev:lan." });
      return;
    }
    set({ status: "loading", error: null, link: "connecting" });
    void wake();
    try {
      const a = getAudio();
      await a.load();
      await a.startMicrophone();
    } catch (cause) {
      const name = (cause as { name?: string } | null)?.name ?? "";
      const error =
        name === "NotAllowedError" || name === "SecurityError"
          ? "The browser blocked the microphone. Allow it for this page in the address bar, then try again."
          : cause instanceof Error
            ? cause.message
            : "The microphone did not start.";
      set({ status: "error", error, link: "idle" });
      return;
    }
    set({ status: "listening" });
    document.addEventListener("visibilitychange", onVisible);
    failures = 0;
    clearTimeout(beat);
    void pulse(rooms);
  },

  stop(): void {
    audio?.stop();
    clearTimeout(beat);
    document.removeEventListener("visibilitychange", onVisible);
    void lock?.release().catch(() => {});
    lock = null;
    const { nodeId, status } = get();
    if (status === "listening") void engine.post("/audio/nodes/heartbeat", { nodeId, listening: false }).catch(() => {});
    set({ status: "idle", link: "idle", levelDb: null, wakeLock: null });
  },
};
