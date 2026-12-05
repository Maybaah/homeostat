import { useEffect, useRef, type RefObject } from "react";
import { readChartTokens, type ChartTokens } from "@/design/tokens";
import { useTheme } from "@/design/theme";

export type CanvasFrame = {
  ctx: CanvasRenderingContext2D;
  width: number;
  height: number;
  tokens: ChartTokens;
};

export type CanvasDraw = (frame: CanvasFrame) => void;

/**
 * Sizes a canvas to its box at device resolution and calls `draw` on resize, theme change,
 * when `draw` changes and, with `animate`, on every animation frame.
 */
export function useCanvas(draw: CanvasDraw, animate = false): RefObject<HTMLCanvasElement | null> {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const drawRef = useRef(draw);
  const frameRef = useRef<Omit<CanvasFrame, "ctx"> | null>(null);
  const theme = useTheme((s) => s.theme);
  drawRef.current = draw;

  const paint = () => {
    const canvas = ref.current;
    const frame = frameRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !frame || !ctx || frame.width === 0 || frame.height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, frame.width, frame.height);
    drawRef.current({ ctx, ...frame });
  };

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const measure = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const width = Math.floor(rect.width);
      const height = Math.floor(rect.height);
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
      frameRef.current = { width, height, tokens: readChartTokens() };
      paint();
    };
    const observer = new ResizeObserver(measure);
    observer.observe(canvas);
    measure();
    void document.fonts?.ready.then(measure);
    return () => observer.disconnect();
  }, [theme]);

  useEffect(() => {
    if (animate) return;
    paint();
  });

  useEffect(() => {
    if (!animate) return;
    let raf = 0;
    const loop = () => {
      paint();
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [animate]);

  return ref;
}
