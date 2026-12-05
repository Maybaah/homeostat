import { cn } from "@/lib/utils";

export type ConfidenceBarProps = {
  value: number;
  label?: string;
  threshold?: number;
  color?: string;
  showValue?: boolean;
  className?: string;
};

export function ConfidenceBar({ value, label, threshold, color = "var(--ink)", showValue = true, className }: ConfidenceBarProps) {
  const clamped = Math.min(1, Math.max(0, value));
  return (
    <div className={cn("flex min-w-0 items-center gap-3", className)}>
      {label && <span className="shrink-0 text-label text-ink-2">{label}</span>}
      <div
        role="meter"
        aria-label={label ?? "Confidence"}
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={Number(clamped.toFixed(2))}
        className="relative h-2 min-w-12 flex-1 rounded-control bg-line"
      >
        <div
          className="h-full rounded-control transition-[width] duration-200 ease-instrument"
          style={{ width: `${clamped * 100}%`, background: color }}
        />
        {threshold !== undefined && (
          <div
            className="absolute -top-1 -bottom-1 w-0.5 bg-ink-2"
            style={{ left: `${threshold * 100}%` }}
            title={`Threshold ${threshold.toFixed(2)}`}
          />
        )}
      </div>
      {showValue && <span className="readout w-11 shrink-0 text-right text-label text-ink">{clamped.toFixed(2)}</span>}
    </div>
  );
}
