import type { DataSource } from "@hackathon418/shared";
import { FlaskConical, Radio } from "lucide-react";
import { formatCount } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge, Sparkline } from "@/primitives";
import { STATUS_META } from "./ModuleNode";
import type { ProcessSummary } from "./model";
import { Roll } from "@/motion";

const SOURCE: DataSource = {
  kind: "browser",
  name: "Engine registry and trace",
  note: "Counted in this tab from /engine/modules and the live trace stream",
};

function twinDuration(ms: number): { value: string; unit: string } {
  if (ms < 1000) return { value: (ms / 1000).toFixed(1), unit: "s" };
  if (ms < 60_000) return { value: (ms / 1000).toFixed(ms < 10_000 ? 1 : 0), unit: "s" };
  return { value: (ms / 60_000).toFixed(1), unit: "min" };
}

function Cell({ label, children, className, tour }: { label: string; children: React.ReactNode; className?: string; tour: string }) {
  return (
    <div data-tour={tour} className={cn("flex min-w-0 flex-col justify-center gap-0.5 px-4 py-2", className)}>
      <span className="truncate text-meta font-medium text-ink-2">{label}</span>
      <div className="flex min-w-0 items-baseline gap-x-4 gap-y-0">{children}</div>
    </div>
  );
}

function Figure({ value, word, icon, tone }: { value: React.ReactNode; word: string; icon?: React.ReactNode; tone?: "quiet" }) {
  return (
    <span className="inline-flex min-w-0 items-baseline gap-1.5 whitespace-nowrap">
      {icon && <span className="self-center">{icon}</span>}
      <span className={cn("readout text-readout-sm font-medium", tone === "quiet" ? "text-ink-2" : "text-ink")}>{typeof value === "number" ? <Roll value={value} format={(n) => String(Math.round(n))} /> : value}</span>
      <span className="text-meta text-ink-3">{word}</span>
    </span>
  );
}

export function SummaryStrip({ summary }: { summary: ProcessSummary }) {
  const latency = summary.senseToActMs !== null ? twinDuration(summary.senseToActMs) : null;
  const statusIcon = (key: keyof typeof STATUS_META) => {
    const Icon = STATUS_META[key].icon;
    return <Icon className={cn("size-4", STATUS_META[key].className)} aria-hidden />;
  };
  return (
    <div
      data-tour="process-summary"
      className="grid shrink-0 grid-cols-[minmax(0,1.5fr)_minmax(0,1.2fr)_minmax(0,1.1fr)_minmax(0,1.3fr)_auto] divide-x divide-line rounded-panel border border-line bg-well"
    >
      <Cell label="Modules" tour="summary-modules">
        <Figure value={summary.ready} word="ready" icon={statusIcon("ready")} />
        <Figure value={summary.degraded} word="degraded" icon={statusIcon("degraded")} tone={summary.degraded === 0 ? "quiet" : undefined} />
        <Figure value={summary.stub} word="stub" icon={statusIcon("stub")} tone={summary.stub === 0 ? "quiet" : undefined} />
      </Cell>
      <Cell label="Module data sources" tour="summary-sources">
        <Figure value={summary.measured} word="measured" icon={<Radio className="size-4 text-ink-2" aria-hidden />} />
        <Figure value={summary.synthetic} word="synthetic" icon={<FlaskConical className="size-4 text-ink-2" aria-hidden />} />
      </Cell>
      <Cell label="Trace events per second" tour="summary-rate">
        <Figure value={summary.eventsPerSecond.toFixed(1)} word={`now, ${formatCount(summary.buffered)} kept`} />
        <Sparkline values={summary.rate} label="Trace events per second over the last minute" className="ml-auto hidden h-6 w-20 self-center 2xl:block" domain={[0, Math.max(2, ...summary.rate)]} />
      </Cell>
      <Cell label="Sense to act, median" tour="summary-latency">
        {latency ? (
          <Figure value={latency.value} word={`${latency.unit} twin time, ${summary.senseToActSamples} actions`} />
        ) : (
          <span className="truncate text-meta text-ink-3">
            {summary.actEvents === 0 ? "No action in the trace yet." : "No action traced back to a raw signal yet."}
          </span>
        )}
      </Cell>
      <div className="flex items-center px-3">
        <SourceBadge source={SOURCE} size="dot" />
      </div>
    </div>
  );
}
