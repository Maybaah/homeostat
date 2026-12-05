import { useId, type ReactNode } from "react";
import { Slider } from "@/components/ui/slider";
import { cn } from "@/lib/utils";

export type LiveSliderProps = {
  label: string;
  value: number;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  format?: (value: number) => string;
  minLabel?: ReactNode;
  maxLabel?: ReactNode;
  onChange: (value: number) => void;
  onCommit?: (value: number) => void;
  disabled?: boolean;
  className?: string;
};

export function LiveSlider({
  label,
  value,
  min = 0,
  max = 1,
  step = 0.01,
  unit,
  format = (v) => v.toFixed(2),
  minLabel,
  maxLabel,
  onChange,
  onCommit,
  disabled,
  className,
}: LiveSliderProps) {
  const id = useId();
  return (
    <div className={cn("flex min-w-0 flex-col", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <label id={id} className="text-label font-medium text-ink-2">
          {label}
        </label>
        <span className="flex items-baseline gap-1">
          <output className="readout text-readout-sm font-medium text-ink">{format(value)}</output>
          {unit && <span className="text-label text-ink-3">{unit}</span>}
        </span>
      </div>
      <Slider
        aria-labelledby={id}
        value={[value]}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onValueChange={([next]) => onChange(next)}
        onValueCommit={onCommit ? ([next]) => onCommit(next) : undefined}
      />
      {(minLabel || maxLabel) && (
        <div className="flex justify-between text-meta text-ink-3">
          <span>{minLabel}</span>
          <span>{maxLabel}</span>
        </div>
      )}
    </div>
  );
}
