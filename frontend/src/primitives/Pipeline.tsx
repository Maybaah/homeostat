import type { DataSource } from "@hackathon418/shared";
import { ChevronRight } from "lucide-react";
import { Children, Fragment, type ReactNode } from "react";
import { formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge } from "./SourceBadge";

export type PipelineStep = "raw" | "model" | "inference" | "effect";

const STEP_LABEL: Record<PipelineStep, string> = {
  raw: "Raw signal",
  model: "Model",
  inference: "Inference",
  effect: "What it tells the home",
};

const STEP_TRACK: Record<PipelineStep, string> = {
  raw: "minmax(0,2.2fr)",
  model: "minmax(0,1fr)",
  inference: "minmax(0,1.4fr)",
  effect: "minmax(0,1.4fr)",
};

export type PipelineStageProps = {
  step: PipelineStep;
  title?: ReactNode;
  source?: DataSource;
  latencyMs?: number;
  children?: ReactNode;
  className?: string;
};

export function PipelineStage({ step, title, source, latencyMs, children, className }: PipelineStageProps) {
  return (
    <section className={cn("flex min-h-0 min-w-0 flex-col gap-2", className)} data-step={step}>
      <header className="flex min-h-6 items-center gap-2">
        <h3 className="min-w-0 flex-1 truncate text-label">
          <span className="font-semibold text-ink">{STEP_LABEL[step]}</span>
          {title && <span className="text-ink-2"> {title}</span>}
        </h3>
        {latencyMs !== undefined && <span className="readout shrink-0 text-meta text-ink-3">{formatLatency(latencyMs)}</span>}
        {source && <SourceBadge source={source} size="tag" />}
      </header>
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  );
}

export function Pipeline({ children, className }: { children: ReactNode; className?: string }) {
  const stages = Children.toArray(children);
  const tracks = stages
    .map((stage) => {
      const step = (stage as { props?: { step?: PipelineStep } }).props?.step;
      return step ? STEP_TRACK[step] : "minmax(0,1fr)";
    })
    .join(" auto ");
  return (
    <div className={cn("grid min-h-0 items-stretch gap-x-2", className)} style={{ gridTemplateColumns: tracks }}>
      {stages.map((stage, i) => (
        <Fragment key={i}>
          {i > 0 && (
            <span className="flex items-center px-1 text-ink-2" aria-hidden>
              <span className="h-0.5 w-5 bg-ink-3" />
              <ChevronRight className="-ml-3 size-6" strokeWidth={2} />
            </span>
          )}
          {stage}
        </Fragment>
      ))}
    </div>
  );
}
