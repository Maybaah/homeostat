import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";
import type { TourSpot } from "./beats";

type Box = { top: number; left: number; width: number; height: number };
type Found = { box: Box; label: string };

const PAD = 5;
const POLL_MS = 150;

function visibleBox(name: string): { box: Box; element: HTMLElement } | null {
  for (const element of document.querySelectorAll<HTMLElement>(`[data-tour="${name}"]`)) {
    const r = element.getBoundingClientRect();
    if (r.width >= 2 && r.height >= 2) return { box: { top: r.top, left: r.left, width: r.width, height: r.height }, element };
  }
  return null;
}

// An anchor may name several elements joined by "+": the spotlight then frames all of them together.
function measure(anchor: string, reveal: boolean): Box | null {
  let top = Infinity;
  let left = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  for (const name of anchor.split("+")) {
    const hit = visibleBox(name);
    if (!hit) continue;
    if (reveal && (hit.box.top < 0 || hit.box.top + hit.box.height > window.innerHeight)) hit.element.scrollIntoView({ block: "nearest", inline: "nearest" });
    top = Math.min(top, hit.box.top);
    left = Math.min(left, hit.box.left);
    right = Math.max(right, hit.box.left + hit.box.width);
    bottom = Math.max(bottom, hit.box.top + hit.box.height);
  }
  if (!Number.isFinite(top)) return null;
  const t = Math.max(0, top - PAD);
  const l = Math.max(0, left - PAD);
  return { top: t, left: l, width: Math.min(window.innerWidth, right + PAD) - l, height: Math.min(window.innerHeight, bottom + PAD) - t };
}

const same = (a: Box, b: Box): boolean =>
  Math.abs(a.top - b.top) < 0.5 && Math.abs(a.left - b.left) < 0.5 && Math.abs(a.width - b.width) < 0.5 && Math.abs(a.height - b.height) < 0.5;

function useSpot(spots: TourSpot[]): Found | null {
  const [found, setFound] = useState<Found | null>(null);
  const revealed = useRef<string | null>(null);

  useEffect(() => {
    revealed.current = null;
    const read = () => {
      for (const spot of spots) {
        const box = measure(spot.anchor, revealed.current !== spot.anchor);
        if (!box) continue;
        revealed.current = spot.anchor;
        setFound((current) => (current && current.label === spot.label && same(current.box, box) ? current : { box, label: spot.label }));
        return;
      }
      setFound(null);
    };
    read();
    const timer = window.setInterval(read, POLL_MS);
    window.addEventListener("resize", read);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("resize", read);
    };
  }, [spots]);

  return found;
}

const GLIDE = "transition-[top,left,width,height] duration-240 ease-instrument";

export function Spotlight({ spots }: { spots: TourSpot[] }) {
  const found = useSpot(spots);
  if (!found) return null;
  const { box, label } = found;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const bottom = box.top + box.height;
  const right = box.left + box.width;
  const above = box.top >= 34;
  const fromRight = box.left > vw * 0.6;

  return createPortal(
    <div className="pointer-events-none fixed inset-0 z-40" aria-hidden data-tour-spotlight={label}>
      <div className={cn("absolute bg-black/35", GLIDE)} style={{ top: 0, left: 0, width: vw, height: box.top }} />
      <div className={cn("absolute bg-black/35", GLIDE)} style={{ top: bottom, left: 0, width: vw, height: Math.max(0, vh - bottom) }} />
      <div className={cn("absolute bg-black/35", GLIDE)} style={{ top: box.top, left: 0, width: box.left, height: box.height }} />
      <div className={cn("absolute bg-black/35", GLIDE)} style={{ top: box.top, left: right, width: Math.max(0, vw - right), height: box.height }} />
      <div className={cn("absolute rounded-panel border-2 border-ink", GLIDE)} style={box} />
      <div
        className={cn("absolute", GLIDE, above ? "-translate-y-full" : "translate-y-0", fromRight && "-translate-x-full")}
        style={{ top: above ? box.top + 2 : box.top + 8, left: fromRight ? right - (above ? 0 : 8) : box.left + (above ? 0 : 8), width: "max-content" }}
      >
        <span className={cn("block bg-ink px-2.5 py-1 text-label font-semibold whitespace-nowrap text-ink-inverse", above ? "rounded-t-[3px]" : "rounded-tag")}>{label}</span>
      </div>
    </div>,
    document.body,
  );
}
