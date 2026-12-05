import type { ModuleKind, ModuleStatus, SensingMethod } from "@hackathon418/shared";
import { Brain, Cable, CircleCheck, CircleDashed, CircleHelp, Dices, Sigma, TriangleAlert, type LucideIcon } from "lucide-react";
import { memo } from "react";
import { DOMAINS, METHOD_DOMAIN } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { SourceBadge } from "@/primitives";
import type { NodeBox } from "./layout";
import type { ProcessNode } from "./model";

export const STATUS_META: Record<ModuleStatus, { label: string; icon: LucideIcon; className: string }> = {
  ready: { label: "Ready", icon: CircleCheck, className: "text-good" },
  degraded: { label: "Degraded", icon: TriangleAlert, className: "text-warn" },
  stub: { label: "Stub", icon: CircleDashed, className: "text-ink-2" },
};

export const KIND_META: Record<ModuleKind, { label: string; icon: LucideIcon }> = {
  model: { label: "Model", icon: Brain },
  algorithm: { label: "Algorithm", icon: Sigma },
  simulator: { label: "Simulator", icon: Dices },
  io: { label: "Input and output", icon: Cable },
};

export function formatRate(perMinute: number): string {
  if (perMinute >= 1000) return `${(perMinute / 1000).toFixed(1)}k`;
  if (perMinute >= 10) return Math.round(perMinute).toString();
  return perMinute.toFixed(perMinute > 0 ? 1 : 0);
}

export function compactLatency(ms: number): string {
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  if (ms >= 10) return `${Math.round(ms)}ms`;
  return `${ms.toFixed(1)}ms`;
}

export function ActivityBars({ values, className, width = "1.5rem" }: { values: number[]; className?: string; width?: string }) {
  const max = Math.max(1, ...values);
  const w = 3;
  const gap = 1.5;
  const h = 14;
  return (
    <svg aria-hidden viewBox={`0 0 ${values.length * (w + gap) - gap} ${h}`} className={cn("h-3.5 shrink-0", className)} style={{ width }} preserveAspectRatio="none">
      {values.map((v, i) => {
        const bar = v > 0 ? Math.max(2, (v / max) * h) : 1;
        return <rect key={i} x={i * (w + gap)} y={h - bar} width={w} height={bar} fill={v > 0 ? "var(--ink-2)" : "var(--line-strong)"} />;
      })}
    </svg>
  );
}

export function domainVar(area: string): string | null {
  const domain = METHOD_DOMAIN[area as SensingMethod];
  return domain ? `var(${DOMAINS[domain].cssVar})` : null;
}

type Props = {
  node: ProcessNode;
  box: NodeBox;
  dense: boolean;
  selected: boolean;
  dimmed: boolean;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
};

export const ModuleNode = memo(function ModuleNode({ node, box, dense, selected, dimmed, onSelect, onHover }: Props) {
  const status = node.info ? STATUS_META[node.info.status] : null;
  const StatusIcon = status?.icon ?? CircleHelp;
  const KindIcon = node.info ? KIND_META[node.info.kind].icon : CircleHelp;
  const stub = node.info?.status === "stub";
  const { activity } = node;
  const idle = activity.perMinute === 0;
  const hue = domainVar(node.area);
  const oneLine = dense || box.band !== "main";
  const title = node.info
    ? `${node.label} (${node.id}). ${KIND_META[node.info.kind].label}, ${status!.label.toLowerCase()}. ${node.info.description}`
    : `${node.id}. Seen in the trace, not registered as a module.`;

  const rate = (
    <span className="readout shrink-0 text-meta leading-none text-ink-2">
      {idle ? <span className="font-sans text-ink-3">idle</span> : <>{formatRate(activity.perMinute)}<span className="font-sans text-ink-3">/min</span></>}
    </span>
  );
  const square = hue && <span aria-hidden className="mr-1.5 inline-block size-2 rounded-[2px]" style={{ background: hue }} />;
  const badge = node.info && <SourceBadge source={node.info.source} size="dot" className="h-[1.125rem] w-[1.125rem] [&_svg]:size-3" />;

  return (
    <button
      type="button"
      data-module={node.id}
      data-stage={node.stage}
      data-status={node.info?.status ?? "unregistered"}
      aria-pressed={selected}
      title={title}
      onClick={() => onSelect(node.id)}
      onMouseEnter={() => onHover(node.id)}
      onMouseLeave={() => onHover(null)}
      onFocus={() => onHover(node.id)}
      onBlur={() => onHover(null)}
      className={cn(
        "absolute flex min-w-0 flex-col justify-center gap-px overflow-hidden rounded-panel border bg-well px-1 text-left transition-[opacity,background-color] duration-100 ease-instrument hover:bg-hover",
        stub && "hatch border-dashed border-ink-3",
        !node.info && "border-dotted border-ink-3",
        !stub && node.info && "border-line-strong",
        selected && "border-solid border-ink bg-raised outline-1 outline-ink",
        dimmed && "opacity-45",
      )}
      style={{ left: box.x, top: box.y, width: box.w, height: box.h }}
    >
      {oneLine ? (
        <span className="flex w-full min-w-0 items-center gap-1.5">
          <StatusIcon className={cn("size-4 shrink-0", status?.className ?? "text-ink-3")} aria-hidden />
          <span data-label className="min-w-0 flex-1 truncate text-label leading-tight font-medium text-ink">
            {square}
            {node.short}
          </span>
          <ActivityBars values={activity.spark} />
          {rate}
          {badge}
        </span>
      ) : (
        <>
          <span className="flex w-full min-w-0 items-start gap-1.5">
            <span className="flex shrink-0 flex-col items-center gap-0.5 pt-px">
              <StatusIcon className={cn("size-3.5", status?.className ?? "text-ink-3")} aria-hidden />
              <KindIcon className="size-3.5 text-ink-3" aria-hidden />
            </span>
            <span data-label className="line-clamp-2 min-w-0 flex-1 text-label leading-[1.07] font-medium text-ink">
              {square}
              {node.short}
            </span>
          </span>
          <span className="flex w-full min-w-0 items-center gap-1">
            <span className="flex h-[1.125rem] min-w-0 flex-1 flex-wrap items-center gap-x-1 gap-y-2 overflow-hidden">
              <ActivityBars values={activity.spark} />
              {rate}
              {activity.latencyMs !== null && activity.latencyMs > 0 && (
                <span className="readout ml-auto shrink-0 text-meta leading-[1.125rem] text-ink-3">{compactLatency(activity.latencyMs)}</span>
              )}
            </span>
            {badge}
          </span>
        </>
      )}
    </button>
  );
});
