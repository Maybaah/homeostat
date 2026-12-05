import type { TraceChainResponse, TraceEvent, TraceResponse } from "@hackathon418/shared";
import { useSyncExternalStore } from "react";
import { engine, useEngine } from "@/data";

export const TRACE_CAPACITY = 4000;
const DEEP_BACKFILL = 1000;
const NOTIFY_MS = 200;
const EXTRA_CAPACITY = 600;
const RATE_SECONDS = 60;

type ArrivalListener = (events: TraceEvent[]) => void;

let ordered: TraceEvent[] = [];
let snapshot: TraceEvent[] = [];
const byId = new Map<string, TraceEvent>();
const extra = new Map<string, TraceEvent>();
const pendingChains = new Map<string, Promise<void>>();
const listeners = new Set<() => void>();
const arrivalListeners = new Set<ArrivalListener>();
const rate = new Array<number>(RATE_SECONDS).fill(0);
let rateSecond = 0;
let total = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
let started = false;
let primedAt = 0;
let lastStoreTrace: TraceEvent[] | null = null;
let lastConnection = "";

function notify(): void {
  timer = undefined;
  snapshot = ordered.slice();
  for (const listener of listeners) listener();
}

function schedule(): void {
  if (timer === undefined) timer = setTimeout(notify, NOTIFY_MS);
}

function tickRate(count: number): void {
  const second = Math.floor(performance.now() / 1000);
  if (second !== rateSecond) {
    const gap = Math.min(RATE_SECONDS, second - rateSecond);
    for (let i = 1; i <= gap; i += 1) rate[(rateSecond + i) % RATE_SECONDS] = 0;
    rateSecond = second;
  }
  rate[second % RATE_SECONDS] += count;
}

function insert(event: TraceEvent): boolean {
  if (byId.has(event.id)) return false;
  byId.set(event.id, event);
  extra.delete(event.id);
  const last = ordered[ordered.length - 1];
  if (!last || last.t <= event.t) {
    ordered.push(event);
    return true;
  }
  let lo = 0;
  let hi = ordered.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (ordered[mid].t <= event.t) lo = mid + 1;
    else hi = mid;
  }
  ordered.splice(lo, 0, event);
  return false;
}

function trim(): void {
  if (ordered.length <= TRACE_CAPACITY) return;
  const dropped = ordered.splice(0, ordered.length - TRACE_CAPACITY);
  for (const event of dropped) byId.delete(event.id);
}

function ingest(events: TraceEvent[], live: boolean): void {
  const fresh: TraceEvent[] = [];
  for (const event of events) {
    const appended = insert(event);
    if (appended && live) fresh.push(event);
  }
  trim();
  if (fresh.length > 0) {
    total += fresh.length;
    tickRate(fresh.length);
    for (const listener of arrivalListeners) listener(fresh);
  }
  schedule();
}

function clear(): void {
  ordered = [];
  byId.clear();
  extra.clear();
  pendingChains.clear();
  primedAt = performance.now();
  schedule();
}

async function deepBackfill(): Promise<void> {
  if (engine.kind() !== "live") return;
  try {
    const { events } = await engine.get<TraceResponse>(`/trace?limit=${DEEP_BACKFILL}`);
    ingest(events, false);
  } catch {}
}

export function startTraceBuffer(): void {
  if (started) return;
  started = true;
  primedAt = performance.now();
  const sync = (state: ReturnType<typeof useEngine.getState>): void => {
    const connection = `${state.connection.kind}:${state.connection.status}`;
    if (connection !== lastConnection) {
      lastConnection = connection;
      if (state.connection.status === "open") void deepBackfill();
    }
    if (state.trace === lastStoreTrace) return;
    const previous = lastStoreTrace;
    lastStoreTrace = state.trace;
    if (state.trace.length === 0) {
      if (previous && previous.length > 0) clear();
      return;
    }
    const unseen = state.trace.filter((event) => !byId.has(event.id));
    if (unseen.length > 0) ingest(unseen, performance.now() - primedAt > 1500);
  };
  sync(useEngine.getState());
  useEngine.subscribe(sync);
}

function subscribe(listener: () => void): () => void {
  startTraceBuffer();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const getSnapshot = (): TraceEvent[] => snapshot;

export function useTraceBuffer(): TraceEvent[] {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}

export function getTraceBuffer(): TraceEvent[] {
  startTraceBuffer();
  return ordered;
}

export function getTraceEvent(id: string): TraceEvent | undefined {
  return byId.get(id) ?? extra.get(id);
}

export function onTraceArrival(listener: ArrivalListener): () => void {
  startTraceBuffer();
  arrivalListeners.add(listener);
  return () => arrivalListeners.delete(listener);
}

export function traceTotals(): { total: number; perSecond: number[]; buffered: number } {
  tickRate(0);
  const perSecond: number[] = [];
  for (let i = RATE_SECONDS - 1; i >= 1; i -= 1) perSecond.push(rate[(rateSecond - i + RATE_SECONDS * 2) % RATE_SECONDS]);
  return { total, perSecond, buffered: ordered.length };
}

export function fetchTraceChain(id: string): Promise<void> {
  const running = pendingChains.get(id);
  if (running) return running;
  const path = `/trace/${encodeURIComponent(id)}/chain`;
  if (!engine.supports("GET", path)) return Promise.resolve();
  const request = engine
    .get<TraceChainResponse>(path)
    .then(({ events }) => {
      let added = false;
      for (const event of events) {
        if (byId.has(event.id) || extra.has(event.id)) continue;
        extra.set(event.id, event);
        added = true;
      }
      while (extra.size > EXTRA_CAPACITY) {
        const oldest = extra.keys().next().value;
        if (oldest === undefined) break;
        extra.delete(oldest);
      }
      if (added) schedule();
    })
    .catch(() => {});
  pendingChains.set(id, request);
  return request;
}
