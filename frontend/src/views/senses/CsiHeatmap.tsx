import type { CsiWindow } from "@hackathon418/shared";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { useChartTokens } from "@/design/tokens";
import { formatClock, parseTime } from "@/lib/format";
import { useCanvas, type CanvasFrame } from "@/primitives";
import { buildRamp, rampStops } from "./ramp";
import { pretty, sensesCursor } from "./state";

const ORIGIN = "csi-heatmap";

function amplitudeText(value: number): string {
  return Math.abs(value) >= 100 ? Math.round(value).toString() : value.toFixed(2);
}

const SLOTS = 4;
const COLS = 120;
const ROWS = 64;

function paintWindow(image: ImageData, slot: number, win: CsiWindow, ramp: Uint32Array) {
  const pixels = new Uint32Array(image.data.buffer);
  const rows = win.amplitude.length;
  const cols = win.amplitude[0]?.length ?? 0;
  if (rows === 0 || cols === 0) return;
  let lo = Infinity;
  let hi = -Infinity;
  for (const row of win.amplitude) {
    for (const v of row) {
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
  }
  const span = hi - lo || 1;
  for (let y = 0; y < ROWS; y += 1) {
    const row = win.amplitude[Math.min(rows - 1, Math.floor(((ROWS - 1 - y) / ROWS) * rows))];
    for (let x = 0; x < COLS; x += 1) {
      const v = row[Math.min(cols - 1, Math.floor((x / COLS) * cols))];
      pixels[y * SLOTS * COLS + slot * COLS + x] = ramp[Math.round(Math.min(1, Math.max(0, (v - lo) / span)) * 255)];
    }
  }
}

export function CsiHeatmap({ window: win }: { window?: CsiWindow }) {
  const tokens = useChartTokens();
  const ramp = useMemo(() => buildRamp(tokens.well, tokens.domain.radio, tokens.ink), [tokens]);
  const bufferRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef({ windows: [] as CsiWindow[], arrivedAt: 0, interval: 1000 });

  useEffect(() => {
    const state = stateRef.current;
    if (win && state.windows[state.windows.length - 1]?.id !== win.id) {
      const now = performance.now();
      state.interval = state.arrivedAt ? Math.min(3000, Math.max(400, now - state.arrivedAt)) : 600;
      state.arrivedAt = now;
      state.windows = [...state.windows, win].slice(-SLOTS);
    }
    const buffer = (bufferRef.current ??= document.createElement("canvas"));
    buffer.width = SLOTS * COLS;
    buffer.height = ROWS;
    const ctx = buffer.getContext("2d");
    if (!ctx) return;
    const image = ctx.createImageData(SLOTS * COLS, ROWS);
    const first = SLOTS - state.windows.length;
    state.windows.forEach((w, i) => paintWindow(image, first + i, w, ramp));
    ctx.putImageData(image, 0, 0);
  }, [win, ramp]);

  const pointerRef = useRef<{ x: number; y: number } | null>(null);
  const tipRef = useRef<HTMLDivElement | null>(null);
  const tipText = useRef("");

  useEffect(() => () => sensesCursor.set(null, ORIGIN), []);

  const draw = useCallback(({ ctx, width, height, tokens: frameTokens }: CanvasFrame) => {
    const state = stateRef.current;
    const buffer = bufferRef.current;
    const tip = tipRef.current;
    if (!buffer || state.windows.length === 0) {
      if (tip) tip.style.display = "none";
      return;
    }
    const block = width / (SLOTS - 1);
    const k = Math.min(1, (performance.now() - state.arrivedAt) / state.interval);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(buffer, 0, 0, buffer.width, buffer.height, -k * block, 0, block * SLOTS, height);

    const first = SLOTS - state.windows.length;
    const pointer = pointerRef.current;
    const shared = sensesCursor.get();
    let index = -1;
    let text = "";
    let anchor = 0;
    if (pointer) {
      index = Math.floor(pointer.x / block + k) - first;
      const w = state.windows[index];
      if (w) {
        const rows = w.amplitude.length;
        const cols = w.amplitude[0]?.length ?? 0;
        const row = Math.min(rows - 1, Math.max(0, Math.floor((1 - pointer.y / height) * rows)));
        const col = Math.min(cols - 1, Math.max(0, Math.floor((pointer.x / block + k - first - index) * cols)));
        const activity = w.inference.activity;
        sensesCursor.set(parseTime(w.t), ORIGIN);
        text = `${formatClock(w.t)}\nsubcarrier ${row + 1}\namplitude ${amplitudeText(w.amplitude[row]?.[col] ?? 0)}\n${pretty(activity.label)} ${(activity.probs[activity.label] ?? 0).toFixed(2)}`;
        anchor = pointer.x;
        ctx.strokeStyle = frameTokens.ink;
        ctx.lineWidth = 1;
        ctx.globalAlpha = 0.6;
        ctx.beginPath();
        ctx.moveTo(0, Math.round(pointer.y) + 0.5);
        ctx.lineTo(width, Math.round(pointer.y) + 0.5);
        ctx.stroke();
        ctx.globalAlpha = 1;
      } else index = -1;
    } else if (shared && shared.origin !== ORIGIN) {
      const times = state.windows.map((w) => parseTime(w.t));
      const gap = times.length > 1 ? (times[times.length - 1] - times[0]) / (times.length - 1) : 4000;
      if (shared.t < times[0] - gap) {
        text = `${formatClock(shared.t)}\nolder than\nthese windows`;
        anchor = 0;
      } else {
        index = times.reduce((best, t, i) => (Math.abs(t - shared.t) < Math.abs(times[best] - shared.t) ? i : best), 0);
        const w = state.windows[index];
        const activity = w.inference.activity;
        text = `${formatClock(w.t)}\n${pretty(activity.label)} ${(activity.probs[activity.label] ?? 0).toFixed(2)}\npresence ${w.inference.presence.prob.toFixed(2)}`;
        anchor = (first + index - k + 0.5) * block;
      }
    }
    if (index >= 0) {
      ctx.strokeStyle = frameTokens.ink;
      ctx.lineWidth = 1.5;
      ctx.strokeRect((first + index - k) * block + 0.75, 0.75, block - 1.5, height - 1.5);
    }
    if (tip) {
      if (!text) tip.style.display = "none";
      else {
        if (tipText.current !== text) {
          tipText.current = text;
          tip.textContent = text;
        }
        tip.style.display = "block";
        const flip = anchor > width * 0.5;
        tip.style.left = flip ? "4px" : "auto";
        tip.style.right = flip ? "auto" : "4px";
      }
    }
  }, []);

  const canvasRef = useCanvas(draw, true);
  const seconds = win ? Math.round(win.samples / win.sampleRateHz) : 4;

  return (
    <figure className="flex h-full min-h-0 flex-col gap-1" aria-label="Wi-Fi channel state amplitude, subcarrier by time, newest on the right">
      <div className="relative min-h-0 flex-1 overflow-hidden rounded-[3px] border border-line">
        <canvas
          ref={canvasRef}
          className="absolute inset-0 size-full"
          onPointerMove={(event) => {
            const rect = event.currentTarget.getBoundingClientRect();
            pointerRef.current = { x: event.clientX - rect.left, y: event.clientY - rect.top };
          }}
          onPointerLeave={() => {
            pointerRef.current = null;
            sensesCursor.set(null, ORIGIN);
          }}
        />
        <div
          ref={tipRef}
          data-csi-tip
          className="readout pointer-events-none absolute top-1 z-10 hidden rounded-panel border border-line-strong bg-raised px-2 py-1.5 text-meta leading-snug whitespace-pre text-ink shadow-float"
        />
        {!win && <p className="absolute inset-0 grid place-items-center px-3 text-center text-label text-ink-2">Waiting for the first CSI window from this room.</p>}
      </div>
      <figcaption className="flex items-center justify-between gap-2 text-meta text-ink-3">
        <span className="truncate">
          {win ? `${win.subcarriers} subcarriers, ${seconds} s` : "subcarrier by time"}
        </span>
        <span className="flex shrink-0 items-center gap-1.5">
          <span aria-label="low amplitude">−</span>
          <span className="flex h-2.5 overflow-hidden rounded-[2px] border border-line">
            {rampStops("var(--radio)").map((background) => (
              <span key={background} className="w-1.5" style={{ background }} />
            ))}
          </span>
          <span aria-label="high amplitude">+</span>
        </span>
      </figcaption>
    </figure>
  );
}
