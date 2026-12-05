import { personColor } from "@/design/tokens";
import { cn } from "@/lib/utils";

export type ProbabilityBarsProps = {
  probs: Record<string, number>;
  items: { id: string; label: string }[];
  believed?: string;
  truth?: string;
  person?: { id: string; color?: string };
  color?: string;
  dense?: boolean;
  className?: string;
};

export function ProbabilityBars({ probs, items, believed, truth, person, color, dense = false, className }: ProbabilityBarsProps) {
  const fill = color ?? (person ? personColor(person) : "var(--ink)");
  const top = believed ?? items.reduce((best, item) => ((probs[item.id] ?? 0) > (probs[best] ?? 0) ? item.id : best), items[0]?.id ?? "");
  return (
    <div
      className={cn("grid grid-cols-[max-content_minmax(0,1fr)_max-content] items-center gap-x-3", dense ? "gap-y-1" : "gap-y-2", className)}
    >
      {items.map((item) => {
        const p = Math.min(1, Math.max(0, probs[item.id] ?? 0));
        const isTop = item.id === top;
        const isTruth = item.id === truth;
        return (
          <div key={item.id} className="contents">
            <span className={cn("truncate text-label", isTop ? "font-semibold text-ink" : "text-ink-2")}>{item.label}</span>
            <div className="relative h-3">
              <div className="absolute inset-y-0 left-0 w-full rounded-[2px] bg-line-soft" />
              <div
                className="absolute inset-y-0 left-0 rounded-r-[3px] rounded-l-[1px] transition-[width,opacity] duration-200 ease-instrument"
                style={{ width: `${Math.max(p * 100, 0.6)}%`, background: fill, opacity: isTop ? 1 : 0.55 }}
              />
              {isTruth && (
                <span
                  title="Actual room (twin ground truth)"
                  className="absolute top-1/2 right-0 size-3.5 -translate-y-1/2 rounded-full border-2 border-[var(--chart-truth)] bg-well"
                />
              )}
            </div>
            <span className={cn("readout w-12 text-right text-label", isTop ? "text-ink" : "text-ink-3")}>
              {p < 0.005 ? "0" : p.toFixed(2)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

export function TruthLegend({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-4 text-meta text-ink-2", className)}>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-4 rounded-[2px] bg-ink" />
        Belief
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="size-3 rounded-full border-2 border-[var(--chart-truth)]" />
        Actual (twin)
      </span>
    </span>
  );
}
