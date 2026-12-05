import type { ModuleInfo, ModuleStatus } from "@hackathon418/shared";
import { CircleCheck, CircleDashed, TriangleAlert, type LucideIcon } from "lucide-react";
import { formatClock, formatCount, formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge } from "./SourceBadge";

const STATUS: Record<ModuleStatus, { label: string; icon: LucideIcon; className: string }> = {
  ready: { label: "Ready", icon: CircleCheck, className: "text-good" },
  degraded: { label: "Degraded", icon: TriangleAlert, className: "text-warn" },
  stub: { label: "Stub", icon: CircleDashed, className: "text-ink-2" },
};

const KIND_LABEL: Record<ModuleInfo["kind"], string> = { model: "Model", algorithm: "Algorithm", simulator: "Simulator", io: "Input and output" };

function formatMetric(value: number): string {
  if (Number.isInteger(value)) return formatCount(value);
  return Math.abs(value) < 10 ? value.toFixed(3) : value.toFixed(1);
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-t border-line-soft py-1.5">
      <dt className="shrink-0 text-meta text-ink-3">{label}</dt>
      <dd className="min-w-0 truncate text-right text-label text-ink">{children}</dd>
    </div>
  );
}

export function ModelCard({ module, className }: { module: ModuleInfo; className?: string }) {
  const status = STATUS[module.status];
  const StatusIcon = status.icon;
  const stub = module.status === "stub";
  return (
    <article className={cn("flex min-w-0 flex-col rounded-panel border border-line bg-well", stub && "border-dashed border-line-strong", className)}>
      <header className="flex items-start gap-3 px-4 pt-3">
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-title font-semibold text-ink">{module.label}</h3>
          <p className="readout truncate text-meta text-ink-3">
            {module.id} <span className="font-sans">({KIND_LABEL[module.kind].toLowerCase()})</span>
          </p>
        </div>
        <span className={cn("inline-flex shrink-0 items-center gap-1.5 text-label font-medium", status.className)}>
          <StatusIcon className="size-4" aria-hidden />
          {status.label}
        </span>
      </header>
      <p className="px-4 pt-2 text-label text-ink-2">{module.description}</p>
      {stub && (
        <p className="mx-4 mt-2 flex items-stretch overflow-hidden rounded-tag border border-dashed border-ink-3 text-meta text-ink">
          <span className="hatch w-5 shrink-0 border-r border-dashed border-ink-3" aria-hidden />
          <span className="px-2 py-1">Placeholder. Its output is synthetic until the real module replaces it.</span>
        </p>
      )}
      <dl className="mt-3 px-4">
        {module.card ? (
          <>
            <Row label="Architecture">{module.card.architecture}</Row>
            {module.card.params !== undefined && <Row label="Parameters"><span className="readout">{formatCount(module.card.params)}</span></Row>}
            <Row label="Trained on">{module.card.trainedOn}</Row>
            <Row label="Held-out split">{module.card.split}</Row>
            {Object.entries(module.card.metrics).map(([name, value]) => (
              <Row key={name} label={name}>
                <span className="readout">{formatMetric(value)}</span>
              </Row>
            ))}
          </>
        ) : (
          <Row label="Model card">{module.kind === "model" ? "Not published yet" : "None: nothing is trained here"}</Row>
        )}
        <Row label="Calls">
          <span className="readout">{formatCount(module.stats.calls)}</span>
        </Row>
        <Row label="Mean latency">
          <span className="readout">{formatLatency(module.stats.avgLatencyMs)}</span>
        </Row>
        {module.stats.lastRunAt && (
          <Row label="Last run">
            <span className="readout">{formatClock(module.stats.lastRunAt)}</span>
          </Row>
        )}
      </dl>
      <footer className="mt-auto px-4 pt-2 pb-3">
        <SourceBadge source={module.source} size="full" />
      </footer>
    </article>
  );
}
