import type { TraceResponse, TwinControlRequest } from "@hackathon418/shared";
import type { ClientKind, EngineClient, HttpMethod } from "./client";
import { engineIsUp, LiveEngineClient } from "./live";
import { ReplayEngineClient } from "./replay";
import { useEngine } from "./store";
import { parseTime } from "@/lib/format";

const PROBE_BACKOFF_MS = [10000, 30000, 60000];
const TRACE_BACKFILL = 200;

let client: EngineClient | null = null;
let detach: (() => void) | null = null;
let probe: ReturnType<typeof setTimeout> | undefined;
let started = false;

function forcedKind(): ClientKind | null {
  const value = new URLSearchParams(location.search).get("source");
  return value === "live" || value === "replay" ? value : null;
}

function attach(next: EngineClient): void {
  detach?.();
  client?.stop();
  client = next;
  const store = useEngine.getState();
  store.resetAll();
  store.setConnection({ kind: next.kind, status: "connecting", label: next.label, range: null, lastMessageAt: null, messages: 0 });
  const offMessage = next.subscribe((message) => useEngine.getState().reduce(message));
  const offStatus = next.onStatus((status) => {
    useEngine.getState().setConnection({ status, label: next.label, range: next.timeRange() });
    if (status === "open" && next.kind === "live") void backfillTrace(next);
  });
  detach = () => {
    offMessage();
    offStatus();
  };
  next.start();
}

async function backfillTrace(source: EngineClient): Promise<void> {
  try {
    const { events } = await source.request<TraceResponse>("GET", `/trace?limit=${TRACE_BACKFILL}`);
    if (client !== source) return;
    const ordered = [...events].sort((a, b) => parseTime(a.t) - parseTime(b.t));
    for (const event of ordered) useEngine.getState().reduce({ type: "trace", event });
  } catch {}
}

export async function startEngine(): Promise<void> {
  if (started) return;
  started = true;
  const forced = forcedKind();
  const live = forced ? forced === "live" : await engineIsUp();
  attach(live ? new LiveEngineClient() : new ReplayEngineClient());
  if (forced || live) return;
  scheduleProbe(0);
}

function scheduleProbe(attempt: number): void {
  const delay = PROBE_BACKOFF_MS[Math.min(attempt, PROBE_BACKOFF_MS.length - 1)];
  probe = setTimeout(async () => {
    const watched = client;
    if (watched?.kind !== "replay") return;
    const up = await engineIsUp();
    if (client !== watched) return;
    if (up) attach(new LiveEngineClient());
    else scheduleProbe(attempt + 1);
  }, delay);
}

export function stopEngine(): void {
  clearTimeout(probe);
  detach?.();
  client?.stop();
  client = null;
  started = false;
}

function current(): EngineClient {
  if (!client) throw new Error("The engine client has not started yet");
  return client;
}

async function control(request: TwinControlRequest): Promise<void> {
  if (request.action === "seek" || request.action === "reset" || request.action === "scenario") {
    useEngine.getState().resetStreams();
  }
  await current().control(request);
}

export const engine = {
  kind: (): ClientKind | null => client?.kind ?? null,
  supports: (method: HttpMethod, path: string): boolean => client?.supports(method, path) ?? false,
  get: <T>(path: string): Promise<T> => current().request<T>("GET", path),
  post: <T>(path: string, body?: unknown): Promise<T> => current().request<T>("POST", path, body ?? {}),
  patch: <T>(path: string, body: unknown): Promise<T> => current().request<T>("PATCH", path, body),
  del: <T>(path: string): Promise<T> => current().request<T>("DELETE", path),
  focusRoom: (room: string | null): void => client?.send({ type: "focus", room }),
  play: (): Promise<void> => control({ action: "play" }),
  pause: (): Promise<void> => control({ action: "pause" }),
  setSpeed: (speed: number): Promise<void> => control({ action: "speed", speed }),
  seek: (t: string): Promise<void> => control({ action: "seek", t }),
  control,
};
