import { bisector, extent } from "d3-array";
import { scaleLinear } from "d3-scale";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { prefersReducedMotion } from "@/app/settings";
import { formatClock, formatClockShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { TimeCursor } from "./timeCursor";
import { useCanvas, type CanvasFrame } from "./useCanvas";

export type TimeSeriesPoint = { t: number; v: number };

export type TimeSeriesLine = {
  id: string;
  label: string;
  color: string;
  points: TimeSeriesPoint[];
  dash?: number[];
  truth?: boolean;
  area?: boolean;
  step?: boolean;
};

export type TimeSeriesProps = {
  series: TimeSeriesLine[];
  unit?: string;
  windowMs?: number;
  yDomain?: [number, number];
  yTicks?: number;
  live?: boolean;
  format?: (value: number) => string;
  label: string;
  className?: string;
  /** Shares the hovered instant with other plots on the same clock. */
  cursor?: TimeCursor;
  /** Changing it redraws the lines from the left, as on first paint (a different entity is plotted). */
  seriesKey?: string;
};

const ENTER_MS = 480;
const RESCALE_MS = 110;

const bisect = bisector<TimeSeriesPoint, number>((p) => p.t).center;

function resolveColor(color: string): string {
  const match = /^var\((--[\w-]+)\)$/.exec(color.trim());
  return match ? getComputedStyle(document.documentElement).getPropertyValue(match[1]).trim() : color;
}

function niceDomain(series: TimeSeriesLine[], from: number): [number, number] {
  let lo = Infinity;
  let hi = -Infinity;
  for (const s of series) {
    for (const p of s.points) {
      if (p.t < from) continue;
      if (p.v < lo) lo = p.v;
      if (p.v > hi) hi = p.v;
    }
  }
  if (!Number.isFinite(lo)) return [0, 1];
  if (lo < 0 && -lo < hi * 0.05) lo = 0;
  if (lo >= 0 && lo < (hi - lo) * 2) lo = 0;
  if (hi === lo) hi = lo + 1;
  const pad = (hi - lo) * 0.08;
  return [lo === 0 ? 0 : lo - pad, hi + pad];
}

const TIME_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600].map((s) => s * 1000);

function timeStep(windowMs: number): number {
  return TIME_STEPS.find((step) => windowMs / step <= 4) ?? 43_200_000;
}

function defaultFormat(value: number, span: number): string {
  if (span >= 20) return Math.round(value).toString();
  return value.toFixed(span >= 2 ? 1 : 2);
}

export function TimeSeries({
  series,
  unit,
  windowMs = 60_000,
  yDomain,
  yTicks = 4,
  live = true,
  format,
  label,
  className,
  cursor,
  seriesKey = "",
}: TimeSeriesProps) {
  const origin = useId();
  const [hover, setHover] = useState<{ x: number; t: number; shared?: boolean } | null>(null);
  const [entering, setEntering] = useState(true);
  const enterRef = useRef(0);
  const domainRef = useRef<{ lo: number; hi: number; at: number } | null>(null);
  const hasData = series.some((s) => s.points.length > 1);
  const enterKey = `${seriesKey}|${hasData}`;
  const enterSeen = useRef("");
  if (enterSeen.current !== enterKey) {
    enterSeen.current = enterKey;
    enterRef.current = hasData && !prefersReducedMotion() ? performance.now() : 0;
  }

  useEffect(() => {
    if (enterRef.current === 0) {
      setEntering(false);
      return;
    }
    setEntering(true);
    const timer = window.setTimeout(() => setEntering(false), ENTER_MS + 60);
    return () => window.clearTimeout(timer);
  }, [enterKey]);

  useEffect(() => {
    if (!cursor) return;
    return cursor.subscribe(() => {
      const value = cursor.get();
      if (value?.origin === origin) return;
      const g = geometryRef.current;
      if (!value || !g || value.t < g.t0 || value.t > g.t1 + (g.t1 - g.t0)) {
        setHover((prev) => (prev?.shared ? null : prev));
        return;
      }
      const t = Math.min(g.t1, value.t);
      setHover({ x: g.x0 + ((t - g.t0) / (g.t1 - g.t0)) * (g.x1 - g.x0), t, shared: true });
    });
  }, [cursor, origin]);

  const clockRef = useRef({ lastT: 0, prevT: 0, lastWall: 0, prevWall: 0 });
  const geometryRef = useRef<{ x0: number; x1: number; t0: number; t1: number } | null>(null);
  const spanRef = useRef(1);

  const latest = useMemo(() => {
    let t = 0;
    for (const s of series) {
      const last = s.points[s.points.length - 1];
      if (last && last.t > t) t = last.t;
    }
    return t;
  }, [series]);

  const clock = clockRef.current;
  if (latest !== clock.lastT) {
    clock.prevT = clock.lastT;
    clock.prevWall = clock.lastWall;
    clock.lastT = latest;
    clock.lastWall = performance.now();
  }

  const draw = useCallback(
    ({ ctx, width, height, tokens }: CanvasFrame) => {
      const rem = tokens.rem;
      const font = `${0.8125 * rem}px ${tokens.fontSans}`;
      const padLeft = 3.25 * rem;
      const padRight = 0.5 * rem;
      const padTop = 0.5 * rem;
      const padBottom = 1.5 * rem;

      let right = clock.lastT;
      if (live && clock.prevT > 0 && clock.lastWall > clock.prevWall) {
        const interval = clock.lastT - clock.prevT;
        const rate = interval / (clock.lastWall - clock.prevWall);
        right += Math.min(interval, Math.max(0, (performance.now() - clock.lastWall) * rate));
      }
      const left = right - windowMs;
      const [lo, hi] = yDomain ?? niceDomain(series, left);
      const x = scaleLinear([left, right], [padLeft, width - padRight]);
      const y = scaleLinear([lo, hi], [height - padBottom, padTop]);
      if (!yDomain) {
        y.nice(yTicks);
        if (lo === 0) y.domain([0, y.domain()[1]]);
        const [goalLo, goalHi] = y.domain();
        const now = performance.now();
        const shown = domainRef.current;
        if (!shown || !live || prefersReducedMotion()) domainRef.current = { lo: goalLo, hi: goalHi, at: now };
        else {
          const k = 1 - Math.exp(-Math.min(100, now - shown.at) / RESCALE_MS);
          const settle = (from: number, to: number) => (Math.abs(to - from) < Math.abs(to) * 0.002 + 1e-6 ? to : from + (to - from) * k);
          domainRef.current = { lo: settle(shown.lo, goalLo), hi: settle(shown.hi, goalHi), at: now };
        }
        y.domain([domainRef.current.lo, domainRef.current.hi]);
      }
      const span = y.domain()[1] - y.domain()[0];
      const fmt = format ?? ((v: number) => defaultFormat(v, span));
      spanRef.current = span;
      geometryRef.current = { x0: padLeft, x1: width - padRight, t0: left, t1: right };

      ctx.font = font;
      ctx.textBaseline = "middle";
      ctx.lineWidth = 1;
      const ticks = y.ticks(yTicks);
      const tickGap = ticks.length > 1 ? Math.abs(y(ticks[1]) - y(ticks[0])) : Infinity;
      const every = Math.max(1, Math.ceil((1.05 * rem) / tickGap));
      for (const [i, tick] of ticks.entries()) {
        if (i % every !== 0) continue;
        const py = Math.round(y(tick)) + 0.5;
        ctx.strokeStyle = tokens.grid;
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(padLeft, py);
        ctx.lineTo(width - padRight, py);
        ctx.stroke();
        ctx.fillStyle = tokens.axis;
        ctx.textAlign = "right";
        ctx.fillText(fmt(tick), padLeft - 0.5 * rem, py);
      }

      ctx.textBaseline = "alphabetic";
      const stepMs = timeStep(windowMs);
      const first = Math.ceil(left / stepMs) * stepMs;
      const wholeMinutes = stepMs % 60_000 === 0;
      let lastLabelEnd = -Infinity;
      for (let t = first; t <= right; t += stepMs) {
        const px = x(t);
        if (px < padLeft + 1.5 * rem || px > width - padRight - 1.5 * rem) continue;
        const text = wholeMinutes ? formatClockShort(t) : formatClock(t);
        const half = ctx.measureText(text).width / 2;
        if (px - half < lastLabelEnd + 0.5 * rem) continue;
        lastLabelEnd = px + half;
        ctx.fillStyle = tokens.axis;
        ctx.textAlign = "center";
        ctx.fillText(text, px, height - 0.25 * rem);
      }

      ctx.save();
      ctx.beginPath();
      const entered = enterRef.current === 0 ? 1 : Math.min(1, (performance.now() - enterRef.current) / ENTER_MS);
      const wipe = 1 - (1 - entered) ** 3;
      ctx.rect(padLeft, 0, (width - padLeft - padRight) * wipe, height - padBottom + 1);
      ctx.clip();
      for (const s of series) {
        if (s.points.length === 0) continue;
        const color = s.truth ? tokens.truth : resolveColor(s.color);
        const start = Math.max(0, bisect(s.points, left) - 1);
        ctx.beginPath();
        let prevY = 0;
        for (let i = start; i < s.points.length; i += 1) {
          const p = s.points[i];
          const px = x(p.t);
          const py = y(p.v);
          if (i === start) ctx.moveTo(px, py);
          else {
            if (s.step) ctx.lineTo(px, prevY);
            ctx.lineTo(px, py);
          }
          prevY = py;
        }
        if (s.area) {
          const lastPoint = s.points[s.points.length - 1];
          ctx.save();
          ctx.lineTo(x(lastPoint.t), y(lo));
          ctx.lineTo(x(s.points[start].t), y(lo));
          ctx.closePath();
          ctx.globalAlpha = 0.14;
          ctx.fillStyle = color;
          ctx.fill();
          ctx.restore();
          ctx.beginPath();
          for (let i = start; i < s.points.length; i += 1) {
            const p = s.points[i];
            if (i === start) ctx.moveTo(x(p.t), y(p.v));
            else {
              if (s.step) ctx.lineTo(x(p.t), y(s.points[i - 1].v));
              ctx.lineTo(x(p.t), y(p.v));
            }
          }
        }
        ctx.strokeStyle = color;
        ctx.lineWidth = s.truth ? 1.5 : 2;
        ctx.lineJoin = "round";
        ctx.setLineDash(s.truth ? [4, 4] : (s.dash ?? []));
        ctx.stroke();
      }
      ctx.restore();
      ctx.setLineDash([]);

      if (hover) {
        const anchor = series.find((s) => s.points.length > 0);
        const snapped = anchor ? anchor.points[bisect(anchor.points, hover.t)].t : hover.t;
        const px = Math.round(x(Math.max(left, snapped))) + 0.5;
        ctx.strokeStyle = tokens.ink3;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(px, padTop);
        ctx.lineTo(px, height - padBottom);
        ctx.stroke();
        for (const s of series) {
          if (s.points.length === 0) continue;
          const p = s.points[bisect(s.points, hover.t)];
          if (!p || p.t < left) continue;
          ctx.fillStyle = s.truth ? tokens.well : resolveColor(s.color);
          ctx.strokeStyle = s.truth ? tokens.truth : tokens.well;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(x(p.t), y(p.v), 4.5, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        }
      }
    },
    [series, windowMs, yDomain, yTicks, live, format, hover, clock],
  );

  const canvasRef = useCanvas(draw, live || entering);

  const hoverValues = useMemo(() => {
    if (!hover) return null;
    return series
      .map((s) => ({ s, p: s.points.length > 0 ? s.points[bisect(s.points, hover.t)] : undefined }))
      .filter((row): row is { s: TimeSeriesLine; p: TimeSeriesPoint } => row.p !== undefined);
  }, [hover, series]);

  return (
    <figure className={cn("flex h-full min-h-0 w-full flex-col", className)} aria-label={label}>
      {series.length > 1 && (
        <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 pb-1 text-meta text-ink-2">
          {series.map((s) => (
            <span key={s.id} className="inline-flex items-center gap-1.5">
              <svg width="18" height="8" aria-hidden>
                <line
                  x1="0"
                  x2="18"
                  y1="4"
                  y2="4"
                  stroke={s.truth ? "var(--chart-truth)" : s.color}
                  strokeWidth={s.truth ? 1.5 : 2.5}
                  strokeDasharray={s.truth ? "4 4" : s.dash?.join(" ")}
                />
              </svg>
              {s.label}
            </span>
          ))}
          {unit && <span className="ml-auto text-ink-3">{unit}</span>}
        </figcaption>
      )}
      <div className="relative min-h-0 flex-1">
        <canvas
          ref={canvasRef}
          className="absolute inset-0 size-full"
          onPointerMove={(event) => {
            const g = geometryRef.current;
            if (!g) return;
            const rect = event.currentTarget.getBoundingClientRect();
            const px = Math.min(g.x1, Math.max(g.x0, event.clientX - rect.left));
            const t = g.t0 + ((px - g.x0) / (g.x1 - g.x0)) * (g.t1 - g.t0);
            setHover({ x: px, t });
            cursor?.set(t, origin);
          }}
          onPointerLeave={() => {
            setHover(null);
            cursor?.set(null, origin);
          }}
        />
        {hover && hoverValues && hoverValues.length > 0 && (
          <div
            data-chart-tip={hover.shared ? "shared" : "own"}
            className="pointer-events-none absolute top-1 z-10 rounded-panel border border-line-strong bg-raised px-3 py-2 text-meta text-ink shadow-float"
            style={
              hover.x > (geometryRef.current?.x1 ?? 0) * 0.6
                ? { right: `calc(100% - ${hover.x - 10}px)` }
                : { left: hover.x + 10 }
            }
          >
            <div className="readout text-ink-2">{formatClock(hoverValues[0].p.t)}</div>
            {hoverValues.map(({ s, p }) => (
              <div key={s.id} className="flex items-center gap-2 whitespace-nowrap">
                <span
                  className="size-2 rounded-full"
                  style={s.truth ? { border: "1.5px solid var(--chart-truth)" } : { background: s.color }}
                />
                <span className="text-ink-2">{s.label}</span>
                <span className="readout ml-auto pl-3 text-ink">
                  {format ? format(p.v) : defaultFormat(p.v, spanRef.current / 10)}
                  {unit ? ` ${unit}` : ""}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </figure>
  );
}
