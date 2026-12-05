import type { TraceEvent } from "@hackathon418/shared";
import { useEffect, useMemo, useRef } from "react";
import { formatClock, formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge, StageMark } from "@/primitives";
import { dataFacts, type Chain, type ChainNode } from "./chain";
import { useOpenTrace } from "./navigation";
import { useCausalChain } from "./useCausalChain";

export type CausalChainProps = {
  traceId: string | null | undefined;
  selectedId?: string | null;
  onSelect?: (event: TraceEvent) => void;
  density?: "full" | "compact";
  effects?: boolean;
  className?: string;
};

const SIZE = {
  full: { w: 15.5, h: 7.5, gapX: 2.75, gapY: 0.75, head: 1.75 },
  compact: { w: 12.5, h: 4.75, gapX: 2, gapY: 0.5, head: 1.5 },
} as const;

type Placed = { node: ChainNode; x: number; y: number };

function place(chain: Chain, density: "full" | "compact"): { placed: Placed[]; width: number; height: number; columns: { depth: number; x: number }[] } {
  const size = SIZE[density];
  const byDepth = new Map<number, ChainNode[]>();
  for (const node of chain.nodes) {
    const list = byDepth.get(node.depth);
    if (list) list.push(node);
    else byDepth.set(node.depth, [node]);
  }
  const depths = [...byDepth.keys()].sort((a, b) => a - b);
  const tallest = Math.max(1, ...[...byDepth.values()].map((list) => list.length));
  const height = size.head + tallest * size.h + (tallest - 1) * size.gapY;
  const placed: Placed[] = [];
  const columns: { depth: number; x: number }[] = [];
  depths.forEach((depth, column) => {
    const list = byDepth.get(depth)!.sort((a, b) => a.event.t.localeCompare(b.event.t));
    const x = column * (size.w + size.gapX);
    const own = list.length * size.h + (list.length - 1) * size.gapY;
    const top = size.head + (height - size.head - own) / 2;
    columns.push({ depth, x });
    list.forEach((node, row) => placed.push({ node, x, y: top + row * (size.h + size.gapY) }));
  });
  const width = Math.max(size.w, depths.length * size.w + (depths.length - 1) * size.gapX);
  return { placed, width, height, columns };
}

function StepCard({
  node,
  density,
  selected,
  onSelect,
}: {
  node: ChainNode;
  density: "full" | "compact";
  selected: boolean;
  onSelect: (event: TraceEvent) => void;
}) {
  const { event, role, hidden } = node;
  const compact = density === "compact";
  const facts = useMemo(() => dataFacts(event.data, compact ? 2 : 3), [event.data, compact]);
  const where = [event.room, event.person].filter(Boolean).join(" · ");
  return (
    <button
      type="button"
      aria-pressed={selected}
      data-trace-id={event.id}
      data-role={role}
      onClick={() => onSelect(event)}
      className={cn(
        "flex size-full min-w-0 flex-col gap-1 rounded-panel border px-3 py-2 text-left transition-colors duration-100 hover:bg-hover",
        role === "root" ? "border-2 border-ink bg-raised" : selected ? "border-ink-2 bg-raised" : "border-line bg-well",
        hidden > 0 && "border-dashed",
      )}
    >
      <span className="flex w-full items-center gap-2">
        <StageMark stage={event.stage} />
        <span className="readout min-w-0 flex-1 truncate text-meta text-ink-3">{formatClock(event.t)}</span>
        {event.latencyMs !== undefined && <span className="readout shrink-0 text-meta text-ink-2">{formatLatency(event.latencyMs)}</span>}
        <SourceBadge source={event.source} size="dot" />
      </span>
      <span className={cn("w-full text-label leading-snug font-medium text-ink", compact ? "truncate" : "line-clamp-2")}>{event.title}</span>
      <span className="readout w-full truncate text-meta text-ink-2">
        {event.module}
        {where && <span className="font-sans text-ink-3"> · {where}</span>}
      </span>
      {!compact && (
        <span className="mt-auto w-full truncate text-meta text-ink-3">
          {hidden > 0
            ? `${hidden} ${role === "effect" ? "later" : "earlier"} ${hidden === 1 ? "update" : "updates"} of the same state not shown`
            : facts.map((fact) => (
                <span key={fact.key} className="mr-3">
                  {fact.key} <span className="readout text-ink">{fact.value}</span>
                </span>
              ))}
        </span>
      )}
    </button>
  );
}

export function CausalChain({ traceId, selectedId, onSelect, density = "full", effects = true, className }: CausalChainProps) {
  const chain = useCausalChain(traceId, effects ? undefined : { maxEffects: 0 });
  const openTrace = useOpenTrace();
  const select = onSelect ?? ((event: TraceEvent) => openTrace(event.id));
  const scroller = useRef<HTMLDivElement>(null);
  const layout = useMemo(() => (chain?.root ? place(chain, density) : null), [chain, density]);
  const size = SIZE[density];
  const rootX = layout?.placed.find((p) => p.node.role === "root")?.x ?? 0;
  const columnCount = layout?.columns.length ?? 0;

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    el.scrollLeft = Math.max(0, (rootX + size.w / 2) * rem - el.clientWidth / 2);
  }, [traceId, rootX, columnCount, size.w]);

  if (!traceId) {
    return <p className={cn("text-label text-ink-3", className)}>Select an event to see what caused it.</p>;
  }
  if (!chain?.root || !layout) {
    return <p className={cn("text-label text-ink-3", className)}>Looking for event {traceId}. It may have left the trace buffer.</p>;
  }

  const at = new Map(layout.placed.map((p) => [p.node.event.id, p]));
  const firstCause = layout.columns.find((c) => c.depth < 0);
  const firstEffect = layout.columns.find((c) => c.depth > 0);

  return (
    <div
      ref={scroller}
      data-tour="causal-chain"
      data-trace-root={chain.rootId}
      className={cn("scroll-quiet min-h-0 overflow-auto", className)}
    >
      <div className="relative" style={{ width: `${layout.width}rem`, height: `${layout.height}rem` }}>
        <svg
          aria-hidden
          className="absolute inset-0 size-full text-ink-3"
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          preserveAspectRatio="none"
        >
          {chain.links.map((link) => {
            const from = at.get(link.from);
            const to = at.get(link.to);
            if (!from || !to) return null;
            const x1 = from.x + size.w;
            const y1 = from.y + size.h / 2;
            const x2 = to.x;
            const y2 = to.y + size.h / 2;
            const bend = Math.max(0.8, (x2 - x1) / 2);
            return (
              <g key={`${link.from}>${link.to}`}>
                <path
                  d={`M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2 - 0.35},${y2}`}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  vectorEffect="non-scaling-stroke"
                />
                <path d={`M${x2 - 0.5},${y2 - 0.3} L${x2},${y2} L${x2 - 0.5},${y2 + 0.3} Z`} fill="currentColor" />
              </g>
            );
          })}
        </svg>
        {firstCause && (
          <span className="absolute top-0 text-meta font-semibold text-ink-2" style={{ left: `${firstCause.x}rem` }}>
            {chain.reachesSense ? "From the raw signal" : "Because"}
          </span>
        )}
        <span className="absolute top-0 text-meta font-semibold text-ink" style={{ left: `${rootX}rem` }}>
          This event
        </span>
        {firstEffect && (
          <span className="absolute top-0 text-meta font-semibold text-ink-2" style={{ left: `${firstEffect.x}rem` }}>
            Which led to
          </span>
        )}
        {layout.placed.map(({ node, x, y }) => (
          <div
            key={node.event.id}
            className="absolute"
            style={{ left: `${x}rem`, top: `${y}rem`, width: `${size.w}rem`, height: `${size.h}rem` }}
          >
            <StepCard node={node} density={density} selected={node.event.id === selectedId} onSelect={select} />
          </div>
        ))}
      </div>
    </div>
  );
}
