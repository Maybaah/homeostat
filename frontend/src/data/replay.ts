import type {
  ClockState,
  EngineHealthResponse,
  EngineMessage,
  HomeState,
  ModulesResponse,
  Tick,
  TraceChainResponse,
  TraceEvent,
  TraceResponse,
  TwinControlRequest,
  TwinControlResponse,
} from "@hackathon418/shared";
import {
  Emitter,
  EngineRequestError,
  type ConnectionStatus,
  type EngineClient,
  type HttpMethod,
  type MessageListener,
  type StatusListener,
  type TimeRange,
} from "./client";
import { REPLAY_BASE, REPLAY_MANIFEST, stableJson, type ReplayFrame, type ReplayManifest } from "./replay-format";
import { parseTime } from "@/lib/format";

const TRACE_CHAIN = /^\/trace\/([^/?]+)\/chain$/;
const STEP_MS = 100;
const HEARTBEAT_MS = 500;
const SEEK_TRACE_BACKFILL = 40;
const LATEST_ONLY = new Set(["flows", "power.frame", "comfort", "plan", "hardware", "modules", "intelligence"]);

async function fetchJson<T>(file: string): Promise<T> {
  const response = await fetch(`${REPLAY_BASE}/${file}`);
  if (!response.ok) throw new EngineRequestError(`Replay file ${file} is missing`, response.status, file);
  return (await response.json()) as T;
}

export class ReplayEngineClient implements EngineClient {
  readonly kind = "replay" as const;
  label = "Replay";

  private messages = new Emitter<EngineMessage>();
  private statuses = new Emitter<ConnectionStatus>();
  private manifest: ReplayManifest | null = null;
  private snapshot: HomeState | null = null;
  private frames: ReplayFrame[] = [];
  private traceIndex: Map<string, TraceEvent> | null = null;
  private cursor = 0;
  private position = 0;
  private speed = 1;
  private playing = true;
  private lastTick: Tick | null = null;
  private timer: ReturnType<typeof setInterval> | undefined;
  private lastStepAt = 0;
  private lastTickEmitAt = 0;
  private stopped = true;

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.statuses.emit("connecting");
    void this.load();
  }

  stop(): void {
    this.stopped = true;
    clearInterval(this.timer);
    this.statuses.emit("closed");
  }

  subscribe(listener: MessageListener): () => void {
    return this.messages.on(listener);
  }

  onStatus(listener: StatusListener): () => void {
    return this.statuses.on(listener);
  }

  send(): void {}

  timeRange(): TimeRange | null {
    if (!this.manifest) return null;
    return { start: this.manifest.start, end: this.timeAt(this.manifest.durationS) };
  }

  supports(method: HttpMethod, path: string): boolean {
    if (method === "POST" && path === "/twin/control") return true;
    if (method === "GET" && ["/health", "/state", "/modules", "/trace"].includes(path.split("?")[0])) return true;
    if (method === "GET" && TRACE_CHAIN.test(path)) return true;
    return this.restFile(method, path, undefined) !== undefined;
  }

  async request<T>(method: HttpMethod, path: string, body?: unknown): Promise<T> {
    if (method === "POST" && path === "/twin/control") {
      return (await this.control(body as TwinControlRequest)) as T;
    }
    const file = this.restFile(method, path, body);
    if (file) return fetchJson<T>(file);
    const bare = path.split("?")[0];
    if (method === "GET" && this.snapshot) {
      if (bare === "/state") return this.snapshot as T;
      if (bare === "/modules") return { modules: this.snapshot.modules } satisfies ModulesResponse as T;
      if (bare === "/trace") return { events: this.traceBefore(this.position, 200) } satisfies TraceResponse as T;
      const chainOf = TRACE_CHAIN.exec(bare);
      if (chainOf) return this.traceChain(decodeURIComponent(chainOf[1])) as T;
      if (bare === "/health") {
        const health: EngineHealthResponse = {
          ok: true,
          version: "replay",
          mode: this.snapshot.clock.mode,
          uptimeS: Math.round(this.position),
          clients: 1,
          plugins: [],
        };
        return health as T;
      }
    }
    throw new EngineRequestError("This needs the engine. The page is showing a recorded replay.", 503, path);
  }

  async control(request: TwinControlRequest): Promise<TwinControlResponse> {
    switch (request.action) {
      case "play":
        this.playing = true;
        break;
      case "pause":
        this.playing = false;
        break;
      case "speed":
        this.speed = Math.max(0.25, request.speed);
        break;
      case "seek":
        this.seek((parseTime(request.t) - this.startMs()) / 1000);
        break;
      case "reset":
        this.seek(0);
        break;
      case "scenario":
        throw new EngineRequestError("Scenarios need the engine. The page is showing a recorded replay.", 503, "/twin/control");
    }
    this.emitHeartbeat();
    return { clock: this.clock() };
  }

  private async load(): Promise<void> {
    try {
      const manifest = await fetchJson<ReplayManifest>(REPLAY_MANIFEST);
      const [snapshot, ...timelines] = await Promise.all([
        fetchJson<HomeState>(manifest.snapshot),
        ...manifest.timeline.map((file) => fetchJson<ReplayFrame[]>(file)),
      ]);
      if (this.stopped) return;
      this.manifest = manifest;
      this.snapshot = snapshot;
      this.frames = timelines.flat().sort((a, b) => a.at - b.at);
      this.label = manifest.name;
      this.speed = manifest.speed;
      this.playing = true;
      this.statuses.emit("open");
      this.seek(0);
      this.lastStepAt = performance.now();
      this.timer = setInterval(() => this.step(), STEP_MS);
    } catch {
      if (!this.stopped) this.statuses.emit("closed");
    }
  }

  private restFile(method: HttpMethod, path: string, body: unknown): string | undefined {
    const rest = this.manifest?.rest;
    if (!rest) return undefined;
    if (body !== undefined) {
      const withBody = rest[`${method} ${path} ${stableJson(body)}`];
      if (withBody) return withBody;
    }
    return rest[`${method} ${path}`];
  }

  private startMs(): number {
    return this.manifest ? parseTime(this.manifest.start) : 0;
  }

  private timeAt(position: number): string {
    return new Date(this.startMs() + position * 1000).toISOString();
  }

  private clock(): ClockState {
    const base = this.snapshot!.clock;
    return { ...base, t: this.timeAt(this.position), speed: this.speed, playing: this.playing };
  }

  // The recording keeps a sample of the trace, so a chain stops where a cause was not recorded.
  private traceChain(root: string): TraceChainResponse {
    if (!this.traceIndex) {
      this.traceIndex = new Map();
      for (const frame of this.frames) if (frame.msg.type === "trace") this.traceIndex.set(frame.msg.event.id, frame.msg.event);
    }
    const events: TraceEvent[] = [];
    const seen = new Set<string>([root]);
    const queue = [root];
    while (queue.length > 0 && events.length < 200) {
      const event = this.traceIndex.get(queue.shift()!);
      if (!event) continue;
      events.push(event);
      for (const cause of event.causes ?? []) {
        if (!seen.has(cause)) {
          seen.add(cause);
          queue.push(cause);
        }
      }
    }
    if (events.length === 0) throw new EngineRequestError("That event is not in the recording.", 404, `/trace/${root}/chain`);
    return { root, events };
  }

  private traceBefore(position: number, limit: number): TraceEvent[] {
    const events: TraceEvent[] = [];
    for (const frame of this.frames) {
      if (frame.at > position) break;
      if (frame.msg.type === "trace") events.push(frame.msg.event);
    }
    return events.slice(-limit);
  }

  private seek(position: number): void {
    if (!this.snapshot || !this.manifest) return;
    const duration = this.manifest.durationS;
    this.position = Math.min(Math.max(0, position), Math.max(0, duration - 0.001));
    this.lastTick = null;
    this.messages.emit({ type: "snapshot", state: { ...this.snapshot, clock: this.clock() } });

    const latest = new Map<string, EngineMessage>();
    let cursor = 0;
    for (; cursor < this.frames.length && this.frames[cursor].at <= this.position; cursor += 1) {
      const msg = this.frames[cursor].msg;
      if (msg.type === "tick") this.lastTick = msg.tick;
      else if (msg.type === "csi.window") latest.set(`csi.window:${msg.window.room}`, msg);
      else if (LATEST_ONLY.has(msg.type)) latest.set(msg.type, msg);
    }
    this.cursor = cursor;
    this.emitHeartbeat();
    for (const msg of latest.values()) this.messages.emit(msg);
    for (const event of this.traceBefore(this.position, SEEK_TRACE_BACKFILL)) this.messages.emit({ type: "trace", event });
  }

  private emitHeartbeat(): void {
    if (!this.lastTick) return;
    this.lastTickEmitAt = performance.now();
    this.messages.emit({
      type: "tick",
      tick: { ...this.lastTick, t: this.timeAt(this.position), speed: this.speed, playing: this.playing },
    });
  }

  private step(): void {
    const now = performance.now();
    const elapsed = (now - this.lastStepAt) / 1000;
    this.lastStepAt = now;
    if (!this.manifest || !this.playing) return;

    this.position += elapsed * this.speed;
    if (this.position >= this.manifest.durationS) {
      this.seek(0);
      return;
    }

    let tick: Tick | null = null;
    while (this.cursor < this.frames.length && this.frames[this.cursor].at <= this.position) {
      const msg = this.frames[this.cursor].msg;
      this.cursor += 1;
      if (msg.type === "tick") tick = msg.tick;
      else this.messages.emit(msg);
    }
    if (tick) {
      this.lastTick = tick;
      this.emitHeartbeat();
    } else if (now - this.lastTickEmitAt > HEARTBEAT_MS) {
      this.emitHeartbeat();
    }
  }
}
