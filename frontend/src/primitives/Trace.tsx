import type { TraceEvent, TraceStage } from "@hackathon418/shared";
import { STAGE_LABEL, STAGES } from "@/design/tokens";
import { formatClock, formatLatency, parseTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge } from "./SourceBadge";

export function StageMark({
  stage,
  showLabel = true,
  align = false,
  className,
}: {
  stage: TraceStage;
  showLabel?: boolean;
  align?: boolean;
  className?: string;
}) {
  const index = STAGES.indexOf(stage);
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-2", className)} title={`Stage ${index + 1} of ${STAGES.length}: ${STAGE_LABEL[stage]}`}>
      <span className="flex items-end gap-[2px]" aria-hidden>
        {STAGES.map((s, i) => (
          <span
            key={s}
            className={cn("w-[3px] rounded-[1px]", i === index ? "h-3.5 bg-ink" : i < index ? "h-2 bg-ink-3" : "h-2 bg-line-strong")}
          />
        ))}
      </span>
      {showLabel && <span className={cn("text-meta font-semibold text-ink", align && "w-[3.25rem]")}>{STAGE_LABEL[stage]}</span>}
    </span>
  );
}

export type TraceItemProps = {
  event: TraceEvent;
  selected?: boolean;
  dense?: boolean;
  wrap?: boolean;
  onSelect?: (event: TraceEvent) => void;
  roomName?: string;
  personName?: string;
  className?: string;
};

export function TraceItem({ event, selected = false, dense = false, wrap = false, onSelect, roomName, personName, className }: TraceItemProps) {
  const where = [roomName ?? event.room, personName ?? event.person].filter(Boolean).join(", ");
  const meta = [wrap ? event.module : null, where, event.detail].filter(Boolean).join(". ");
  const body = (
    <>
      <StageMark stage={event.stage} align />
      <span className="readout shrink-0 text-meta text-ink-3">{formatClock(event.t)}</span>
      <span className="min-w-0 flex-1">
        <span className={cn("block text-ink", !wrap && "truncate", dense ? "text-label" : "text-body")}>{event.title}</span>
        {!dense && meta && <span className={cn("block text-meta text-ink-2", !wrap && "truncate")}>{meta}</span>}
      </span>
      {!wrap && <span className="readout hidden shrink-0 text-meta text-ink-3 xl:inline">{event.module}</span>}
      {event.latencyMs !== undefined && (
        <span className="readout w-16 shrink-0 text-right text-meta text-ink-3">{formatLatency(event.latencyMs)}</span>
      )}
      <SourceBadge source={event.source} size="dot" />
    </>
  );
  const classes = cn(
    "flex w-full min-w-0 items-center gap-3 border-l-2 px-3 text-left",
    dense ? "min-h-9 py-1" : "min-h-12 py-1.5",
    selected ? "border-ink bg-raised" : "border-transparent",
    className,
  );
  if (!onSelect) return <div className={classes}>{body}</div>;
  return (
    <button type="button" aria-pressed={selected} onClick={() => onSelect(event)} className={cn(classes, "hover:bg-hover")}>
      {body}
    </button>
  );
}

export type CausalChainProps = {
  events: TraceEvent[];
  selectedId?: string;
  onSelect?: (event: TraceEvent) => void;
  className?: string;
};

export function CausalChain({ events, selectedId, onSelect, className }: CausalChainProps) {
  const ordered = [...events].sort(
    (a, b) => STAGES.indexOf(b.stage) - STAGES.indexOf(a.stage) || parseTime(b.t) - parseTime(a.t),
  );
  return (
    <ol className={cn("relative flex flex-col", className)}>
      {ordered.map((event, i) => (
        <li key={event.id} className="relative flex gap-3">
          <span className="relative flex w-4 shrink-0 justify-center" aria-hidden>
            {i < ordered.length - 1 && <span className="absolute top-6 -bottom-6 w-px bg-line-strong" />}
            <span className={cn("relative mt-[1.125rem] size-3 rounded-full border-2 border-ink", i === 0 ? "bg-ink" : "bg-well")} />
          </span>
          <div className="min-w-0 flex-1 border-b border-line-soft">
            <TraceItem event={event} wrap selected={event.id === selectedId} onSelect={onSelect} className="pl-1" />
            {i < ordered.length - 1 && <p className="pb-1 pl-1 text-meta text-ink-3">because</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}
