import type { TraceEvent } from "@hackathon418/shared";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { engine } from "@/data";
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
  fit?: boolean;
  effects?: boolean;
  className?: string;
};

type Size = { w: number; h: number; gapX: number; gapY: number; head: number; compact: boolean };

const SIZE: Record<"full" | "compact", Size> = {
  full: { w: 14, h: 7.75, gapX: 2, gapY: 0.625, head: 1.75, compact: false },
  compact: { w: 12.5, h: 4.75, gapX: 1.75, gapY: 0.5, head: 1.75, compact: true },
};

type Placed = { node: ChainNode; x: number; y: number };
type Columns = { depths: number[]; byDepth: Map<number, ChainNode[]>; tallest: number };

function columnsOf(chain: Chain): Columns {
  const byDepth = new Map<number, ChainNode[]>();
  for (const node of chain.nodes) {
    const list = byDepth.get(node.depth);
    if (list) list.push(node);
    else byDepth.set(node.depth, [node]);
  }
  for (const list of byDepth.values()) list.sort((a, b) => a.event.t.localeCompare(b.event.t));
  return { depths: [...byDepth.keys()].sort((a, b) => a - b), byDepth, tallest: Math.max(1, ...[...byDepth.values()].map((l) => l.length)) };
}

function place(columns: Columns, size: Size): { placed: Placed[]; width: number; height: number; xs: { depth: number; x: number }[] } {
  const height = size.head + columns.tallest * size.h + (columns.tallest - 1) * size.gapY;
  const placed: Placed[] = [];
  const xs: { depth: number; x: number }[] = [];
  columns.depths.forEach((depth, column) => {
    const list = columns.byDepth.get(depth)!;
    const x = column * (size.w + size.gapX);
    const own = list.length * size.h + (list.length - 1) * size.gapY;
    const top = size.head + (height - size.head - own) / 2;
    xs.push({ depth, x });
    list.forEach((node, row) => placed.push({ node, x, y: top + row * (size.h + size.gapY) }));
  });
  const n = columns.depths.length;
  return { placed, width: Math.max(size.w, n * size.w + (n - 1) * size.gapX), height, xs };
}

function StepCard({
  node,
  compact,
  selected,
  onSelect,
}: {
  node: ChainNode;
  compact: boolean;
  selected: boolean;
  onSelect: (event: TraceEvent) => void;
}) {
  const { event, role, hidden } = node;
  const facts = useMemo(() => dataFacts(event.data, 3), [event.data]);
  const where = [event.room, event.person].filter(Boolean).join(" · ");
  const skipped = hidden > 0 ? `${hidden} ${role === "effect" ? "later" : "earlier"} ${hidden === 1 ? "update" : "updates"} not shown` : null;
  return (
    <button
      type="button"
      aria-pressed={selected}
      data-trace-id={event.id}
      data-role={role}
      title={event.title}
      onClick={() => onSelect(event)}
      className={cn(
        "flex size-full min-w-0 flex-col gap-0.5 rounded-panel border px-2.5 py-1.5 text-left transition-colors duration-100 hover:bg-hover",
        role === "root" ? "border-2 border-ink bg-raised" : selected ? "border-ink-2 bg-raised" : "border-line-strong bg-well",
        hidden > 0 && role !== "root" && "border-dashed",
      )}
    >
      <span className="flex w-full items-center gap-2">
        <StageMark stage={event.stage} />
        <span className="readout shrink-0 text-meta text-ink-3">{formatClock(event.t)}</span>
        {event.latencyMs !== undefined && <span className="readout ml-auto min-w-0 truncate text-meta text-ink-2">{formatLatency(event.latencyMs)}</span>}
      </span>
      <span className={cn("w-full text-label leading-[1.2] font-medium text-ink", compact ? "truncate" : "line-clamp-2")}>{event.title}</span>
      <span className="mt-auto flex w-full min-w-0 items-center gap-1.5">
        <span className="readout min-w-0 flex-1 truncate text-meta text-ink-2">
          {event.module}
          {where && <span className="font-sans text-ink-3"> · {where}</span>}
          {compact && skipped && <span className="font-sans text-ink-3"> · {skipped}</span>}
        </span>
        <SourceBadge source={event.source} size="dot" className="h-[1.125rem] w-[1.125rem] [&_svg]:size-3" />
      </span>
      {!compact && (
        <span className="w-full truncate text-meta text-ink-3">
          {skipped ??
            facts.map((fact) => (
              <span key={fact.key} className="mr-2.5">
                {fact.key} <span className="readout text-ink">{fact.value}</span>
              </span>
            ))}
        </span>
      )}
    </button>
  );
}

export function CausalChain({ traceId, selectedId, onSelect, density = "full", fit = false, effects = true, className }: CausalChainProps) {
  const chain = useCausalChain(traceId, effects ? undefined : { maxEffects: 0 });
  const openTrace = useOpenTrace();
  const select = onSelect ?? ((event: TraceEvent) => openTrace(event.id));
  const scroller = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState<{ w: number; h: number } | null>(null);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const measure = (): void => {
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      const style = getComputedStyle(el);
      const w = (el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)) / rem;
      const h = (el.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)) / rem;
      setBox((prev) => (prev && Math.abs(prev.w - w) < 0.05 && Math.abs(prev.h - h) < 0.05 ? prev : { w, h }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [!!chain?.root]);

  const columns = useMemo(() => (chain?.root ? columnsOf(chain) : null), [chain]);
  const size = useMemo<Size>(() => {
    const base = SIZE[density];
    if (!fit || !columns || !box) return base;
    const n = Math.min(6, columns.depths.length);
    const w = Math.min(17, Math.max(11.5, (box.w - (n - 1) * base.gapX - 0.25) / n));
    const fullHeight = base.head + columns.tallest * SIZE.full.h + (columns.tallest - 1) * base.gapY;
    return fullHeight > box.h + 0.25 && columns.tallest > 1 ? { ...SIZE.compact, w } : { ...base, w };
  }, [density, fit, columns, box]);
  const layout = useMemo(() => (columns ? place(columns, size) : null), [columns, size]);
  const root = layout?.placed.find((p) => p.node.role === "root");
  const rootX = root?.x ?? 0;
  const rootY = root?.y ?? 0;

  useEffect(() => {
    const el = scroller.current;
    if (!el || !layout) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const step = (size.w + size.gapX) * rem;
    const overflow = (rootX + size.w) * rem - el.clientWidth;
    el.scrollLeft = overflow <= 0 ? 0 : Math.ceil(overflow / step) * step;
    el.scrollTop = Math.max(0, (rootY + size.h / 2) * rem - el.clientHeight / 2);
  }, [traceId, rootX, rootY, layout, size]);

  const recorded = engine.kind() === "replay";

  if (!traceId) {
    return <p className={cn("text-label text-ink-3", className)}>Select an event to see what caused it.</p>;
  }
  if (!chain?.root || !layout) {
    return (
      <p className={cn("text-label text-ink-3", className)}>
        {recorded ? `Event ${traceId} is not in the recording, which keeps a sample of the trace.` : `Looking for event ${traceId}. It may have left the trace buffer.`}
      </p>
    );
  }

  const at = new Map(layout.placed.map((p) => [p.node.event.id, p]));
  const firstCause = layout.xs.find((c) => c.depth < 0);
  const firstEffect = layout.xs.find((c) => c.depth > 0);
  const order = [...new Set(layout.placed.map((p) => p.x))].sort((a, b) => a - b);
  const stepDelay = (x: number) => `${Math.max(0, order.indexOf(x)) * 60}ms`;

  return (
    <div
      ref={scroller}
      data-tour="causal-chain"
      data-trace-root={chain.rootId}
      onWheel={(e) => {
        const el = e.currentTarget;
        if (el.scrollHeight <= el.clientHeight + 1 && Math.abs(e.deltaY) > Math.abs(e.deltaX)) el.scrollLeft += e.deltaY;
      }}
      className={cn("scroll-quiet min-h-0 overflow-auto", className)}
    >
      <div key={chain.rootId} className="relative" style={{ width: `${layout.width}rem`, height: `${layout.height}rem` }}>
        <svg aria-hidden className="absolute inset-0 size-full text-ink-3" viewBox={`0 0 ${layout.width} ${layout.height}`} preserveAspectRatio="none">
          {chain.links.map((link) => {
            const from = at.get(link.from);
            const to = at.get(link.to);
            if (!from || !to) return null;
            const x1 = from.x + size.w;
            const y1 = from.y + size.h / 2;
            const x2 = to.x;
            const y2 = to.y + size.h / 2;
            const bend = Math.max(0.6, (x2 - x1) / 2);
            return (
              <g key={`${link.from}>${link.to}`} className="fade-enter" style={{ animationDelay: stepDelay(to.x) }}>
                <path
                  d={`M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2 - 0.35},${y2}`}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  vectorEffect="non-scaling-stroke"
                />
                <path d={`M${x2 - 0.45},${y2 - 0.28} L${x2},${y2} L${x2 - 0.45},${y2 + 0.28} Z`} fill="currentColor" />
              </g>
            );
          })}
        </svg>
        <div className="sticky top-0 z-10 bg-well" style={{ height: `${size.head - 0.25}rem` }}>
          {firstCause && (
            <span className="absolute top-0 text-meta font-semibold whitespace-nowrap text-ink-2" style={{ left: `${firstCause.x}rem` }}>
              {chain.reachesSense ? "From the raw signal" : "Because"}
              {recorded && chain.missing.length > 0 && <span className="font-normal text-ink-3"> · earlier causes are not in the recording</span>}
            </span>
          )}
          <span className="absolute top-0 text-meta font-semibold whitespace-nowrap text-ink" style={{ left: `${rootX}rem` }}>
            This event
          </span>
          {firstEffect && (
            <span className="absolute top-0 text-meta font-semibold whitespace-nowrap text-ink-2" style={{ left: `${firstEffect.x}rem` }}>
              Which led to
            </span>
          )}
        </div>
        {layout.placed.map(({ node, x, y }) => (
          <div
            key={node.event.id}
            data-chain-step={order.indexOf(x)}
            className="view-enter absolute"
            style={{ left: `${x}rem`, top: `${y}rem`, width: `${size.w}rem`, height: `${size.h}rem`, animationDelay: stepDelay(x) }}
          >
            <StepCard node={node} compact={size.compact} selected={node.event.id === selectedId} onSelect={select} />
          </div>
        ))}
      </div>
    </div>
  );
}
