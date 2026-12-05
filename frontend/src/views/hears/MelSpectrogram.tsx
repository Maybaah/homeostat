import { useCallback, useEffect, useMemo, useRef } from "react";
import { useChartTokens } from "@/design/tokens";
import { MEL_BANDS } from "@/lib/audio";
import { cn } from "@/lib/utils";
import { useCanvas, type CanvasFrame } from "@/primitives";
import { buildRamp, rampStops } from "../senses/ramp";
import { melBus } from "./audioSession";

const FLOOR = -6.9;
const MIN_CEILING = 0.5;

export function MelSpectrogram({ seconds = 8, axis = true, className }: { seconds?: number; axis?: boolean; className?: string }) {
  const cols = seconds * 100;
  const tokens = useChartTokens();
  const ramp = useMemo(() => buildRamp(tokens.well, tokens.domain.sound, tokens.ink), [tokens]);
  const ringRef = useRef<{ levels: Uint8Array; canvas: HTMLCanvasElement; position: number; count: number; ceiling: number } | null>(null);

  const paintColumn = useCallback(
    (ring: NonNullable<typeof ringRef.current>, column: number) => {
      const ctx = ring.canvas.getContext("2d");
      if (!ctx) return;
      const image = ctx.createImageData(1, MEL_BANDS);
      const pixels = new Uint32Array(image.data.buffer);
      for (let band = 0; band < MEL_BANDS; band += 1) pixels[MEL_BANDS - 1 - band] = ramp[ring.levels[column * MEL_BANDS + band]];
      ctx.putImageData(image, column, 0);
    },
    [ramp],
  );

  useEffect(() => {
    let ring = ringRef.current;
    if (!ring || ring.canvas.width !== cols) {
      const canvas = document.createElement("canvas");
      canvas.width = cols;
      canvas.height = MEL_BANDS;
      ring = ringRef.current = { levels: new Uint8Array(cols * MEL_BANDS), canvas, position: 0, count: 0, ceiling: MIN_CEILING };
    }
    const current = ring;
    for (let column = 0; column < cols; column += 1) paintColumn(current, column);
    return melBus.on((frame) => {
      let peak = FLOOR;
      for (let band = 0; band < MEL_BANDS; band += 1) if (frame[band] > peak) peak = frame[band];
      current.ceiling = Math.max(MIN_CEILING, peak, current.ceiling - 0.002);
      const span = current.ceiling - FLOOR;
      for (let band = 0; band < MEL_BANDS; band += 1) {
        current.levels[current.position * MEL_BANDS + band] = Math.round(Math.min(1, Math.max(0, (frame[band] - FLOOR) / span)) * 255);
      }
      paintColumn(current, current.position);
      current.position = (current.position + 1) % cols;
      current.count += 1;
    });
  }, [cols, paintColumn]);

  const draw = useCallback(
    ({ ctx, width, height }: CanvasFrame) => {
      const ring = ringRef.current;
      if (!ring) return;
      const scale = width / cols;
      const older = cols - ring.position;
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(ring.canvas, ring.position, 0, older, MEL_BANDS, 0, 0, older * scale, height);
      if (ring.position > 0) ctx.drawImage(ring.canvas, 0, 0, ring.position, MEL_BANDS, older * scale, 0, ring.position * scale, height);
    },
    [cols],
  );

  const canvasRef = useCanvas(draw, true);

  return (
    <figure className={cn("flex h-full min-h-0 flex-col gap-1", className)} aria-label={`Mel spectrogram of the last ${seconds} seconds, newest on the right`}>
      <div className="relative min-h-0 flex-1 overflow-hidden rounded-[3px] border border-line">
        <canvas ref={canvasRef} className="absolute inset-0 size-full" />
        {axis && (
          <>
            <span className="readout absolute top-1 left-1 rounded-[2px] bg-well/80 px-1 text-meta text-ink-2">7.5 kHz</span>
            <span className="readout absolute bottom-1 left-1 rounded-[2px] bg-well/80 px-1 text-meta text-ink-2">125 Hz</span>
          </>
        )}
      </div>
      <figcaption className="flex items-center justify-between gap-2 text-meta text-ink-3">
        <span className="truncate">64 mel bands</span>
        <span className="flex shrink-0 items-center gap-1.5">
          <span aria-label="quiet">−</span>
          <span className="flex h-2.5 overflow-hidden rounded-[2px] border border-line">
            {rampStops("var(--sound)").map((background) => (
              <span key={background} className="w-1.5" style={{ background }} />
            ))}
          </span>
          <span aria-label="loud">+</span>
        </span>
      </figcaption>
    </figure>
  );
}
