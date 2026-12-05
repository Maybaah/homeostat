import type { TraceEvent } from "@hackathon418/shared";
import { useEffect, useMemo } from "react";
import { fetchTraceChain, getTraceEvent, useTraceBuffer } from "./buffer";
import { buildChain, buildEffectsIndex, type Chain, type ChainOptions } from "./chain";

const NONE: TraceEvent[] = [];
const effectsCache = new WeakMap<TraceEvent[], Map<string, TraceEvent[]>>();

export function effectsIndexFor(events: TraceEvent[]): Map<string, TraceEvent[]> {
  let index = effectsCache.get(events);
  if (!index) {
    index = buildEffectsIndex(events);
    effectsCache.set(events, index);
  }
  return index;
}

export function useCausalChain(traceId: string | null | undefined, options: ChainOptions = {}): Chain | null {
  const events = useTraceBuffer();
  const { maxCauses, maxEffects, effectDepth } = options;
  const chain = useMemo(() => {
    if (!traceId) return null;
    const effects = effectsIndexFor(events);
    return buildChain(traceId, getTraceEvent, (id) => effects.get(id) ?? NONE, { maxCauses, maxEffects, effectDepth });
  }, [traceId, events, maxCauses, maxEffects, effectDepth]);

  const incomplete = !!chain && (!chain.root || chain.missing.length > 0);
  useEffect(() => {
    if (traceId && incomplete) void fetchTraceChain(traceId);
  }, [traceId, incomplete]);

  return chain;
}
