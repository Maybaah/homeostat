import { motion } from "motion/react";
import { useNavigate } from "react-router";
import { useLatestTrace, useTrace } from "@/data";
import { formatClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge, StageMark } from "@/primitives";

export function TraceTicker() {
  const total = useTrace().length;
  const events = useLatestTrace(8);
  const navigate = useNavigate();

  return (
    <footer aria-label="Live trace" className="flex h-11 shrink-0 items-stretch border-t border-line bg-ground">
      <div className="flex shrink-0 items-center gap-2 border-r border-line px-4">
        <span className="text-label font-semibold text-ink">Trace</span>
        <span className="readout text-meta text-ink-3">{total}</span>
      </div>
      <div className="flex h-full min-w-0 flex-1 flex-wrap items-stretch overflow-hidden [&>*]:h-full">
        {events.length === 0 && <p className="flex items-center px-4 text-label text-ink-3">Waiting for the first event from the home.</p>}
        {events.map((event, i) => (
            <motion.button
              key={event.id}
              type="button"
              layout="position"
              initial={{ opacity: 0 }}
              animate={{ opacity: i === 0 ? 1 : i < 3 ? 0.72 : 0.5 }}
              transition={{ duration: 0.24, ease: [0.2, 0, 0, 1] }}
              onClick={() => navigate(`/processes?trace=${encodeURIComponent(event.id)}`)}
              title="Open this event on the Processes view"
              className={cn(
                "flex shrink-0 items-center gap-2.5 border-r border-line-soft px-4 text-left hover:bg-hover hover:!opacity-100",
                i === 0 && "bg-well",
              )}
            >
              <StageMark stage={event.stage} />
              <span className="readout text-meta text-ink-3">{formatClock(event.t)}</span>
              <span className={cn("max-w-[28rem] truncate text-label", i === 0 ? "font-medium text-ink" : "text-ink-2")}>{event.title}</span>
              {i === 0 && <SourceBadge source={event.source} size="dot" />}
            </motion.button>
          ))}
      </div>
    </footer>
  );
}
