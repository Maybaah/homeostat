import type { CsiWindow } from "@hackathon418/shared";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { useChartTokens } from "@/design/tokens";
import { useCanvas, type CanvasFrame } from "@/primitives";
import { buildRamp, rampStops } from "./ramp";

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

  const draw = useCallback(({ ctx, width, height }: CanvasFrame) => {
    const state = stateRef.current;
    const buffer = bufferRef.current;
    if (!buffer || state.windows.length === 0) return;
    const block = width / (SLOTS - 1);
    const k = Math.min(1, (performance.now() - state.arrivedAt) / state.interval);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(buffer, 0, 0, buffer.width, buffer.height, -k * block, 0, block * SLOTS, height);
  }, []);

  const canvasRef = useCanvas(draw, true);
  const seconds = win ? Math.round(win.samples / win.sampleRateHz) : 4;

  return (
    <figure className="flex h-full min-h-0 flex-col gap-1" aria-label="Wi-Fi channel state amplitude, subcarrier by time, newest on the right">
      <div className="relative min-h-0 flex-1 overflow-hidden rounded-[3px] border border-line">
        <canvas ref={canvasRef} className="absolute inset-0 size-full" />
        {!win && <p className="absolute inset-0 grid place-items-center px-3 text-center text-label text-ink-2">Waiting for the first CSI window from this room.</p>}
      </div>
      <figcaption className="flex items-center justify-between gap-2 text-meta text-ink-3">
        <span className="truncate">
          {win ? `${win.subcarriers} subcarriers, ${seconds} s windows` : "subcarrier by time"}
        </span>
        <span className="flex shrink-0 items-center gap-1.5">
          <span aria-label="low amplitude">−</span>
          <span className="flex h-2.5 overflow-hidden rounded-[2px] border border-line">
            {rampStops("var(--radio)").map((background) => (
              <span key={background} className="w-3" style={{ background }} />
            ))}
          </span>
          <span aria-label="high amplitude">+</span>
        </span>
      </figcaption>
    </figure>
  );
}
