import { animate, MotionConfig, stagger, useReducedMotion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { prefersReducedMotion, useSettings } from "@/app/settings";

export const DURATION = { feedback: 0.12, layout: 0.24, data: 0.48 } as const;
export const EASE = [0.2, 0, 0, 1] as const;
export const STAGGER_STEP = 0.06;

export const layoutTransition = { duration: DURATION.layout, ease: EASE } as const;
export const dataTransition = { duration: DURATION.data, ease: EASE } as const;

export const listItem = {
  initial: { opacity: 0, y: 6 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0 },
  transition: layoutTransition,
} as const;

export function MotionRoot({ children }: { children: ReactNode }) {
  const motion = useSettings((s) => s.motion);
  return (
    <MotionConfig reducedMotion={motion === "system" ? "user" : motion === "reduced" ? "always" : "never"} transition={layoutTransition}>
      {children}
    </MotionConfig>
  );
}

export function useMotionOff(): boolean {
  const system = useReducedMotion();
  const motion = useSettings((s) => s.motion);
  return motion === "system" ? system === true : motion === "reduced";
}

/**
 * Staggers the panels of a view in once, when the view mounts: reading order, 60 ms apart.
 * Panels opt in with `data-enter`; anything mounted later appears without the sequence.
 */
export function useEnterSequence(root: RefObject<HTMLElement | null>, key: string): void {
  useLayoutEffect(() => {
    const host = root.current;
    if (!host || prefersReducedMotion()) return;
    let items = Array.from(host.querySelectorAll<HTMLElement>("[data-enter]")).filter((el) => !el.parentElement?.closest("[data-enter]"));
    if (items.length < 2) {
      let scope: Element = host;
      while (scope.children.length === 1) scope = scope.children[0];
      items = Array.from(scope.children).filter((el): el is HTMLElement => el instanceof HTMLElement);
    }
    if (items.length === 0) return;
    const placed = items
      .map((el) => ({ el, rect: el.getBoundingClientRect() }))
      .sort((a, b) => (Math.abs(a.rect.top - b.rect.top) > 24 ? a.rect.top - b.rect.top : a.rect.left - b.rect.left))
      .slice(0, 14)
      .map((p) => p.el);
    const controls = animate(placed, { opacity: [0, 1], y: [8, 0] }, { duration: DURATION.layout, ease: EASE, delay: stagger(STAGGER_STEP) });
    const settle = () => {
      for (const el of placed) {
        el.style.opacity = "";
        el.style.transform = "";
      }
    };
    void controls.then(settle);
    return () => {
      controls.complete();
      settle();
    };
  }, [root, key]);
}

function magnitude(value: number): number {
  return value === 0 ? 0 : Math.floor(Math.log10(Math.abs(value)));
}

export type RollProps = {
  value: number;
  format: (value: number) => ReactNode;
  /** Changes smaller than this step straight to the new value. */
  threshold?: number;
  /** Tween only when the order of magnitude changes (mains watts), otherwise step. */
  onMagnitude?: boolean;
  className?: string;
};

/** A figure that rolls to a new value over 480 ms and settles. It never chases a 2 Hz stream. */
export function Roll({ value, format, threshold = 0, onMagnitude = false, className }: RollProps) {
  const off = useMotionOff();
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  const formatRef = useRef(format);
  formatRef.current = format;

  useEffect(() => {
    const start = from.current;
    from.current = value;
    const small = Math.abs(value - start) <= threshold || (onMagnitude && magnitude(value) === magnitude(start));
    if (off || small || !Number.isFinite(start) || !Number.isFinite(value)) {
      setShown(value);
      return;
    }
    const controls = animate(start, value, { duration: DURATION.data, ease: EASE, onUpdate: setShown });
    return () => controls.stop();
  }, [value, off, threshold, onMagnitude]);

  return className ? <span className={className}>{formatRef.current(shown)}</span> : <>{formatRef.current(shown)}</>;
}

/** True for one 480 ms window after `signal` changes: lets a row flash once when a reading arrives. */
export function useFlash(signal: unknown, ms = 480): boolean {
  const [on, setOn] = useState(false);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    setOn(true);
    const timer = window.setTimeout(() => setOn(false), ms);
    return () => window.clearTimeout(timer);
  }, [signal, ms]);
  return on;
}
