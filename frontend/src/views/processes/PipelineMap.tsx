import type { TraceEvent } from "@hackathon418/shared";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useChartTokens } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { StageMark } from "@/primitives";
import { getTraceEvent, onTraceArrival } from "@/trace";
import { layoutMap, type EdgePath, type LaneStage, type MapLayout } from "./layout";
import { KIND_META, ModuleNode, STATUS_META } from "./ModuleNode";
import type { ProcessModel } from "./model";

const TRAVEL_MS = 850;
const FLASH_MS = 700;
const SAMPLES = 28;
const MAX_MARKS = 90;

const LANE_COPY: Record<LaneStage, { path: string; empty: string }> = {
  learn: { path: "feedback to preferences", empty: "No learning step in the trace yet. Tell the home you are too cold to see one." },
  plan: { path: "forecast, optimise, apply", empty: "No module has reported a planning step yet." },
};

type Mark = { key: string; start: number };

function edgeWidth(count: number): number {
  return 1.5 + Math.min(2.5, Math.log2(count + 1) * 0.42);
}

function Arrow({ arrow, className }: { arrow: NonNullable<EdgePath["arrow"]>; className?: string }) {
  return (
    <path
      d="M-7,-3.5 L0,0 L-7,3.5 Z"
      transform={`translate(${arrow.x.toFixed(1)},${arrow.y.toFixed(1)}) rotate(${((arrow.angle * 180) / Math.PI).toFixed(1)})`}
      className={className}
    />
  );
}

function Legend() {
  return (
    <div className="flex h-full flex-col justify-center gap-1.5 text-meta text-ink-2" data-tour="process-legend">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {(Object.keys(STATUS_META) as (keyof typeof STATUS_META)[]).map((key) => {
          const Icon = STATUS_META[key].icon;
          return (
            <span key={key} className="inline-flex items-center gap-1.5">
              <Icon className={cn("size-4", STATUS_META[key].className)} aria-hidden />
              {STATUS_META[key].label}
              {key === "stub" && <span aria-hidden className="hatch h-3.5 w-6 rounded-tag border border-dashed border-ink-3" />}
            </span>
          );
        })}
        <span className="h-3.5 w-px bg-line-strong" aria-hidden />
        {(Object.keys(KIND_META) as (keyof typeof KIND_META)[]).map((key) => {
          const Icon = KIND_META[key].icon;
          return (
            <span key={key} className="inline-flex items-center gap-1.5">
              <Icon className="size-4 text-ink-3" aria-hidden />
              {KIND_META[key].label}
            </span>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="inline-flex items-center gap-2">
          <svg aria-hidden width="34" height="8" viewBox="0 0 34 8">
            <path d="M0,4 L27,4" stroke="var(--ink-2)" strokeWidth="2.5" />
            <path d="M27,0.5 L34,4 L27,7.5 Z" fill="var(--ink-2)" />
          </svg>
          Cause seen in the trace, thicker when more often
        </span>
        <span className="inline-flex items-center gap-2">
          <svg aria-hidden width="34" height="8" viewBox="0 0 34 8">
            <path d="M0,4 L34,4" stroke="var(--ink-3)" strokeWidth="1.5" strokeDasharray="3 4" />
          </svg>
          Expected by stage, not seen yet
        </span>
        <span className="inline-flex items-center gap-2">
          <span aria-hidden className="size-2.5 rounded-full bg-ink" />
          An event crossing now
        </span>
      </div>
    </div>
  );
}

export function PipelineMap({
  model,
  selectedId,
  onSelect,
  className,
}: {
  model: ProcessModel;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  className?: string;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState<{ w: number; h: number; rem: number } | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const tokens = useChartTokens();

  useLayoutEffect(() => {
    const el = frame.current;
    if (!el) return;
    const measure = (): void => {
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      const w = Math.floor(el.clientWidth);
      const h = Math.floor(el.clientHeight);
      setSize((prev) => (prev && prev.w === w && prev.h === h && prev.rem === rem ? prev : { w, h, rem }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const latest = useRef(model);
  latest.current = model;
  const layout: MapLayout | null = useMemo(
    () => (size && size.w > 0 && size.h > 0 ? layoutMap(latest.current.nodes, latest.current.edges, size.w, size.h, size.rem) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [model.signature, size],
  );

  const nodeById = useMemo(() => new Map(model.nodes.map((n) => [n.id, n])), [model.nodes]);
  const counts = useMemo(() => new Map(model.edges.map((e) => [`${e.from}>${e.to}`, e.count])), [model.edges]);
  const focus = hovered ?? selectedId;
  const related = useMemo(() => {
    if (!focus) return null;
    const nodes = new Set<string>([focus]);
    const edges = new Set<string>();
    const walk = (from: "from" | "to", to: "from" | "to") => {
      const queue = [focus];
      const seen = new Set(queue);
      while (queue.length > 0) {
        const id = queue.pop()!;
        for (const e of model.edges) {
          if (e[from] !== id) continue;
          edges.add(`${e.from}>${e.to}`);
          nodes.add(e[to]);
          if (!seen.has(e[to])) {
            seen.add(e[to]);
            queue.push(e[to]);
          }
        }
      }
    };
    walk("to", "from");
    walk("from", "to");
    return { nodes, edges };
  }, [focus, model.edges]);

  const onArrow = (event: React.KeyboardEvent) => {
    const dir = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!dir || !layout || event.altKey || event.ctrlKey || event.metaKey) return;
    const active = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>("[data-module]")?.dataset.module;
    const from = layout.nodes.get(active ?? "") ?? (selectedId ? layout.nodes.get(selectedId) : undefined);
    if (!from) return;
    const cx = from.x + from.w / 2;
    const cy = from.y + from.h / 2;
    let best: { id: string; score: number } | null = null;
    for (const box of layout.nodes.values()) {
      if (box.id === from.id) continue;
      const dx = box.x + box.w / 2 - cx;
      const dy = box.y + box.h / 2 - cy;
      const along = dx * dir[0] + dy * dir[1];
      const across = Math.abs(dx * dir[1]) + Math.abs(dy * dir[0]);
      if (along < 4) continue;
      const score = along + across * 3;
      if (!best || score < best.score) best = { id: box.id, score };
    }
    if (!best) return;
    event.preventDefault();
    const next = [...(frame.current?.querySelectorAll<HTMLElement>("[data-module]") ?? [])].find((el) => el.dataset.module === best.id);
    next?.focus();
    if (selectedId) onSelect(nodeById.get(best.id)?.echoOf ?? best.id);
  };

  const samples = useRef(new Map<string, Float32Array>());
  const marks = useRef<Mark[]>([]);
  const lastMark = useRef(new Map<string, number>());
  const flashes = useRef(new Map<string, number>());
  const raf = useRef(0);
  const layoutRef = useRef(layout);
  layoutRef.current = layout;

  useLayoutEffect(() => {
    const map = new Map<string, Float32Array>();
    svg.current?.querySelectorAll<SVGPathElement>("path[data-edge]").forEach((path) => {
      const length = path.getTotalLength();
      const points = new Float32Array((SAMPLES + 1) * 2);
      for (let i = 0; i <= SAMPLES; i += 1) {
        const p = path.getPointAtLength((length * i) / SAMPLES);
        points[i * 2] = p.x;
        points[i * 2 + 1] = p.y;
      }
      map.set(path.dataset.edge!, points);
    });
    samples.current = map;
    marks.current = [];
  }, [layout]);

  const draw = useCallback(() => {
    raf.current = 0;
    const el = canvas.current;
    const current = layoutRef.current;
    if (!el || !current) return;
    const dpr = window.devicePixelRatio || 1;
    if (el.width !== Math.round(current.width * dpr) || el.height !== Math.round(current.height * dpr)) {
      el.width = Math.round(current.width * dpr);
      el.height = Math.round(current.height * dpr);
    }
    const ctx = el.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, current.width, current.height);
    const now = performance.now();
    const radius = Math.max(3.5, current.rem * 0.26);

    for (const [id, start] of flashes.current) {
      const t = (now - start) / FLASH_MS;
      const box = current.nodes.get(id);
      if (t >= 1 || !box) {
        flashes.current.delete(id);
        continue;
      }
      ctx.globalAlpha = 1 - t;
      ctx.strokeStyle = tokens.ink;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.roundRect(box.x + 1, box.y + 1, box.w - 2, box.h - 2, 5);
      ctx.stroke();
    }

    marks.current = marks.current.filter((mark) => now - mark.start < TRAVEL_MS);
    for (const mark of marks.current) {
      const points = samples.current.get(mark.key);
      const t = (now - mark.start) / TRAVEL_MS;
      if (!points || t < 0) continue;
      const eased = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
      for (let trail = 3; trail >= 0; trail -= 1) {
        const f = Math.max(0, eased - trail * 0.035) * SAMPLES;
        const i = Math.min(SAMPLES - 1, Math.floor(f));
        const k = f - i;
        const x = points[i * 2] + (points[i * 2 + 2] - points[i * 2]) * k;
        const y = points[i * 2 + 1] + (points[i * 2 + 3] - points[i * 2 + 1]) * k;
        ctx.globalAlpha = trail === 0 ? 1 : 0.28 - trail * 0.06;
        ctx.fillStyle = tokens.ink;
        ctx.beginPath();
        ctx.arc(x, y, trail === 0 ? radius : radius * 0.8, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    if (marks.current.length > 0 || flashes.current.size > 0) raf.current = requestAnimationFrame(draw);
  }, [tokens]);

  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const off = onTraceArrival((events: TraceEvent[]) => {
      const now = performance.now();
      for (const event of events) {
        flashes.current.set(event.module, now);
        if (still) continue;
        for (const causeId of event.causes ?? []) {
          const cause = getTraceEvent(causeId);
          if (!cause || cause.module === event.module) continue;
          const key = `${cause.module}>${event.module}`;
          if (!samples.current.has(key) || marks.current.length >= MAX_MARKS) continue;
          if (now - (lastMark.current.get(key) ?? 0) < 160) continue;
          lastMark.current.set(key, now);
          marks.current.push({ key, start: now });
        }
      }
      if (!raf.current) raf.current = requestAnimationFrame(draw);
    });
    return () => {
      off();
      cancelAnimationFrame(raf.current);
      raf.current = 0;
    };
  }, [draw]);

  return (
    <div
      ref={frame}
      data-tour="pipeline-map"
      className={cn("relative min-h-0 min-w-0 overflow-hidden", className)}
      onClick={(e) => {
        if (e.target === e.currentTarget) onSelect(null);
      }}
      onKeyDown={onArrow}
    >
      {layout && (
        <>
          <div className="absolute" style={{ left: layout.legend.x, top: layout.legend.y, width: layout.legend.w, height: layout.legend.h }}>
            <Legend />
          </div>

          {layout.lanes.map((lane) => (
            <div
              key={lane.stage}
              data-tour={`${lane.stage}-loop`}
              className="absolute flex items-center rounded-panel border border-line bg-ground"
              style={{ left: lane.x, top: lane.y, width: lane.w, height: lane.h }}
            >
              <div className="flex shrink-0 flex-col justify-center gap-0.5 pl-3" style={{ width: lane.captionW }} title={`${lane.stage === "learn" ? "Learn" : "Plan"} loop: ${LANE_COPY[lane.stage].path}`}>
                <span className="inline-flex items-center gap-1.5">
                  <StageMark stage={lane.stage} />
                  <span className="text-meta font-semibold text-ink">loop</span>
                </span>
              </div>
              <p className="min-w-0 truncate pr-3 text-meta text-ink-3">{lane.count === 0 ? LANE_COPY[lane.stage].empty : ""}</p>
            </div>
          ))}

          {layout.columns.map((column) => (
            <div
              key={column.stage}
              data-tour={`stage-${column.stage}`}
              className="absolute flex items-center gap-2 border-b border-line"
              style={{ left: column.x, top: layout.header.y, width: column.w, height: layout.header.h }}
            >
              <StageMark stage={column.stage} />
              <span className="readout text-meta text-ink-3">{column.count}</span>
            </div>
          ))}

          <svg ref={svg} aria-hidden className="pointer-events-none absolute inset-0" width={layout.width} height={layout.height}>
            {layout.edges
              .filter((edge) => edge.kind === "assumed")
              .map((edge) => (
                <g key={edge.key} className="text-ink-3 transition-opacity duration-[120ms] ease-instrument" style={{ opacity: related ? 0.2 : 0.6 }}>
                  <path d={edge.d} fill="none" stroke="currentColor" strokeWidth={1.25} strokeDasharray="2 4" />
                  {edge.arrow && <Arrow arrow={edge.arrow} className="fill-current" />}
                </g>
              ))}
            {layout.edges
              .filter((edge) => edge.kind === "observed")
              .map((edge) => {
                const active = related?.edges.has(edge.key) ?? false;
                return (
                  <g
                    key={edge.key}
                    data-edge-active={active || undefined}
                    className={cn("transition-[opacity,color] duration-[120ms] ease-instrument", active ? "text-ink" : "text-ink-3")}
                    style={{ opacity: related && !active ? 0.15 : 1 }}
                  >
                    <path
                      data-edge={edge.key}
                      d={edge.d}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={edgeWidth(counts.get(edge.key) ?? edge.count)}
                      strokeLinecap="round"
                    />
                    {edge.arrow && <Arrow arrow={edge.arrow} className="fill-current" />}
                  </g>
                );
              })}
          </svg>

          {[...layout.nodes.values()].map((box) => {
            const node = nodeById.get(box.id);
            if (!node) return null;
            return (
              <ModuleNode
                key={box.id}
                node={node}
                box={box}
                oneLine={box.h < layout.rem * 3.2}
                selected={(node.echoOf ?? box.id) === selectedId}
                dimmed={!!related && !related.nodes.has(node.echoOf ?? box.id) && !related.nodes.has(box.id)}
                onSelect={onSelect}
                onHover={setHovered}
              />
            );
          })}

          <canvas
            ref={canvas}
            aria-hidden
            className="pointer-events-none absolute inset-0"
            style={{ width: layout.width, height: layout.height }}
          />
        </>
      )}
    </div>
  );
}
