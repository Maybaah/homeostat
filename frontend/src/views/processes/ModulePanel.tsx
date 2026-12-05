import type { TraceEvent } from "@hackathon418/shared";
import { ArrowLeft, ArrowRight, X } from "lucide-react";
import { useMemo } from "react";
import { Button } from "@/components/ui/button";
import { STAGE_LABEL } from "@/design/tokens";
import { formatCount, formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ModelCard, SourceBadge, TraceItem } from "@/primitives";
import { useTraceBuffer } from "@/trace";
import { ActivityBars, formatRate } from "./ModuleNode";
import type { ProcessModel, ProcessNode } from "./model";

function Section({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-line px-4 py-3">
      <h3 className="flex items-baseline gap-2 text-label font-semibold text-ink">
        {title}
        {note && <span className="text-meta font-normal text-ink-3">{note}</span>}
      </h3>
      <div className="mt-2">{children}</div>
    </section>
  );
}

function percentile(sorted: number[], p: number): number {
  return sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
}

function Neighbours({
  direction,
  items,
  onSelect,
}: {
  direction: "from" | "to";
  items: { node: ProcessNode | undefined; id: string; count: number }[];
  onSelect: (id: string) => void;
}) {
  const Icon = direction === "from" ? ArrowLeft : ArrowRight;
  return (
    <div className="min-w-0 flex-1">
      <p className="flex items-center gap-1.5 text-meta text-ink-3">
        <Icon className="size-3.5" aria-hidden />
        {direction === "from" ? "Fed by" : "Feeds"}
      </p>
      {items.length === 0 ? (
        <p className="mt-1 text-meta text-ink-3">No link seen in the trace yet.</p>
      ) : (
        <ul className="mt-1 flex flex-col gap-1">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onSelect(item.id)}
                className="flex w-full items-center gap-2 rounded-control border border-line-strong px-3 py-1 text-left text-meta text-ink hover:bg-hover"
              >
                <span className="min-w-0 flex-1 truncate">{item.node?.label ?? item.id}</span>
                <span className="readout shrink-0 text-ink-3">{formatCount(item.count)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ModulePanel({
  node,
  model,
  side,
  onClose,
  onSelectModule,
  onOpenTrace,
}: {
  node: ProcessNode;
  model: ProcessModel;
  side: "left" | "right";
  onClose: () => void;
  onSelectModule: (id: string) => void;
  onOpenTrace: (event: TraceEvent) => void;
}) {
  const buffer = useTraceBuffer();
  const events = useMemo(() => buffer.filter((event) => event.module === node.id), [buffer, node.id]);
  const latest = useMemo(() => events.slice(-6).reverse(), [events]);
  const latency = useMemo(() => {
    const values = events.map((e) => e.latencyMs).filter((v): v is number => v !== undefined).sort((a, b) => a - b);
    return values.length > 0 ? { p50: percentile(values, 0.5), p95: percentile(values, 0.95), n: values.length } : null;
  }, [events]);
  const byId = useMemo(() => new Map(model.nodes.map((n) => [n.id, n])), [model.nodes]);
  const upstream = model.edges.filter((e) => e.to === node.id).sort((a, b) => b.count - a.count).map((e) => ({ id: e.from, node: byId.get(e.from), count: e.count }));
  const downstream = model.edges.filter((e) => e.from === node.id).sort((a, b) => b.count - a.count).map((e) => ({ id: e.to, node: byId.get(e.to), count: e.count }));
  const { activity } = node;
  const stageWhy =
    node.stageBasis === "trace" ? "from its trace events" : node.stageBasis === "description" ? "from its description, no trace event yet" : "from its kind, no trace event yet";

  return (
    <aside
      data-tour="module-panel"
      aria-label={`Module ${node.label}`}
      className={cn(
        "scroll-quiet absolute inset-y-0 z-20 flex w-[27rem] max-w-[92%] flex-col overflow-y-auto rounded-panel border border-line-strong bg-well shadow-float",
        side === "right" ? "right-0" : "left-0",
      )}
    >
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line bg-well px-4 py-2">
        <p className="min-w-0 flex-1 truncate text-meta text-ink-3">
          Stage <span className="font-semibold text-ink">{STAGE_LABEL[node.stage]}</span>, {stageWhy}
        </p>
        <Button variant="quiet" size="icon-sm" aria-label="Close module panel" onClick={onClose}>
          <X />
        </Button>
      </div>

      {node.info ? (
        <ModelCard module={node.info} className="shrink-0 rounded-none border-0" />
      ) : (
        <div className="px-4 py-3">
          <h3 className="text-title font-semibold text-ink">{node.id}</h3>
          <p className="mt-1 text-label text-ink-2">This name appears in the trace but no module with this id is registered in /engine/modules.</p>
        </div>
      )}

      {node.info?.card?.artifact && (
        <Section title="Artifact">
          <p className="readout text-meta break-all text-ink-2">{node.info.card.artifact}</p>
        </Section>
      )}

      <Section title="Activity" note={activity.basis === "calls" ? "timed calls, last minute" : "trace events, last minute"}>
        <div className="flex items-center gap-4">
          <ActivityBars values={activity.spark} className="h-6" />
          <p className="readout text-readout-sm text-ink">
            {formatRate(activity.perMinute)}
            <span className="ml-1 font-sans text-meta text-ink-3">per minute</span>
          </p>
          <p className="ml-auto text-right text-meta text-ink-3">
            <span className="readout text-ink-2">{formatCount(activity.events)}</span> events in the buffer
          </p>
        </div>
        <dl className="mt-2 grid grid-cols-3 gap-3 text-meta text-ink-3">
          <div>
            <dt>Mean latency</dt>
            <dd className="readout text-label text-ink">{activity.latencyMs !== null && activity.latencyMs > 0 ? formatLatency(activity.latencyMs) : "not timed"}</dd>
          </div>
          <div>
            <dt>Median per event</dt>
            <dd className="readout text-label text-ink">{latency ? formatLatency(latency.p50) : "not reported"}</dd>
          </div>
          <div>
            <dt>95th percentile</dt>
            <dd className="readout text-label text-ink">{latency ? formatLatency(latency.p95) : "not reported"}</dd>
          </div>
        </dl>
        {node.info && (
          <div className="mt-2">
            <SourceBadge source={{ kind: "browser", name: "Engine registry and trace", note: "Counted in this tab from /engine/modules and the trace stream" }} size="tag" />
          </div>
        )}
      </Section>

      <Section title="Connections" note="cause links counted in the trace buffer">
        <div className="flex gap-4">
          <Neighbours direction="from" items={upstream} onSelect={onSelectModule} />
          <Neighbours direction="to" items={downstream} onSelect={onSelectModule} />
        </div>
        {node.selfLinks > 0 && (
          <p className="mt-2 text-meta text-ink-3">
            Also cites its own previous output <span className="readout text-ink-2">{formatCount(node.selfLinks)}</span> times (state carried forward).
          </p>
        )}
      </Section>

      <Section title="Latest trace events" note={latest.length > 0 ? "select one to see its causes" : undefined}>
        {latest.length === 0 ? (
          <p className="text-meta text-ink-3">Nothing from this module in the trace buffer yet. It reports when it changes a belief, a decision or an output.</p>
        ) : (
          <div className="-mx-3 flex flex-col">
            {latest.map((event) => (
              <TraceItem key={event.id} event={event} dense onSelect={onOpenTrace} className="border-b border-line-soft last:border-b-0" />
            ))}
          </div>
        )}
      </Section>
    </aside>
  );
}
