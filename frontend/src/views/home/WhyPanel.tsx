import type { Room, RoomOutput, TraceChainResponse, TraceEvent } from "@hackathon418/shared";
import { ChevronRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { engine, traceChain, useRoomOutputs, useTraceIndex } from "@/data";
import { STAGES } from "@/design/tokens";
import { formatClock, parseTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge, StageMark } from "@/primitives";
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

  const steps = useMemo(
    () => [...events].sort((x, y) => STAGES.indexOf(x.stage) - STAGES.indexOf(y.stage) || parseTime(x.t) - parseTime(y.t)).slice(-4),
    [events],
  );

  return (
    <section className="flex min-w-0 flex-col rounded-panel border border-line bg-well px-4 pt-3 pb-3" data-tour="home-why" data-trace={traceId ?? ""}>
      <header className="flex items-baseline gap-3">
        <h2 className="shrink-0 text-title font-semibold text-ink">Why is it like this?</h2>
        <p className="min-w-0 flex-1 truncate text-label text-ink-2">{latest ? `${describe(latest)}, traced back to its causes` : ""}</p>
      </header>
      {steps.length > 0 ? (
        <ol className="mt-2 flex min-w-0 items-stretch">
          {steps.map((event, i) => (
            <li key={event.id} className="flex min-w-0 flex-1 items-stretch">
              {i > 0 && (
                <span className="flex w-7 shrink-0 items-center justify-center text-ink-3" aria-label="so">
                  <ChevronRight className="size-5" />
                </span>
              )}
              <button
                type="button"
                onClick={() => openTrace(event.id)}
                title={[event.title, event.detail].filter(Boolean).join(". ")}
                className={cn(
                  "flex min-w-0 flex-1 flex-col gap-1 rounded-panel border px-2.5 py-2 text-left hover:bg-hover",
                  i === steps.length - 1 ? "border-ink" : "border-line-strong",
                )}
              >
                <span className="flex items-center justify-between gap-2">
                  <StageMark stage={event.stage} />
                  <SourceBadge source={event.source} size="dot" />
                </span>
                <span className="line-clamp-3 text-label leading-tight text-ink">{event.title}</span>
                <span className="readout truncate text-meta text-ink-3">
                  {formatClock(event.t)} {event.module.split(".")[0]}
                </span>
              </button>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-2 text-label text-ink-2">
          {outputs.length === 0
            ? `Nothing in the ${room.name.toLowerCase()} can act yet. Add an output and a sensing method, then drag someone in.`
            : latest
              ? "The chain for this action is no longer in the trace log."
              : `The home has not switched anything in the ${room.name.toLowerCase()} yet. Drag someone in to give it a reason.`}
        </p>
      )}
    </section>
  );
}
