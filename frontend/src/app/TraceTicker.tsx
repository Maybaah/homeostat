import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useLatestTrace, useTrace } from "@/data";
import { formatClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge, StageMark } from "@/primitives";

const BATCH_MS = 500;

function useBatched<T>(value: T, ms: number): T {
  const [shown, setShown] = useState(value);
  const last = useRef(0);
  useEffect(() => {
    const wait = ms - (performance.now() - last.current);
    const timer = window.setTimeout(
      () => {
        last.current = performance.now();
        setShown(value);
      },
      Math.max(0, wait),
    );
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return shown;
}

export function TraceTicker() {
  const total = useBatched(useTrace().length, BATCH_MS);
  const events = useBatched(useLatestTrace(8), BATCH_MS);
  const navigate = useNavigate();

  return (
    <footer aria-label="Live trace" className="flex h-11 shrink-0 items-stretch overflow-hidden border-t border-line bg-ground">
      <div className="flex shrink-0 items-center gap-2 border-r border-line px-4">
        <span className="text-label font-semibold text-ink">Trace</span>
        <span className="readout text-meta text-ink-3">{total}</span>
      </div>
      <div className="flex h-full min-w-0 flex-1 flex-nowrap items-stretch overflow-hidden">
        {events.length === 0 && <p className="flex items-center whitespace-nowrap px-4 text-label text-ink-3">Waiting for the first event from the home.</p>}
        {events.map((event, i) => (
          <button
            key={event.id}
            type="button"
            onClick={() => navigate(`/processes?trace=${encodeURIComponent(event.id)}`)}
            title="Open this event on the Processes view"
            className={cn(
              "flex h-full shrink-0 items-center gap-2.5 whitespace-nowrap border-r border-line-soft px-4 text-left transition-[opacity,background-color] duration-240 ease-instrument hover:bg-hover hover:opacity-100 active:bg-raised",
              i === 0 ? "ticker-enter bg-well opacity-100" : i < 3 ? "opacity-70" : "opacity-50",
            )}
          >
            <StageMark stage={event.stage} />
            <span className="readout text-meta text-ink-3">{formatClock(event.t)}</span>
            <span className={cn("max-w-[28rem] truncate text-label", i === 0 ? "font-medium text-ink" : "text-ink-2")}>{event.title}</span>
            {i === 0 && <SourceBadge source={event.source} size="dot" />}
          </button>
        ))}
      </div>
    </footer>
  );
}
