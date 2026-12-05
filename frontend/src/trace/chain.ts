import type { TraceEvent } from "@hackathon418/shared";

export type ChainRole = "root" | "cause" | "effect";

export type ChainNode = {
  event: TraceEvent;
  role: ChainRole;
  depth: number;
  hidden: number;
};

export type ChainLink = { from: string; to: string };

export type Chain = {
  rootId: string;
  root: TraceEvent | null;
  nodes: ChainNode[];
  links: ChainLink[];
  missing: string[];
  reachesSense: boolean;
  truncated: boolean;
};

export type ChainOptions = { maxCauses?: number; maxEffects?: number; effectDepth?: number };

type Lookup = (id: string) => TraceEvent | undefined;
type EffectsOf = (id: string) => TraceEvent[];

const sameStep = (a: TraceEvent, b: TraceEvent): boolean => a.module === b.module && a.stage === b.stage;

function runLength(start: TraceEvent, next: (event: TraceEvent) => TraceEvent | undefined): number {
  let count = 0;
  let cursor: TraceEvent | undefined = next(start);
  const seen = new Set<string>([start.id]);
  while (cursor && !seen.has(cursor.id) && count < 500) {
    seen.add(cursor.id);
    count += 1;
    cursor = next(cursor);
  }
  return count;
}

export function buildEffectsIndex(events: TraceEvent[]): Map<string, TraceEvent[]> {
  const index = new Map<string, TraceEvent[]>();
  for (const event of events) {
    if (!event.causes) continue;
    for (const cause of event.causes) {
      const list = index.get(cause);
      if (list) list.push(event);
      else index.set(cause, [event]);
    }
  }
  return index;
}

export function buildChain(rootId: string, lookup: Lookup, effectsOf: EffectsOf, options: ChainOptions = {}): Chain {
  const { maxCauses = 24, maxEffects = 8, effectDepth = 3 } = options;
  const root = lookup(rootId) ?? null;
  const chain: Chain = { rootId, root, nodes: [], links: [], missing: [], reachesSense: false, truncated: false };
  if (!root) return chain;

  const causes = new Map<string, TraceEvent>();
  const terminal = new Set<string>();
  const parents = new Map<string, string[]>();
  let frontier: TraceEvent[] = [root];
  causes.set(root.id, root);
  while (frontier.length > 0) {
    const next: TraceEvent[] = [];
    for (const event of frontier) {
      if (terminal.has(event.id)) continue;
      const kept: string[] = [];
      for (const id of event.causes ?? []) {
        const cause = lookup(id);
        if (!cause) {
          chain.missing.push(id);
          continue;
        }
        if (!causes.has(cause.id)) {
          if (causes.size > maxCauses) {
            chain.truncated = true;
            continue;
          }
          causes.set(cause.id, cause);
          if (sameStep(cause, event)) terminal.add(cause.id);
          next.push(cause);
        }
        kept.push(cause.id);
      }
      parents.set(event.id, kept);
    }
    frontier = next;
  }

  const depth = new Map<string, number>();
  const visiting = new Set<string>();
  const measure = (id: string): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    let d = 0;
    for (const [child, list] of parents) if (list.includes(id)) d = Math.max(d, measure(child) + 1);
    visiting.delete(id);
    depth.set(id, d);
    return d;
  };
  depth.set(root.id, 0);

  for (const event of causes.values()) {
    const isRoot = event.id === root.id;
    const d = isRoot ? 0 : measure(event.id);
    const hidden = terminal.has(event.id)
      ? runLength(event, (e) => (e.causes ?? []).map(lookup).find((c): c is TraceEvent => !!c && sameStep(c, e)))
      : 0;
    chain.nodes.push({ event, role: isRoot ? "root" : "cause", depth: -d, hidden });
    if (event.stage === "sense") chain.reachesSense = true;
  }
  for (const [child, list] of parents) for (const cause of list) chain.links.push({ from: cause, to: child });

  const effects = new Map<string, number>();
  let wave: TraceEvent[] = [root];
  for (let d = 1; d <= effectDepth && wave.length > 0; d += 1) {
    const next: TraceEvent[] = [];
    for (const event of wave) {
      const selfRun = effectsOf(event.id).filter((effect) => sameStep(effect, event));
      for (const effect of effectsOf(event.id)) {
        if (causes.has(effect.id)) continue;
        if (!effects.has(effect.id)) {
          if (effects.size >= maxEffects) {
            chain.truncated = true;
            continue;
          }
          effects.set(effect.id, d);
          const stop = selfRun.includes(effect);
          const hidden = stop ? runLength(effect, (e) => effectsOf(e.id).find((c) => sameStep(c, e))) : 0;
          chain.nodes.push({ event: effect, role: "effect", depth: d, hidden });
          if (!stop) next.push(effect);
        }
        chain.links.push({ from: event.id, to: effect.id });
      }
    }
    wave = next;
  }
  return chain;
}

export function nearestSense(event: TraceEvent, lookup: Lookup, maxNodes = 40): TraceEvent | null {
  if (event.stage === "sense") return event;
  const seen = new Set<string>([event.id]);
  let frontier: TraceEvent[] = [event];
  let visited = 0;
  while (frontier.length > 0 && visited < maxNodes) {
    const next: TraceEvent[] = [];
    for (const current of frontier) {
      for (const id of current.causes ?? []) {
        if (seen.has(id)) continue;
        seen.add(id);
        const cause = lookup(id);
        if (!cause) continue;
        visited += 1;
        if (cause.stage === "sense") return cause;
        if (!sameStep(cause, current)) next.push(cause);
      }
    }
    frontier = next;
  }
  return null;
}

export type DataFact = { key: string; value: string };

function formatValue(value: unknown): string | null {
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return null;
    if (Number.isInteger(value)) return value.toLocaleString("en-GB");
    return Math.abs(value) >= 100 ? value.toFixed(0) : Math.abs(value) >= 1 ? value.toFixed(2) : value.toFixed(3);
  }
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return value.length > 28 ? `${value.slice(0, 27)}…` : value;
  return null;
}

export function dataFacts(data: Record<string, unknown> | undefined, limit = 4): DataFact[] {
  if (!data) return [];
  const facts: DataFact[] = [];
  const add = (key: string, value: unknown): void => {
    const text = formatValue(value);
    if (text !== null && text !== "") facts.push({ key, value: text });
  };
  for (const [key, value] of Object.entries(data)) {
    if (value === null || value === undefined) continue;
    if (Array.isArray(value)) {
      const scalars = value.filter((v) => typeof v === "string" || typeof v === "number");
      if (scalars.length > 0 && scalars.length === value.length && value.length <= 4) add(key, scalars.join(", "));
      else if (value.length > 0) add(key, `${value.length} items`);
    } else if (typeof value === "object") {
      for (const [inner, v] of Object.entries(value as Record<string, unknown>)) add(`${key}.${inner}`, v);
    } else add(key, value);
  }
  return facts.slice(0, limit);
}
