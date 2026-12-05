import { HysteresisDetector, Timeline } from "./detector";
import { cosine, defaultStore, meanVector, normalize } from "./fewshot";
import {
  HOP_SAMPLES,
  LogMelStream,
  MEL_BANDS,
  MIN_SAMPLES,
  PATCH_FRAMES,
  PATCH_HOP,
  SAMPLE_RATE,
  logMel,
  padWaveform,
  patchesFromFrames,
  rmsDb,
  stackPatch,
} from "./features";
import { TEMPORAL_STATE, loadModels, runHead, runTemporal, runYamnet, type LoadedModels } from "./models";
import { StreamingResampler, resampleTo16k } from "./resample";
import type {
  AudioDetection,
  AudioEngineEvents,
  AudioEngineOptions,
  AudioFrame,
  AudioInput,
  EngineStatus,
  FewShotPrototype,
  HomeEventKind,
  Hysteresis,
  Scored,
  TimelineEntry,
} from "./types";
import { wavTo16k } from "./wav";

const CAPTURE_WORKLET = `class HomeostatCapture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) {
      this.buf[this.n++] = ch[i];
      if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice()); this.n = 0; }
    }
    return true;
  }
}
registerProcessor("homeostat-capture", HomeostatCapture);`;

const FEW_SHOT_HYSTERESIS = { minOnFrames: 1, holdMs: 2500, cooldownMs: 3000 };
const FRIDGE_KEY = "homeostat-audio-fridge-baseline";
const MAX_BACKLOG = 4;

type Listener<K extends keyof AudioEngineEvents> = (payload: AudioEngineEvents[K]) => void;

export type AnalyzeResult = { frames: AudioFrame[]; detections: AudioDetection[] };

export type AudioEngine = {
  readonly status: EngineStatus;
  load(): Promise<void>;
  startMicrophone(constraints?: MediaTrackConstraints): Promise<void>;
  stop(): void;
  analyze(input: AudioInput, sampleRate?: number): Promise<AnalyzeResult>;
  playSample(url: string, opts?: { audible?: boolean }): Promise<AudioDetection[]>;
  recordClip(ms: number): Promise<Float32Array>;
  teach(label: string, clips: AudioInput[], opts?: { threshold?: number }): Promise<FewShotPrototype>;
  forget(label: string): Promise<void>;
  prototypes(): FewShotPrototype[];
  calibrateFridge(clips?: AudioInput[]): Promise<{ profile: number[]; frames: number }>;
  getTimeline(): TimelineEntry[];
  classes(): { id: string; label: string; homeEvent: HomeEventKind }[];
  reset(): void;
  on<K extends keyof AudioEngineEvents>(event: K, cb: Listener<K>): () => void;
};

const toFloat = (input: AudioInput, sampleRate?: number): Float32Array =>
  input instanceof Float32Array ? (sampleRate && sampleRate !== SAMPLE_RATE ? resampleTo16k(input, sampleRate) : input) : wavTo16k(input);

export function createAudioEngine(options: AudioEngineOptions = {}): AudioEngine {
  const base = options.modelBaseUrl ?? "/models/audio/";
  const wasmPaths = options.wasmPaths ?? (options.fetchBytes ? undefined : base + "ort/");
  const fetchBytes = options.fetchBytes ?? (async (url: string) => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    return r.arrayBuffer();
  });
  const topK = options.topK ?? 5;
  const useTemporal = options.temporal;
  const now = options.now ?? (() => Date.now());
  const store = options.store ?? defaultStore();
  const listeners = new Map<string, Set<(p: unknown) => void>>();
  const detector = new HysteresisDetector();
  const timeline = new Timeline(options.timelineMs ?? 5 * 60 * 1000);
  let models: LoadedModels | null = null;
  let loading: Promise<void> | null = null;
  let status: EngineStatus = "idle";
  let protos: FewShotPrototype[] = [];
  let stream = new LogMelStream();
  let gru = new Float32Array(TEMPORAL_STATE);
  let ema: Float32Array | null = null;
  let queue: Promise<unknown> = Promise.resolve();
  let backlog = 0;
  let seq = 0;
  let fridgeRun = 0;
  let fridgeCalibrated: number[] | null = null;
  let mic: { ctx: AudioContext; media: MediaStream; node: AudioWorkletNode; resampler: StreamingResampler } | null = null;
  let micPaused = false;
  let taps: ((x: Float32Array) => void)[] = [];
  let sessionStart = now();

  try {
    const raw = globalThis.localStorage?.getItem(FRIDGE_KEY);
    if (raw) fridgeCalibrated = JSON.parse(raw);
  } catch {
    fridgeCalibrated = null;
  }

  const emit = <K extends keyof AudioEngineEvents>(event: K, payload: AudioEngineEvents[K]) => {
    listeners.get(event)?.forEach((cb) => {
      try {
        cb(payload);
      } catch (e) {
        console.error(e);
      }
    });
  };

  const setStatus = (s: EngineStatus) => {
    status = s;
    emit("status", s);
  };

  const load = () => {
    if (!loading) {
      setStatus("loading");
      loading = (async () => {
        models = await loadModels(base, fetchBytes, wasmPaths, useTemporal ?? true);
        protos = await store.load().catch(() => []);
        setStatus("ready");
      })().catch((e: Error) => {
        loading = null;
        setStatus("error");
        emit("error", e);
        throw e;
      });
    }
    return loading;
  };

  const beginSession = () => {
    stream = new LogMelStream();
    gru = new Float32Array(TEMPORAL_STATE);
    ema = null;
    fridgeRun = 0;
    detector.reset();
    sessionStart = now();
  };

  const topKOf = (scores: Float32Array): Scored[] => {
    const names = models!.audiosetNames;
    return Array.from(scores.keys())
      .sort((a, b) => scores[b] - scores[a])
      .slice(0, topK)
      .map((i) => ({ label: names[i], confidence: round(scores[i]) }));
  };

  const fridgeScore = (patch: Float32Array) => {
    const fa = models!.thresholds.fridgeAnomaly;
    const mu = fridgeCalibrated ?? fa?.mu;
    if (!mu || !fa) return null;
    const prof = new Float64Array(MEL_BANDS);
    for (let i = 0; i < PATCH_FRAMES; i++) for (let j = 0; j < MEL_BANDS; j++) prof[j] += patch[i * MEL_BANDS + j] / PATCH_FRAMES;
    const pm = prof.reduce((a, b) => a + b, 0) / MEL_BANDS;
    const mm = mu.reduce((a, b) => a + b, 0) / MEL_BANDS;
    let s = 0;
    for (let j = 0; j < MEL_BANDS; j++) s += Math.abs(prof[j] - pm - (mu[j] - mm)) / fa.sd[j];
    return { score: round(s / MEL_BANDS), threshold: fa.suggestedThreshold ?? 1.5, baseline: fridgeCalibrated ? ("calibrated" as const) : ("dataset" as const) };
  };

  const makeDetection = (classId: string, confidence: number, t: number, scores: Scored[], extra: Partial<AudioDetection> = {}): AudioDetection => {
    const th = models!.thresholds;
    const custom = classId.startsWith("custom:");
    return {
      id: `aud-${now().toString(36)}-${(seq++).toString(36)}`,
      classId,
      label: custom ? classId.slice(7) : th.labels[classId] ?? classId,
      homeEvent: custom ? "custom" : (th.homeEvent[classId] ?? "other"),
      confidence: round(confidence),
      topK: scores,
      t: round(t),
      at: new Date(sessionStart + t * 1000).toISOString(),
      ...extra,
    };
  };

  const stepPatch = async (patch: Float32Array, t: number, rms: number): Promise<{ frame: AudioFrame; detections: AudioDetection[] }> => {
    const m = models!;
    const th = m.thresholds;
    const t0 = performance.now();
    const [{ scores, embedding }] = await runYamnet(m, [patch]);
    const head = await runHead(m, embedding);
    let probs: Float32Array;
    if (m.temporal && (useTemporal ?? th.useTemporal ?? true)) {
      const size = th.temporalState ?? TEMPORAL_STATE;
      if (gru.length !== size) gru = new Float32Array(size);
      const r = await runTemporal(m, embedding, gru);
      gru = r.state;
      probs = r.probs;
    } else {
      ema = ema ? ema.map((v, i) => 0.5 * head[i] + 0.5 * v) : head;
      probs = ema;
    }
    const classes = th.classes;
    const speechAs = scores[th.speech.audiosetIndex];
    const speechHead = head[classes.indexOf("speech")];
    const speech = speechAs >= th.speech.threshold || speechHead >= th.speech.headThreshold;
    const silent = rms < th.silenceDb;
    const latencyMs = round(performance.now() - t0);
    if (speech) {
      emit("speech", { t: round(t), confidence: round(Math.max(speechAs, speechHead)) });
      const frame: AudioFrame = {
        t: round(t), rmsDb: round(rms), silent, speech: true, label: th.labels.speech ?? "speech (ignored)", classId: "speech",
        homeEvent: "speech", confidence: round(Math.max(speechAs, speechHead)), probs: {}, topK: [], latencyMs,
      };
      return { frame, detections: [] };
    }
    const probMap: Record<string, number> = {};
    classes.forEach((c, i) => (probMap[c] = round(probs[i])));
    let best = 0;
    for (let i = 1; i < probs.length; i++) if (probs[i] > probs[best]) best = i;
    const tk = topKOf(scores);
    const scoreMap: Record<string, number> = { ...probMap };
    const config: Record<string, Hysteresis> = { ...th.hysteresis };
    let fewShot: AudioFrame["fewShot"];
    for (const p of protos) {
      const sim = silent ? 0 : cosine(embedding, p.vector);
      if (!silent && (!fewShot || sim > fewShot.similarity)) fewShot = { label: p.label, similarity: round(sim) };
      scoreMap[`custom:${p.label}`] = sim;
      config[`custom:${p.label}`] = { on: p.threshold, off: p.threshold - 0.05, ...FEW_SHOT_HYSTERESIS };
    }
    let fridgeAnomaly: AudioFrame["fridgeAnomaly"];
    if (probMap.fridge_hum >= 0.3 || detector.isActive("fridge_hum")) {
      const f = fridgeScore(patch);
      if (f) {
        fridgeAnomaly = { ...f, experimental: true };
        fridgeRun = f.score > f.threshold ? fridgeRun + 1 : 0;
      }
    } else fridgeRun = 0;
    scoreMap.fridge_anomaly = fridgeRun;
    config.fridge_anomaly = { on: 3, off: 1, minOnFrames: 1, holdMs: 10000, cooldownMs: 60000 };
    const tMs = t * 1000;
    const { started, updated, ended } = detector.step(tMs, scoreMap, config);
    const detections: AudioDetection[] = [];
    for (const s of started) {
      const d =
        s.id === "fridge_anomaly"
          ? { ...makeDetection("fridge_anomaly", probMap.fridge_hum, t, tk, { experimental: true }), label: "fridge hum deviates from baseline (experimental)", homeEvent: "fridge_anomaly" as const }
          : makeDetection(s.id, s.score, t, tk, s.id.startsWith("custom:") ? { fewShot: true } : {});
      detections.push(d);
      timeline.add({ ...d, peak: d.confidence });
      emit("detection", d);
    }
    for (const u of updated) timeline.bump(u.id, u.id === "fridge_anomaly" ? probMap.fridge_hum : u.score);
    for (const e of ended) {
      const entry = timeline.end(e.id, round(t), e.id === "fridge_anomaly" ? 0 : e.peak);
      if (entry) emit("detectionEnd", entry);
    }
    const frame: AudioFrame = {
      t: round(t), rmsDb: round(rms), silent, speech: false, label: th.labels[classes[best]] ?? classes[best], classId: classes[best],
      homeEvent: th.homeEvent[classes[best]] ?? "other", confidence: round(probs[best]), probs: probMap, topK: tk, embedding,
      fewShot, fridgeAnomaly, latencyMs,
    };
    return { frame, detections };
  };

  const onFrames = (chunk: Float32Array) => {
    stream.push(chunk, (f, index) => {
      emit("logmel", { frame: f, index, t: round(((index * 160 + 400) / SAMPLE_RATE)) });
      const n = index + 1;
      if (n >= PATCH_FRAMES && (n - PATCH_FRAMES) % PATCH_HOP === 0) {
        const frames = stream.frames;
        const startIdx = frames.length - PATCH_FRAMES;
        const patch = stackPatch(frames, startIdx);
        let e = 0;
        for (let i = startIdx; i < frames.length; i++) e += stream.frameRms[i];
        const rms = 10 * Math.log10(e / PATCH_FRAMES + 1e-12);
        const p = (n - PATCH_FRAMES) / PATCH_HOP;
        const t = (p * HOP_SAMPLES + MIN_SAMPLES) / SAMPLE_RATE;
        stream.trim(PATCH_FRAMES * 2);
        if (backlog >= MAX_BACKLOG) return;
        backlog++;
        queue = queue
          .then(() => stepPatch(patch, t, rms))
          .then((r) => emit("frame", r.frame))
          .catch((err: Error) => emit("error", err))
          .finally(() => backlog--);
      }
    });
  };

  const feed16k = (x: Float32Array) => {
    for (const tap of taps) tap(x);
    onFrames(x);
  };

  const engine: AudioEngine = {
    get status() {
      return status;
    },
    load,
    async startMicrophone(constraints) {
      await load();
      if (mic) return;
      const media = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false, ...constraints },
      });
      const ctx = new AudioContext();
      const url = URL.createObjectURL(new Blob([CAPTURE_WORKLET], { type: "application/javascript" }));
      await ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      const src = ctx.createMediaStreamSource(media);
      const node = new AudioWorkletNode(ctx, "homeostat-capture");
      const sink = ctx.createGain();
      sink.gain.value = 0;
      src.connect(node);
      node.connect(sink);
      sink.connect(ctx.destination);
      const resampler = new StreamingResampler(ctx.sampleRate, SAMPLE_RATE);
      node.port.onmessage = (ev: MessageEvent<Float32Array>) => {
        if (!micPaused) feed16k(resampler.push(ev.data));
      };
      beginSession();
      mic = { ctx, media, node, resampler };
      setStatus("listening");
    },
    stop() {
      if (!mic) return;
      mic.node.port.onmessage = null;
      mic.media.getTracks().forEach((t) => t.stop());
      void mic.ctx.close();
      mic = null;
      setStatus(models ? "ready" : "idle");
    },
    async analyze(input, sampleRate) {
      await load();
      await queue;
      beginSession();
      const x = padWaveform(toFloat(input, sampleRate));
      const frames = logMel(x);
      frames.forEach((f, index) => emit("logmel", { frame: f, index, t: round((index * 160 + 400) / SAMPLE_RATE) }));
      const patches = patchesFromFrames(frames);
      const out: AnalyzeResult = { frames: [], detections: [] };
      for (let p = 0; p < patches.length; p++) {
        const start = p * HOP_SAMPLES;
        const r = await stepPatch(patches[p], (start + MIN_SAMPLES) / SAMPLE_RATE, rmsDb(x, start, start + MIN_SAMPLES));
        emit("frame", r.frame);
        out.frames.push(r.frame);
        out.detections.push(...r.detections);
      }
      return out;
    },
    async playSample(url, opts = {}) {
      await load();
      const bytes = await fetchBytes(url);
      const x = wavTo16k(bytes);
      const found: AudioDetection[] = [];
      const off = engine.on("detection", (d) => found.push(d));
      const wasListening = !!mic;
      micPaused = true;
      if (!wasListening) beginSession();
      if (opts.audible !== false && typeof AudioContext !== "undefined") {
        const ctx = mic?.ctx ?? new AudioContext();
        const buf = ctx.createBuffer(1, x.length, SAMPLE_RATE);
        buf.copyToChannel(x as Float32Array<ArrayBuffer>, 0);
        const src = ctx.createBufferSource();
        src.buffer = buf;
        src.connect(ctx.destination);
        src.onended = () => {
          if (!mic) void ctx.close();
        };
        src.start();
      }
      const chunk = 1600;
      const tail = new Float32Array(MIN_SAMPLES);
      const all = new Float32Array(x.length + tail.length);
      all.set(x);
      for (let i = 0; i < all.length; i += chunk) {
        feed16k(all.subarray(i, Math.min(all.length, i + chunk)));
        await new Promise((r) => setTimeout(r, (chunk / SAMPLE_RATE) * 1000));
      }
      await queue;
      micPaused = false;
      off();
      return found;
    },
    recordClip(ms) {
      if (!mic) return Promise.reject(new Error("microphone is not running"));
      const need = Math.round((ms / 1000) * SAMPLE_RATE);
      return new Promise((resolve) => {
        const out = new Float32Array(need);
        let n = 0;
        const tap = (x: Float32Array) => {
          const k = Math.min(x.length, need - n);
          out.set(x.subarray(0, k), n);
          n += k;
          if (n >= need) {
            taps = taps.filter((t) => t !== tap);
            resolve(out);
          }
        };
        taps.push(tap);
      });
    },
    async teach(label, clips, opts = {}) {
      await load();
      const m = models!;
      const th = m.thresholds;
      if (clips.length < 3) throw new Error("teach() needs at least 3 clips (5 recommended)");
      const clipMeans: Float32Array[] = [];
      for (const c of clips) {
        const x = toFloat(c);
        const xp = padWaveform(x);
        const patches = patchesFromFrames(logMel(xp));
        const res = await runYamnet(m, patches);
        const keep = res.filter((r, p) => {
          const s = p * HOP_SAMPLES;
          return r.scores[th.speech.audiosetIndex] < th.speech.threshold && rmsDb(xp, s, s + MIN_SAMPLES) >= th.silenceDb;
        });
        if (keep.length) clipMeans.push(normalize(meanVector(keep.map((r) => r.embedding))));
      }
      if (clipMeans.length < 3) throw new Error("fewer than 3 clips had non-silent, non-speech audio");
      const proto: FewShotPrototype = {
        label,
        vector: Array.from(normalize(meanVector(clipMeans))),
        examples: clipMeans.length,
        threshold: opts.threshold ?? th.fewShotThreshold,
        createdAt: new Date(now()).toISOString(),
      };
      await store.save(proto);
      protos = [...protos.filter((p) => p.label !== label), proto];
      return proto;
    },
    async forget(label) {
      await store.remove(label);
      protos = protos.filter((p) => p.label !== label);
      detector.forget(`custom:${label}`);
    },
    prototypes: () => protos.map((p) => ({ ...p })),
    async calibrateFridge(clips) {
      await load();
      let frames: Float32Array[];
      if (clips?.length) frames = clips.flatMap((c) => logMel(toFloat(c)));
      else frames = stream.frames.slice();
      if (frames.length < PATCH_FRAMES) throw new Error("need at least 1 s of fridge hum to calibrate");
      const prof = new Array(MEL_BANDS).fill(0);
      for (const f of frames) for (let j = 0; j < MEL_BANDS; j++) prof[j] += f[j] / frames.length;
      fridgeCalibrated = prof.map(round);
      try {
        globalThis.localStorage?.setItem(FRIDGE_KEY, JSON.stringify(fridgeCalibrated));
      } catch {
        void 0;
      }
      return { profile: fridgeCalibrated, frames: frames.length };
    },
    getTimeline: () => {
      timeline.prune(now());
      return timeline.list();
    },
    classes: () => {
      const th = models?.thresholds;
      return th ? th.classes.map((id) => ({ id, label: th.labels[id], homeEvent: th.homeEvent[id] })) : [];
    },
    reset() {
      beginSession();
      timeline.clear();
    },
    on(event, cb) {
      let set = listeners.get(event);
      if (!set) listeners.set(event, (set = new Set()));
      set.add(cb as (p: unknown) => void);
      return () => set!.delete(cb as (p: unknown) => void);
    },
  };
  return engine;
}

function round(v: number) {
  return Math.round(v * 10000) / 10000;
}
