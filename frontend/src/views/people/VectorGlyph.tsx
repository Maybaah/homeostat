import { cn } from "@/lib/utils";

export type VectorGlyphProps = {
  values: number[];
  before?: number[];
  color: string;
  label: string;
  className?: string;
};

export function VectorGlyph({ values, before, color, label, className }: VectorGlyphProps) {
  const n = Math.max(1, values.length);
  const bar = 9;
  const gap = 3;
  const half = 22;
  const width = n * bar + (n - 1) * gap;
  const scale = Math.max(0.25, ...values.map(Math.abs), ...(before ?? []).map(Math.abs));
  const h = (v: number): number => Math.max(1.5, (Math.abs(v) / scale) * (half - 2));
  return (
    <svg viewBox={`0 ${-half} ${width} ${half * 2}`} className={cn("shrink-0", className)} role="img" aria-label={label}>
      <title>{`${label}: ${values.map((v) => v.toFixed(2)).join(", ")}`}</title>
      <line x1={0} x2={width} y1={0} y2={0} stroke="var(--line-strong)" strokeWidth={1} />
      {values.map((v, i) => (
        <rect
          key={i}
          x={i * (bar + gap)}
          width={bar}
          rx={1.5}
          fill={color}
          style={{ y: v >= 0 ? -h(v) : 0, height: h(v), transition: "y 480ms cubic-bezier(0.2,0,0,1), height 480ms cubic-bezier(0.2,0,0,1)" }}
        />
      ))}
      {before?.map((v, i) => (
        <line
          key={i}
          x1={i * (bar + gap) - 1}
          x2={i * (bar + gap) + bar + 1}
          y1={v >= 0 ? -h(v) : h(v)}
          y2={v >= 0 ? -h(v) : h(v)}
          stroke="var(--ink)"
          strokeWidth={1.5}
        />
      ))}
    </svg>
  );
}
