import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";
import type { TourSpot } from "./beats";

type Box = { top: number; left: number; width: number; height: number };
type Found = { box: Box; label: string };

const PAD = 5;
const POLL_MS = 150;

const CLIPS = /(auto|scroll|hidden|clip)/;

// The part of an element that is really on screen: its box cut by every clipping ancestor and by the viewport.
function shownBox(element: HTMLElement): Box | null {
  const r = element.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return null;
  let top = Math.max(0, r.top);
  let left = Math.max(0, r.left);
  let right = Math.min(window.innerWidth, r.right);
  let bottom = Math.min(window.innerHeight, r.bottom);
  for (let node = element.parentElement; node && node !== document.body; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (!CLIPS.test(style.overflowX + style.overflowY)) continue;
    const c = node.getBoundingClientRect();
    top = Math.max(top, c.top);
    left = Math.max(left, c.left);
    right = Math.min(right, c.right);
    bottom = Math.min(bottom, c.bottom);
  }
  const width = right - left;
  const height = bottom - top;
  if (width < 24 || height < 24 || width * height < r.width * r.height * 0.35) return null;
  return { top, left, width, height };
}

// Only containers the user could scroll are moved: scrollIntoView would also shift panels that clip their content.
function reveal(element: HTMLElement): void {
  for (let node = element.parentElement; node && node !== document.body; node = node.parentElement) {
    if (node.scrollHeight <= node.clientHeight + 1 || !/(auto|scroll)/.test(getComputedStyle(node).overflowY)) continue;
    const r = element.getBoundingClientRect();
    const c = node.getBoundingClientRect();
    if (r.top < c.top) node.scrollTop += r.top - c.top - 8;
    else if (r.bottom > c.bottom) node.scrollTop += Math.min(r.top - c.top - 8, r.bottom - c.bottom + 8);
  }
}

// An anchor may name several elements joined by "+": the spotlight then frames all of them together.
function measure(anchor: string, mayReveal: boolean): Box | null {
  let top = Infinity;
  let left = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  for (const name of anchor.split("+")) {
    for (const element of document.querySelectorAll<HTMLElement>(`[data-tour="${name}"]`)) {
      let box = shownBox(element);
      if (!box && mayReveal) {
        reveal(element);
        box = shownBox(element);
      }
      if (!box) continue;
      top = Math.min(top, box.top);
      left = Math.min(left, box.left);
      right = Math.max(right, box.left + box.width);
      bottom = Math.max(bottom, box.top + box.height);
      break;
    }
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

  useEffect(() => {
    const tried = new Set<string>();
    const read = () => {
      for (const spot of spots) {
        const box = measure(spot.anchor, !tried.has(spot.anchor));
        if (document.querySelector(`[data-tour="${spot.anchor.split("+")[0]}"]`)) tried.add(spot.anchor);
        if (!box) continue;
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
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const fromRight = box.left + (label.length * 0.62 + 1.5) * rem > vw;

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
