import { interpolateLab } from "d3-interpolate";
import { useCallback, useMemo, useRef, useState } from "react";
import { DOMAINS, type Domain } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { useCanvas, type CanvasFrame } from "./useCanvas";

export type HeatmapProps = {
  matrix: number[][];
  domain: Domain;
  range?: [number, number];
  xLabel?: string;
  yLabel?: string;
  unit?: string;
  format?: (value: number) => string;
  label: string;
  className?: string;
};

function parseColor(color: string): [number, number, number] {
  const hex = /^#([0-9a-f]{6})$/i.exec(color);
  if (hex) {
    const n = parseInt(hex[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  const rgb = /rgba?\(([^)]+)\)/.exec(color);
  if (rgb) {
    const [r, g, b] = rgb[1].split(/[,\s/]+/).map(Number);
    return [r, g, b];
  }
  return [128, 128, 128];
}

function buildRamp(low: string, hue: string, high: string): Uint8ClampedArray {
  const lower = interpolateLab(low, hue);
  const upper = interpolateLab(hue, high);
  const ramp = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i += 1) {
    const t = i / 255;
    const [r, g, b] = parseColor(t < 0.7 ? lower(t / 0.7) : upper((t - 0.7) / 0.3));
    ramp[i * 3] = r;
    ramp[i * 3 + 1] = g;
    ramp[i * 3 + 2] = b;
  }
  return ramp;
}

export function Heatmap({ matrix, domain, range, xLabel, yLabel, unit, format = (v) => v.toFixed(2), label, className }: HeatmapProps) {
  const [hover, setHover] = useState<{ row: number; col: number; x: number; y: number } | null>(null);
  const bufferRef = useRef<HTMLCanvasElement | null>(null);
  const rows = matrix.length;
  const cols = matrix[0]?.length ?? 0;

  const [lo, hi] = useMemo<[number, number]>(() => {
    if (range) return range;
    let min = Infinity;
    let max = -Infinity;
    for (const row of matrix) {
      for (const v of row) {
        if (v < min) min = v;
        if (v > max) max = v;
      }
    }
    return Number.isFinite(min) ? [min, max === min ? min + 1 : max] : [0, 1];
  }, [matrix, range]);

  const draw = useCallback(
    ({ ctx, width, height, tokens }: CanvasFrame) => {
      if (rows === 0 || cols === 0) return;
      const hue = tokens.domain[domain];
      const ramp = buildRamp(tokens.well, hue, interpolateLab(hue, tokens.ink)(0.55));
      const buffer = (bufferRef.current ??= document.createElement("canvas"));
      buffer.width = cols;
      buffer.height = rows;
      const bctx = buffer.getContext("2d");
      if (!bctx) return;
      const image = bctx.createImageData(cols, rows);
      const span = hi - lo;
      for (let r = 0; r < rows; r += 1) {
        const row = matrix[rows - 1 - r];
        for (let c = 0; c < cols; c += 1) {
          const t = Math.min(1, Math.max(0, ((row[c] ?? lo) - lo) / span));
          const i = Math.round(t * 255) * 3;
          const o = (r * cols + c) * 4;
          image.data[o] = ramp[i];
          image.data[o + 1] = ramp[i + 1];
          image.data[o + 2] = ramp[i + 2];
          image.data[o + 3] = 255;
        }
      }
      bctx.putImageData(image, 0, 0);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(buffer, 0, 0, width, height);
      if (hover) {
        const cw = width / cols;
        const ch = height / rows;
        ctx.strokeStyle = tokens.ink;
        ctx.lineWidth = 1.5;
        ctx.strokeRect(hover.col * cw, (rows - 1 - hover.row) * ch, cw, ch);
      }
    },
    [matrix, rows, cols, lo, hi, domain, hover],
  );

  const canvasRef = useCanvas(draw);
  const hue = `var(${DOMAINS[domain].cssVar})`;

  return (
    <figure className={cn("grid h-full min-h-0 w-full grid-cols-[auto_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_auto] gap-x-2 gap-y-1", className)} aria-label={label}>
      <div className="flex items-center">
        {yLabel && <span className="rotate-180 text-meta text-ink-3 [writing-mode:vertical-rl]">{yLabel}</span>}
      </div>
      <div className="relative min-h-0 overflow-hidden rounded-[3px] border border-line">
        <canvas
          ref={canvasRef}
          className="absolute inset-0 size-full"
          onPointerMove={(event) => {
            if (rows === 0 || cols === 0) return;
            const rect = event.currentTarget.getBoundingClientRect();
            const x = event.clientX - rect.left;
            const y = event.clientY - rect.top;
            setHover({
              col: Math.min(cols - 1, Math.max(0, Math.floor((x / rect.width) * cols))),
              row: rows - 1 - Math.min(rows - 1, Math.max(0, Math.floor((y / rect.height) * rows))),
              x,
              y,
            });
          }}
          onPointerLeave={() => setHover(null)}
        />
        {hover && (
          <div
            className="readout pointer-events-none absolute z-10 rounded-panel border border-line-strong bg-raised px-2 py-1 text-meta whitespace-nowrap text-ink shadow-float"
            style={{ left: Math.max(4, hover.x - 150 > 0 && hover.x > 220 ? hover.x - 150 : hover.x + 12), top: Math.max(4, hover.y - 36) }}
          >
            {yLabel ?? "row"} {hover.row + 1}, {xLabel ?? "col"} {hover.col + 1}: {format(matrix[hover.row]?.[hover.col] ?? 0)}
            {unit ? ` ${unit}` : ""}
          </div>
        )}
      </div>
      <span />
      <div className="flex items-center justify-between gap-3 text-meta text-ink-3">
        <span>{xLabel}</span>
        <span className="flex items-center gap-1.5">
          <span className="readout">{format(lo)}</span>
          <span className="flex h-2.5 overflow-hidden rounded-[2px] border border-line">
            {[0.1, 0.3, 0.5, 0.7, 0.85, 1].map((t) => (
              <span
                key={t}
                className="w-4"
                style={{
                  background:
                    t <= 0.7
                      ? `color-mix(in lab, ${hue} ${(t / 0.7) * 100}%, var(--well))`
                      : `color-mix(in lab, var(--ink) ${((t - 0.7) / 0.3) * 55}%, ${hue})`,
                }}
              />
            ))}
          </span>
          <span className="readout">
            {format(hi)}
            {unit ? ` ${unit}` : ""}
          </span>
        </span>
      </div>
    </figure>
  );
}
