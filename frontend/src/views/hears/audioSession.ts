import type { AudioEventResponse } from "@hackathon418/shared";
import { create } from "zustand";
import { engine as home } from "@/data";
import { createAudioEngine, logMel, padWaveform, wavTo16k, type AudioDetection, type AudioEngine, type AudioFrame, type FewShotPrototype } from "@/lib/audio";

const MODEL_BASE = "/models/audio/";
const SAMPLE_BASE = "/audio-samples/";
const ROOM_KEY = "homeostat.hears.room";
const HEARD_LIMIT = 40;

export type SampleClip = { file: string; classId: string; title?: string; uploader?: string; license?: string; url?: string; dataset?: string };
export type MelSource = { kind: "microphone" } | { kind: "sample" | "example"; file: string };
export type MicProblem = "denied" | "no-device" | "unsupported" | "failed";
export type Heard = AudioDetection & {
  room: string | null;
  via: "microphone" | "sample";
  delivery: "sending" | "sent" | "local" | "failed";
  message?: string;
  severity?: "info" | "warning" | "alert";
  traceId?: string;
};

type MelListener = (frame: Float32Array) => void;
const melListeners = new Set<MelListener>();
export const melBus = {
  on(listener: MelListener): () => void {
    melListeners.add(listener);
    return () => melListeners.delete(listener);
  },
  emit(frame: Float32Array): void {
    for (const listener of melListeners) listener(frame);
  },
};

export type SessionState = {
  status: "idle" | "loading" | "ready" | "error";
  loadedBytes: number;
  totalBytes: number;
  error: string | null;
  listening: boolean;
  starting: boolean;
  micProblem: MicProblem | null;
  playing: string | null;
  mel: MelSource | null;
  melLast: MelSource | null;
  frame: Omit<AudioFrame, "embedding"> | null;
  speechAt: number | null;
  heard: Heard[];
  prototypes: FewShotPrototype[];
  room: string | null;
  samples: SampleClip[] | "missing" | null;
};

function storedRoom(): string | null {
  try {
    return localStorage.getItem(ROOM_KEY);
  } catch {
    return null;
  }
}

export const useAudioSession = create<SessionState>(() => ({
  status: "idle",
  loadedBytes: 0,
  totalBytes: 0,
  error: null,
  listening: false,
  starting: false,
  micProblem: null,
  playing: null,
  mel: null,
  melLast: null,
  frame: null,
  speechAt: null,
  heard: [],
  prototypes: [],
  room: storedRoom(),
  samples: null,
}));

const set = useAudioSession.setState;
const get = useAudioSession.getState;

const progress = new Map<string, { loaded: number; total: number }>();

function publishProgress() {
  let loaded = 0;
  let total = 0;
  for (const p of progress.values()) {
    loaded += p.loaded;
    total += p.total;
  }
  set({ loadedBytes: loaded, totalBytes: total });
}

async function fetchBytes(url: string): Promise<ArrayBuffer> {
  const name = url.split("/").pop() ?? url;
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${name} could not be loaded (HTTP ${response.status}).`);
  if ((response.headers.get("content-type") ?? "").includes("text/html")) throw new Error(`${name} is not on this server yet.`);
  const total = Number(response.headers.get("content-length")) || 0;
  if (!response.body || !total || !url.includes(MODEL_BASE)) return response.arrayBuffer();
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let loaded = 0;
  progress.set(url, { loaded, total });
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    loaded += value.length;
    progress.set(url, { loaded: Math.min(loaded, total), total });
    publishProgress();
  }
  progress.set(url, { loaded: total, total });
  publishProgress();
  const out = new Uint8Array(loaded);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.length;
  }
  return out.buffer;
}

let audio: AudioEngine | null = null;
let exampleTimer: ReturnType<typeof setInterval> | undefined;

function stopExample() {
  clearInterval(exampleTimer);
  exampleTimer = undefined;
}

async function report(detection: AudioDetection, via: Heard["via"]) {
  const room = get().room;
  const canSend = home.supports("POST", "/audio/event");
  const entry: Heard = { ...detection, room, via, delivery: canSend ? "sending" : "local" };
  set((s) => ({ heard: [entry, ...s.heard].slice(0, HEARD_LIMIT) }));
  if (!canSend) return;
  const patch = (update: Partial<Heard>) => set((s) => ({ heard: s.heard.map((h) => (h.id === detection.id ? { ...h, ...update } : h)) }));
  try {
    const { event, traceId } = await home.post<AudioEventResponse>("/audio/event", {
      label: detection.fewShot ? detection.label : detection.classId,
      classId: detection.fewShot ? undefined : detection.classId,
      confidence: detection.confidence,
      room: room ?? undefined,
      fewShot: detection.fewShot,
    });
    patch({ delivery: "sent", room: event.room, message: event.homeEvent?.message, severity: event.homeEvent?.severity, traceId });
  } catch {
    patch({ delivery: "failed" });
  }
}

function getAudio(): AudioEngine {
  if (audio) return audio;
  // An absolute URL: Vite's dev server rewrites root-relative dynamic imports to "?import" and answers 500 for files in public/.
  const created = createAudioEngine({ modelBaseUrl: MODEL_BASE, wasmPaths: new URL(`${MODEL_BASE}ort/`, window.location.origin).href, fetchBytes });
  created.on("logmel", ({ frame }) => {
    if (get().mel?.kind !== "example") melBus.emit(frame);
  });
  created.on("frame", (frame) => {
    const { embedding: _embedding, ...rest } = frame;
    set({ frame: rest });
  });
  created.on("speech", () => set({ speechAt: Date.now() }));
  created.on("detection", (detection) => void report(detection, get().playing ? "sample" : "microphone"));
  created.on("status", (status) => {
    if (status === "loading") set({ status: "loading", error: null });
    else if (status === "ready" || status === "listening") set({ status: "ready", prototypes: created.prototypes() });
  });
  created.on("error", (error) => {
    if (get().status === "loading") set({ status: "error", error: error.message });
  });
  audio = created;
  return created;
}

async function ensureLoaded(): Promise<boolean> {
  try {
    await getAudio().load();
    return true;
  } catch (cause) {
    set({ status: "error", error: cause instanceof Error ? cause.message : String(cause) });
    return false;
  }
}

function micProblemOf(cause: unknown): MicProblem {
  const name = (cause as { name?: string } | null)?.name ?? "";
  if (name === "NotAllowedError" || name === "SecurityError") return "denied";
  if (name === "NotFoundError" || name === "OverconstrainedError" || name === "DevicesNotFoundError") return "no-device";
  return "failed";
}

export const audioSession = {
  load: ensureLoaded,

  async enableMicrophone(): Promise<void> {
    if (get().listening || get().starting) return;
    set({ micProblem: null, starting: true });
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        set({ micProblem: "unsupported" });
        return;
      }
      if (!(await ensureLoaded())) return;
      stopExample();
      await getAudio().startMicrophone();
      set({ listening: true, mel: { kind: "microphone" }, melLast: { kind: "microphone" }, frame: null });
    } catch (cause) {
      set({ micProblem: micProblemOf(cause) });
    } finally {
      set({ starting: false });
    }
  },

  disableMicrophone(): void {
    audio?.stop();
    set({ listening: false, mel: null, frame: null });
  },

  async playSample(file: string): Promise<void> {
    if (get().playing) return;
    if (!(await ensureLoaded())) return;
    stopExample();
    set({ playing: file, mel: { kind: "sample", file }, melLast: { kind: "sample", file } });
    try {
      await getAudio().playSample(SAMPLE_BASE + file);
    } catch (cause) {
      set({ error: cause instanceof Error ? cause.message : String(cause) });
    } finally {
      set((s) => ({ playing: null, mel: s.listening ? { kind: "microphone" } : null }));
    }
  },

  /** Draws the spectrogram of a bundled clip without running the model. Used when the twin reports a sound: its own clip never reaches the page. */
  async showExample(classId: string): Promise<void> {
    await audioSession.loadSamples();
    const state = get();
    if (state.listening || state.playing || exampleTimer || !Array.isArray(state.samples)) return;
    const clip = state.samples.find((s) => s.classId === classId);
    if (!clip) return;
    let frames: Float32Array[];
    try {
      frames = logMel(padWaveform(wavTo16k(await fetchBytes(SAMPLE_BASE + clip.file))));
    } catch {
      return;
    }
    if (get().listening || get().playing || exampleTimer) return;
    set({ mel: { kind: "example", file: clip.file }, melLast: { kind: "example", file: clip.file } });
    let index = 0;
    exampleTimer = setInterval(() => {
      for (let i = 0; i < 5 && index < frames.length; i += 1) melBus.emit(frames[index++]);
      if (index >= frames.length) {
        stopExample();
        if (get().mel?.kind === "example") set({ mel: null });
      }
    }, 50);
  },

  recordClip(ms: number): Promise<Float32Array> {
    return getAudio().recordClip(ms);
  },

  async teach(label: string, clips: Float32Array[]): Promise<void> {
    await getAudio().teach(label, clips);
    set({ prototypes: getAudio().prototypes() });
  },

  async forget(label: string): Promise<void> {
    await getAudio().forget(label);
    set({ prototypes: getAudio().prototypes() });
  },

  setRoom(room: string): void {
    try {
      localStorage.setItem(ROOM_KEY, room);
    } catch {}
    set({ room });
  },

  async loadSamples(): Promise<void> {
    if (get().samples !== null) return;
    try {
      const response = await fetch(`${SAMPLE_BASE}manifest.json`);
      if (!response.ok || (response.headers.get("content-type") ?? "").includes("text/html")) throw new Error("missing");
      const manifest = (await response.json()) as { clips: SampleClip[] };
      set({ samples: manifest.clips });
    } catch {
      set({ samples: "missing" });
    }
  },
};
