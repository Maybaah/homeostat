import type { ModuleInfo, TraceEvent, TraceStage } from "@hackathon418/shared";
import { useEffect, useState } from "react";
import { useEngine } from "@/data";
import { SOURCE_KINDS } from "@/design/tokens";
import { getTraceBuffer, getTraceEvent, nearestSense, onTraceArrival, traceTotals } from "@/trace";
import { parseTime } from "@/lib/format";

export const MAIN_STAGES: readonly TraceStage[] = ["sense", "infer", "fuse", "decide", "act"];

export type Activity = {
  basis: "calls" | "events";
  perMinute: number;
  spark: number[];
  latencyMs: number | null;
  calls: number;
  events: number;
};

export type ProcessNode = {
  id: string;
  info: ModuleInfo | null;
  label: string;
  short: string;
  echoOf: string | null;
  area: string;
  stage: TraceStage;
  stageBasis: "trace" | "description" | "kind";
  activity: Activity;
  selfLinks: number;
};

export type ProcessEdge = { from: string; to: string; count: number };

export type ProcessSummary = {
  ready: number;
  degraded: number;
  stub: number;
  measured: number;
  synthetic: number;
  eventsPerSecond: number;
  rate: number[];
  buffered: number;
  senseToActMs: number | null;
  senseToActSamples: number;
  actEvents: number;
};

export type ProcessModel = {
  nodes: ProcessNode[];
  edges: ProcessEdge[];
  summary: ProcessSummary;
  signature: string;
};

const KEYWORDS: [TraceStage, RegExp][] = [
  ["fuse", /\b(fusion|fuse[sd]?)\b/i],
  ["plan", /\b(forecast\w*|optimi[sz]\w*|planner|day plan|milp|schedul\w*)\b/i],
  ["learn", /\b(feedback|preference vector|learn\w*|nudge\w*|taught|teach)\b/i],
  ["decide", /\b(comfort|conflict|compromise|decision|decides?|polic(y|ies)|recipes?|dish)\b/i],
  ["act", /\b(automation|actuat\w*|rule engine)\b/i],
];

const isLoopStage = (stage: TraceStage): boolean => stage === "learn" || stage === "plan";

function guessStage(info: ModuleInfo | null): { stage: TraceStage; basis: "description" | "kind" } {
  if (!info) return { stage: "infer", basis: "kind" };
  const text = `${info.id} ${info.label} ${info.description}`;
  for (const [stage, pattern] of KEYWORDS) if (pattern.test(text)) return { stage, basis: "description" };
  return { stage: info.kind === "simulator" || info.kind === "io" ? "sense" : "infer", basis: "kind" };
}

const SAMPLE_MS = 1000;
const BUCKET_S = 5;
const BUCKETS = 12;
const WINDOW = BUCKET_S * BUCKETS;

type Sample = { calls: number; events: number };
const samples = new Map<string, Sample[]>();
const liveEvents = new Map<string, number>();
const stickyStage = new Map<string, TraceStage>();
let listening = false;

function listen(): void {
  if (listening) return;
  listening = true;
  onTraceArrival((events) => {
    for (const event of events) {
      liveEvents.set(event.module, (liveEvents.get(event.module) ?? 0) + 1);
      if (isLoopStage(event.stage)) {
        const key = `${event.module}@${event.stage}`;
        liveEvents.set(key, (liveEvents.get(key) ?? 0) + 1);
      }
    }
  });
}

function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function activityOf(id: string, info: ModuleInfo | null, bufferEvents: number, traceLatency: number | null): Activity {
  const list = samples.get(id) ?? [];
  const calls = info?.stats.calls ?? 0;
  const basis: Activity["basis"] = calls > 0 ? "calls" : "events";
  const pick = (s: Sample): number => (basis === "calls" ? s.calls : s.events);
  const spark: number[] = [];
  for (let b = BUCKETS; b >= 1; b -= 1) {
    const end = list.length - 1 - (b - 1) * BUCKET_S;
    const start = end - BUCKET_S;
    spark.push(start >= 0 ? Math.max(0, pick(list[end]) - pick(list[start])) : 0);
  }
  const span = Math.min(list.length - 1, WINDOW);
  const perMinute = span > 0 ? (Math.max(0, pick(list[list.length - 1]) - pick(list[list.length - 1 - span])) / span) * 60 : 0;
  const latencyMs = calls > 0 ? (info?.stats.avgLatencyMs ?? null) : traceLatency;
  return { basis, perMinute, spark, latencyMs, calls, events: bufferEvents };
}

export function computeModel(modules: ModuleInfo[], buffer: TraceEvent[]): ProcessModel {
  const stageCounts = new Map<string, Partial<Record<TraceStage, number>>>();
  const eventCounts = new Map<string, number>();
  const latencySum = new Map<string, [number, number]>();
  const edgeCounts = new Map<string, number>();
  const selfLinks = new Map<string, number>();
  const acts: TraceEvent[] = [];

  for (const event of buffer) {
    const counts = stageCounts.get(event.module) ?? {};
    counts[event.stage] = (counts[event.stage] ?? 0) + 1;
    stageCounts.set(event.module, counts);
    eventCounts.set(event.module, (eventCounts.get(event.module) ?? 0) + 1);
    if (event.latencyMs !== undefined) {
      const sum = latencySum.get(event.module) ?? [0, 0];
      sum[0] += event.latencyMs;
      sum[1] += 1;
      latencySum.set(event.module, sum);
    }
    if (event.stage === "act") acts.push(event);
  }

  const dominant = new Map<string, TraceStage>();
  for (const [id, counts] of stageCounts) {
    dominant.set(id, (Object.entries(counts) as [TraceStage, number][]).sort((a, b) => b[1] - a[1])[0][0]);
  }
  const keyOf = (event: TraceEvent): string =>
    isLoopStage(event.stage) && dominant.get(event.module) !== event.stage ? `${event.module}@${event.stage}` : event.module;
  const echoes = new Map<string, { module: string; stage: TraceStage; count: number }>();
  for (const event of buffer) {
    const to = keyOf(event);
    if (to !== event.module) {
      const echo = echoes.get(to) ?? { module: event.module, stage: event.stage, count: 0 };
      echo.count += 1;
      echoes.set(to, echo);
    }
    for (const causeId of event.causes ?? []) {
      const cause = getTraceEvent(causeId);
      if (!cause) continue;
      const from = keyOf(cause);
      if (from === to) selfLinks.set(to, (selfLinks.get(to) ?? 0) + 1);
      else {
        const key = `${from}\u0000${to}`;
        edgeCounts.set(key, (edgeCounts.get(key) ?? 0) + 1);
      }
    }
  }

  const infoById = new Map(modules.map((m) => [m.id, m]));
  const ids = [...modules.map((m) => m.id), ...[...eventCounts.keys()].filter((id) => !infoById.has(id))];

  const nodes: ProcessNode[] = ids.map((id) => {
    const info = infoById.get(id) ?? null;
    const counts = stageCounts.get(id);
    let stage: TraceStage;
    let stageBasis: ProcessNode["stageBasis"];
    if (counts) {
      stage = (Object.entries(counts) as [TraceStage, number][]).sort((a, b) => b[1] - a[1])[0][0];
      stageBasis = "trace";
      stickyStage.set(id, stage);
    } else if (stickyStage.has(id)) {
      stage = stickyStage.get(id)!;
      stageBasis = "trace";
    } else ({ stage, basis: stageBasis } = guessStage(info));
    const latency = latencySum.get(id);
    return {
      id,
      info,
      label: info?.label ?? id,
      short: info?.label ?? id,
      echoOf: null,
      area: info?.area ?? id.split(".")[0],
      stage,
      stageBasis,
      activity: activityOf(id, info, eventCounts.get(id) ?? 0, latency ? latency[0] / latency[1] : null),
      selfLinks: selfLinks.get(id) ?? 0,
    };
  });

  const bare = (label: string): string => label.replace(/\s*\([^)]*\)\s*$/, "").replace(/:\s+/g, " · ");
  const bareCount = new Map<string, number>();
  for (const node of nodes) bareCount.set(bare(node.label), (bareCount.get(bare(node.label)) ?? 0) + 1);
  for (const node of nodes) {
    const short = bare(node.label);
    node.short = bareCount.get(short) === 1 && short.length > 0 ? short : node.label.replace(/\s*\(([^)]*)\)\s*$/, " · $1").replace(/:\s+/g, " · ");
  }

  for (const [key, echo] of echoes) {
    const main = nodes.find((n) => n.id === echo.module);
    if (!main) continue;
    nodes.push({
      ...main,
      id: key,
      echoOf: main.id,
      stage: echo.stage,
      stageBasis: "trace",
      activity: activityOf(key, null, echo.count, null),
      selfLinks: selfLinks.get(key) ?? 0,
    });
  }

  const edges: ProcessEdge[] = [...edgeCounts].map(([key, count]) => {
    const [from, to] = key.split("\u0000");
    return { from, to, count };
  });

  const deltas: number[] = [];
  for (const act of acts.slice(-300)) {
    const sense = nearestSense(act, getTraceEvent);
    if (!sense) continue;
    const delta = parseTime(act.t) - parseTime(sense.t);
    if (delta >= 0) deltas.push(delta);
  }

  const totals = traceTotals();
  const recent = totals.perSecond.slice(-5);
  const summary: ProcessSummary = {
    ready: modules.filter((m) => m.status === "ready").length,
    degraded: modules.filter((m) => m.status === "degraded").length,
    stub: modules.filter((m) => m.status === "stub").length,
    measured: modules.filter((m) => SOURCE_KINDS[m.source.kind].measured).length,
    synthetic: modules.filter((m) => !SOURCE_KINDS[m.source.kind].measured).length,
    eventsPerSecond: recent.reduce((a, b) => a + b, 0) / Math.max(1, recent.length),
    rate: totals.perSecond,
    buffered: totals.buffered,
    senseToActMs: median(deltas),
    senseToActSamples: deltas.length,
    actEvents: acts.length,
  };

  const signature = [
    nodes.map((n) => `${n.id}:${n.stage}:${n.short}`).join(","),
    edges
      .map((e) => `${e.from}>${e.to}`)
      .sort()
      .join(","),
  ].join("|");

  return { nodes, edges, summary, signature };
}

function sample(modules: ModuleInfo[]): void {
  const seen = new Set<string>();
  const push = (id: string, calls: number): void => {
    seen.add(id);
    const list = samples.get(id) ?? [];
    list.push({ calls, events: liveEvents.get(id) ?? 0 });
    if (list.length > WINDOW + 1) list.shift();
    samples.set(id, list);
  };
  for (const module of modules) push(module.id, module.stats.calls);
  for (const id of liveEvents.keys()) if (!seen.has(id)) push(id, 0);
}

let sampler: ReturnType<typeof setInterval> | undefined;

export function startSampler(): void {
  if (sampler !== undefined || typeof window === "undefined") return;
  listen();
  sampler = setInterval(() => sample(useEngine.getState().modules), SAMPLE_MS);
}

export function useProcessModel(): ProcessModel {
  const [model, setModel] = useState<ProcessModel>(() => computeModel(useEngine.getState().modules, getTraceBuffer()));
  useEffect(() => {
    startSampler();
    const run = (): void => setModel(computeModel(useEngine.getState().modules, getTraceBuffer()));
    run();
    const timer = setInterval(run, SAMPLE_MS);
    return () => clearInterval(timer);
  }, []);
  return model;
}
