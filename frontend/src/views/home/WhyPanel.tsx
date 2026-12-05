import type { Room, RoomOutput, TraceChainResponse, TraceEvent } from "@hackathon418/shared";
import { useEffect, useMemo, useState } from "react";
import { engine, traceChain, useRoomOutputs, useTraceIndex } from "@/data";
import { CausalChain, Panel } from "@/primitives";
import { useOpenTrace } from "@/trace/navigation";

function traceOrder(id: string): number {
  const n = Number(id.replace(/\D+/g, ""));
  return Number.isFinite(n) ? n : 0;
}

function describe(output: RoomOutput): string {
  if (output.kind === "heating" && output.target !== undefined) return `${output.label} ${output.on ? "heating to" : "set back to"} ${output.target.toFixed(1)}°C`;
  if (output.on && output.level !== undefined && output.kind !== "alert") return `${output.label} on at ${Math.round(output.level * 100)}%`;
  return `${output.label} ${output.on ? "on" : "off"}`;
}

export function WhyPanel({ room }: { room: Room }) {
  const outputs = useRoomOutputs(room.id);
  const index = useTraceIndex();
  const openTrace = useOpenTrace();
  const latest = useMemo(() => {
    const acted = outputs.filter((o) => o.reasonTraceId);
    if (acted.length === 0) return null;
    return acted.reduce((best, o) => (traceOrder(o.reasonTraceId!) > traceOrder(best.reasonTraceId!) ? o : best));
  }, [outputs]);
  const traceId = latest?.reasonTraceId ?? null;
  const [fetched, setFetched] = useState<{ id: string; events: TraceEvent[] } | null>(null);

  useEffect(() => {
    if (!traceId) return;
    let alive = true;
    engine
      .get<TraceChainResponse>(`/trace/${encodeURIComponent(traceId)}/chain`)
      .then((response) => {
        if (alive) setFetched({ id: traceId, events: response.events });
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [traceId]);

  const events = useMemo(() => {
    if (!traceId) return [];
    if (fetched?.id === traceId && fetched.events.length > 0) return fetched.events;
    return traceChain(index, traceId);
  }, [traceId, fetched, index]);

  return (
    <Panel
      title="Why is it like this?"
      note={latest ? describe(latest) : undefined}
      className="h-full"
      bodyClassName="scroll-quiet overflow-y-auto px-2 pb-2"
      flush
    >
      <div data-tour="home-why" data-trace={traceId ?? ""}>
        {events.length > 0 ? (
          <CausalChain events={events.slice(0, 8)} onSelect={(event) => openTrace(event.id)} />
        ) : (
          <p className="px-2 py-1 text-label text-ink-2">
            {outputs.length === 0
              ? `Nothing in the ${room.name.toLowerCase()} can act yet. Add an output and a sensing method, then drag someone in.`
              : latest
                ? "The chain for this action is no longer in the trace log."
                : `The home has not switched anything in the ${room.name.toLowerCase()} yet. Drag someone in to give it a reason.`}
          </p>
        )}
      </div>
    </Panel>
  );
}
