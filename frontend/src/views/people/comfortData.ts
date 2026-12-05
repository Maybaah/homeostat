import type { ComfortDecisionDetail, ComfortDimension, ComfortResponse } from "@hackathon418/shared";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { engine, useAllComfort, useConnection } from "@/data";

export const DIMENSIONS: { id: ComfortDimension; label: string; noun: string }[] = [
  { id: "temperature", label: "Temperature", noun: "temperature" },
  { id: "light", label: "Light", noun: "light" },
  { id: "volume", label: "Volume", noun: "volume" },
];

export const CLOTHES = [
  { label: "T-shirt", clo: 0.5 },
  { label: "shirt", clo: 0.6 },
  { label: "jumper", clo: 0.8 },
  { label: "hoodie", clo: 1.0 },
] as const;

export const percent = (v: number): number => (Math.abs(v) <= 1.5 ? v * 100 : v);

export function formatTarget(value: number, unit: string): string {
  return unit === "%" ? `${Math.round(value)}%` : `${value.toFixed(1)}${unit}`;
}

export function formatDelta(value: number, unit: string): string {
  const sign = value > 0 ? "+" : value < 0 ? "−" : "±";
  const abs = Math.abs(value);
  return unit === "%" ? `${sign}${Math.round(abs)}%` : `${sign}${abs.toFixed(1)}${unit}`;
}

export function useComfortDetail(): { decisions: ComfortDecisionDetail[]; refresh: () => void } {
  const stored = useAllComfort();
  const { kind } = useConnection();
  const [fetched, setFetched] = useState<ComfortDecisionDetail[] | null>(null);
  const alive = useRef(true);

  const refresh = useCallback(() => {
    if (!engine.supports("GET", "/comfort")) return;
    engine
      .get<ComfortResponse>("/comfort")
      .then((response) => {
        if (alive.current) setFetched(response.decisions);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    alive.current = true;
    setFetched(null);
    if (kind === null) return;
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => {
      alive.current = false;
      clearInterval(timer);
    };
  }, [kind, refresh]);

  const decisions = useMemo(() => fetched ?? Object.values(stored), [fetched, stored]);
  return { decisions, refresh };
}

const easeOut = (k: number): number => 1 - Math.pow(1 - k, 3);

export function useTweenMap(targets: Record<string, number>, ms = 480): Record<string, number> {
  const [shown, setShown] = useState(targets);
  const current = useRef(targets);
  const key = Object.entries(targets)
    .map(([k, v]) => `${k}:${v}`)
    .join("|");
  useEffect(() => {
    const from = current.current;
    const reduce = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      current.current = targets;
      setShown(targets);
      return;
    }
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const k = easeOut(Math.min(1, (now - start) / ms));
      const next: Record<string, number> = {};
      for (const [id, to] of Object.entries(targets)) next[id] = from[id] === undefined ? to : from[id] + (to - from[id]) * k;
      current.current = next;
      setShown(next);
      if (k < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ms]);
  return shown;
}
