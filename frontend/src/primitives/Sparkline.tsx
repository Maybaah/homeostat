import { extent } from "d3-array";
import { scaleLinear } from "d3-scale";
import { line } from "d3-shape";
import { useMemo } from "react";
import { cn } from "@/lib/utils";

export type SparklineProps = {
  values: number[];
  color?: string;
  domain?: [number, number];
  width?: number;
  height?: number;
  label: string;
  className?: string;
};

export function Sparkline({ values, color = "var(--ink)", domain, width = 120, height = 28, label, className }: SparklineProps) {
  const path = useMemo(() => {
    if (values.length < 2) return null;
    const [lo, hi] = domain ?? (extent(values) as [number, number]);
    const pad = 3;
    const x = scaleLinear([0, values.length - 1], [pad, width - pad]);
    const y = scaleLinear([lo, hi === lo ? lo + 1 : hi], [height - pad, pad]);
    return {
      d: line<number>((_, i) => x(i), (v) => y(v))(values) ?? "",
      end: [x(values.length - 1), y(values[values.length - 1])] as const,
    };
  }, [values, domain, width, height]);

  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${width} ${height}`}
      className={cn("h-7 w-30 shrink-0 overflow-visible", className)}
      preserveAspectRatio="none"
    >
      <line x1={0} x2={width} y1={height - 0.5} y2={height - 0.5} stroke="var(--chart-grid)" strokeWidth={1} />
      {path && (
        <>
          <path d={path.d} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          <circle cx={path.end[0]} cy={path.end[1]} r={3} fill={color} stroke="var(--well)" strokeWidth={1.5} />
        </>
      )}
    </svg>
  );
}
