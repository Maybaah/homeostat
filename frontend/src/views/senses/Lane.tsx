import type { DataSource, ModuleInfo } from "@hackathon418/shared";
import { ChevronRight, TriangleAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { DOMAINS, type Domain } from "@/design/tokens";
import { formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge } from "@/primitives";
import { moduleHref } from "@/trace/navigation";

export const LANE_GRID =
  "grid grid-cols-[5.75rem_minmax(0,1.3fr)_minmax(0,0.95fr)_minmax(0,2.2fr)_minmax(0,1.1fr)] gap-x-4";

const STEPS = ["Raw signal", "Model", "Inference", "What it means"];

export function LaneHeader() {
  return (
    <div className={cn(LANE_GRID, "items-center px-3 py-2")}>
      <span />
      {STEPS.map((step, i) => (
        <span key={step} className="flex min-w-0 items-center gap-1 text-label font-semibold text-ink-2">
          {i > 0 && <ChevronRight className="-ml-4 size-4 shrink-0 text-ink-3" aria-hidden />}
          <span className="truncate">{step}</span>
        </span>
      ))}
    </div>
  );
}

export type LaneProps = {
  domain: Domain;
  icon: LucideIcon;
  name: string;
  tour: string;
  control?: ReactNode;
  raw: ReactNode;
  model: ReactNode;
  inference: ReactNode;
  meaning: ReactNode;
};

export function Lane({ domain, icon: Icon, name, tour, control, raw, model, inference, meaning }: LaneProps) {
  return (
    <section data-tour={tour} aria-label={`${name} lane`} className={cn(LANE_GRID, "min-h-0 border-t border-line px-3 py-2.5")}>
      <div className="flex min-w-0 flex-col gap-2 border-l-4 pl-2.5" style={{ borderColor: `var(${DOMAINS[domain].cssVar})` }}>
        <h2 className="flex items-center gap-1.5 text-title font-semibold text-ink">
          <Icon className="size-5 shrink-0" aria-hidden />
          {name}
        </h2>
        {control}
      </div>
      {raw}
      {model}
      {inference}
      {meaning}
    </section>
  );
}

export function Stage({ caption, source, children, className, tour }: { caption?: ReactNode; source?: DataSource; children: ReactNode; className?: string; tour?: string }) {
  return (
    <div data-tour={tour} className="flex min-h-0 min-w-0 flex-col gap-1.5">
      {(caption || source) && (
        <div className="flex min-h-6 items-center gap-2">
          <span className="min-w-0 flex-1 truncate text-meta text-ink-2">{caption}</span>
          {source && <SourceBadge source={source} size="tag" />}
        </div>
      )}
      <div className={cn("min-h-0 flex-1", className)}>{children}</div>
    </div>
  );
}

const METRIC_ORDER = ["realMaeBpm", "accuracy", "macroF1", "clipAccuracy", "clipMacroF1", "f1", "maeW", "f1Online", "syntheticMaeBpm"];
const METRIC_LABEL: Record<string, string> = {
  accuracy: "held-out accuracy",
  macroF1: "macro-F1",
  clipAccuracy: "clip accuracy",
  clipMacroF1: "clip macro-F1",
  f1: "on/off F1",
  f1Online: "on/off F1, live",
  maeW: "error, W (MAE)",
  realMaeBpm: "bpm error on real recordings",
  syntheticMaeBpm: "on a modelled signal",
};

function metricValue(key: string, value: number): string {
  if (key === "maeW" || key === "realMaeBpm") return value.toFixed(1);
  return Math.abs(value) < 10 ? value.toFixed(2) : value.toFixed(0);
}

export function ModelChip({ module, fallbackName, latencyMs, tour }: { module?: ModuleInfo; fallbackName?: string; latencyMs?: number; tour?: string }) {
  if (!module) {
    return (
      <div data-tour={tour} className="flex h-full min-h-0 flex-col justify-center rounded-panel border border-dashed border-line px-3 py-2">
        <p className="text-label font-semibold text-ink">{fallbackName ?? "No model yet"}</p>
        <p className="text-meta text-ink-2">Its card appears when the engine registers the module.</p>
      </div>
    );
  }
  const stub = module.status === "stub";
  const degraded = module.status === "degraded";
  const metrics = module.card ? METRIC_ORDER.filter((key) => module.card!.metrics[key] !== undefined).slice(0, 2) : [];
  const latency = latencyMs ?? (module.stats.calls > 0 ? module.stats.avgLatencyMs : undefined);
  return (
    <Link
      to={moduleHref(module.id)}
      data-tour={tour}
      title="Open the full model card"
      className={cn(
        "flex h-full min-h-0 flex-col gap-0.5 overflow-hidden rounded-panel border border-line-strong bg-raised px-3 py-1.5 transition-colors duration-100 hover:bg-hover",
        stub && "hatch border-dashed",
      )}
    >
      <p className="line-clamp-2 shrink-0 text-label leading-tight font-semibold text-ink">{module.label}</p>
      {stub && <p className="text-meta leading-tight text-ink">Stub: no trained model behind this output.</p>}
      <div className="flex min-h-0 flex-col gap-0.5 overflow-hidden">
      {metrics.map((key, i) => (
        <p key={key} className="flex shrink-0 flex-wrap items-baseline gap-x-2 leading-tight">
          <span className={cn("readout text-ink", i === 0 ? "text-readout-sm" : "text-meta")}>{metricValue(key, module.card!.metrics[key])}</span>
          <span className="text-meta text-ink-2">{METRIC_LABEL[key] ?? key}</span>
        </p>
      ))}
      </div>
      {!stub && metrics.length === 0 && <p className="text-meta text-ink-2">{module.kind === "model" ? "No measured metrics published." : "Signal processing, nothing trained."}</p>}
      <div className="mt-auto flex shrink-0 items-center justify-between gap-2">
        <span className="readout truncate text-meta text-ink-3">{latency !== undefined ? formatLatency(latency) : ""}</span>
        {degraded && <TriangleAlert className="size-4 shrink-0 text-warn" aria-label="Degraded" role="img" />}
        <SourceBadge source={module.source} size="dot" />
      </div>
    </Link>
  );
}

export function Meaning({ children, detail, tour }: { children: ReactNode; detail?: ReactNode; tour?: string }) {
  return (
    <div data-tour={tour} className="flex h-full min-h-0 min-w-0 flex-col justify-center gap-1.5 overflow-hidden">
      <div className="shrink-0 text-title leading-snug font-semibold text-ink">{children}</div>
      {detail && <div className="min-h-0 overflow-hidden text-meta text-ink-2">{detail}</div>}
    </div>
  );
}
