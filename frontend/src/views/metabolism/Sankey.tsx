import type { FlowGraph } from "@hackathon418/shared";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ChartTokens } from "@/design/tokens";
import { useCanvas, type CanvasFrame } from "@/primitives";
import { layoutFlows, WATER_KW_PER_LPM, type CarrierGroup, type LaidLink, type LaidNode, type Layout } from "./sankeyLayout";

type LiveNode = LaidNode & { bornAt: number; dying: boolean };
type LiveLink = LaidLink & { dying: boolean; seed: number };
type Hover = { x: number; y: number; title: string; lines: string[] };

const NEW_MS = 8000;
const SETTLE_MS = 150;
const NEW_MIN_KW = 0.25;

function formatFlow(value: number, unit: string): string {
  if (unit === "kW") return value >= 10 ? `${value.toFixed(1)} kW` : value >= 1 ? `${value.toFixed(2)} kW` : `${Math.round(value * 1000)} W`;
  return `${value.toFixed(1)} ${unit}`;
}

function totalsText(node: LaidNode): string {
  return Object.entries(node.totals)
    .map(([unit, value]) => formatFlow(value ?? 0, unit))
    .join(" + ");
}

function groupColor(tokens: ChartTokens, group: CarrierGroup | null): string {
  return group ? tokens.domain[group] : tokens.ink2;
}

function bezier(link: LaidLink, t: number): { x: number; y: number } {
  const mx = (link.x0 + link.x1) / 2;
  const u = 1 - t;
  const x = u * u * u * link.x0 + 3 * u * u * t * mx + 3 * u * t * t * mx + t * t * t * link.x1;
  const y = u * u * u * link.y0 + 3 * u * u * t * link.y0 + 3 * u * t * t * link.y1 + t * t * t * link.y1;
  return { x, y };
}

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return (h >>> 0) / 4294967295;
}

export type SankeyProps = {
  graph: FlowGraph | null;
  enabled: Record<CarrierGroup, boolean>;
  onScale?: (pxPerKw: number) => void;
  onNewNodes?: (ids: string[]) => void;
};

const SHORT_LABELS: [RegExp, string][] = [
  [/^always-on.*/i, "Always-on"],
  [/^washing machine$/i, "Washer"],
  [/^hot water cylinder$/i, "Cylinder"],
  [/^electric (.+)$/i, "$1"],
  [/^(.+) room$/i, "$1"],
];

// A narrow column gets the housemate's short word for the thing before any ellipsis.
function shortLabel(label: string): string {
  for (const [pattern, short] of SHORT_LABELS) {
    if (pattern.test(label)) {
      const next = label.replace(pattern, short);
      return next.charAt(0).toUpperCase() + next.slice(1);
    }
  }
  return label;
}

export function Sankey({ graph, enabled, onScale, onNewNodes }: SankeyProps) {
  const nodes = useRef(new Map<string, LiveNode>());
  const links = useRef(new Map<string, LiveLink>());
  const target = useRef<Layout>({ nodes: [], links: [], pxPerKw: 0 });
  const size = useRef({ width: 0, height: 0, rem: 16 });
  const seeded = useRef(false);
  const known = useRef<Set<string> | null>(null);
  const lastFrame = useRef(0);
  const pointer = useRef<{ x: number; y: number } | null>(null);
  const [hover, setHover] = useState<Hover | null>(null);
  const [sizeKey, setSizeKey] = useState("");
  const reduced = useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);

  useEffect(() => {
    const { width, height, rem } = size.current;
    if (!graph || width === 0) return;
    const labelRoom = 11 * rem;
    const layout = layoutFlows(
      graph,
      enabled,
      { left: 2, right: width - labelRoom, top: 0.5 * rem, bottom: height - 0.5 * rem },
      Math.round(0.6 * rem),
      Math.round(0.85 * rem),
    );
    target.current = layout;
    onScale?.(layout.pxPerKw);
    const now = performance.now();
    const born: string[] = [];
    const strength = new Map<string, number>();
    for (const link of graph.links) {
      const kw = link.unit === "kW" ? link.value : link.value * WATER_KW_PER_LPM;
      strength.set(link.target, (strength.get(link.target) ?? 0) + kw);
    }
    const active = new Set([...strength].filter(([id, kw]) => kw >= NEW_MIN_KW && id !== "appl:other").map(([id]) => id));
    const before = known.current;
    known.current = active;

    const seenNodes = new Set<string>();
    for (const node of layout.nodes) {
      seenNodes.add(node.id);
      const live = nodes.current.get(node.id);
      if (!live || live.dying) {
        const mid = (node.y0 + node.y1) / 2;
        const fresh = before !== null && active.has(node.id) && !before.has(node.id) && node.kind === "appliance";
        if (fresh) born.push(node.id);
        nodes.current.set(node.id, {
          ...node,
          y0: seeded.current ? mid : node.y0,
          y1: seeded.current ? mid : node.y1,
          bornAt: fresh ? now : 0,
          dying: false,
        });
      } else {
        if (before !== null && active.has(node.id) && !before.has(node.id) && node.kind === "appliance") {
          live.bornAt = now;
          born.push(node.id);
        }
        live.label = node.label;
        live.totals = node.totals;
        live.column = node.column;
        live.group = node.group;
      }
    }
    for (const [id, live] of nodes.current) if (!seenNodes.has(id)) live.dying = true;

    const seenLinks = new Set<string>();
    for (const link of layout.links) {
      seenLinks.add(link.key);
      const live = links.current.get(link.key);
      if (!live || live.dying) {
        links.current.set(link.key, { ...link, width: seeded.current ? 0 : link.width, dying: false, seed: hash(link.key) });
      } else {
        live.value = link.value;
        live.unit = link.unit;
      }
    }
    for (const [key, live] of links.current) if (!seenLinks.has(key)) live.dying = true;

    if (layout.nodes.length > 0) seeded.current = true;
    if (born.length > 0) onNewNodes?.(born);
  }, [graph, enabled, sizeKey, onScale, onNewNodes]);

  const draw = ({ ctx, width, height, tokens }: CanvasFrame) => {
    if (size.current.width !== width || size.current.height !== height || size.current.rem !== tokens.rem) {
      size.current = { width, height, rem: tokens.rem };
      queueMicrotask(() => setSizeKey(`${width}x${height}x${tokens.rem}`));
    }
    const now = performance.now();
    const dt = Math.min(100, now - (lastFrame.current || now));
    lastFrame.current = now;
    const k = reduced ? 1 : 1 - Math.exp(-dt / SETTLE_MS);
    const rem = tokens.rem;

    const targetNodes = new Map(target.current.nodes.map((node) => [node.id, node]));
    for (const [id, live] of nodes.current) {
      const goal = targetNodes.get(id);
      if (goal && !live.dying) {
        live.x0 += (goal.x0 - live.x0) * k;
        live.x1 += (goal.x1 - live.x1) * k;
        live.y0 += (goal.y0 - live.y0) * k;
        live.y1 += (goal.y1 - live.y1) * k;
      } else {
        const mid = (live.y0 + live.y1) / 2;
        live.y0 += (mid - live.y0) * k;
        live.y1 += (mid - live.y1) * k;
        if (live.y1 - live.y0 < 0.4) nodes.current.delete(id);
      }
    }
    const targetLinks = new Map(target.current.links.map((link) => [link.key, link]));
    for (const [key, live] of links.current) {
      const goal = targetLinks.get(key);
      if (goal && !live.dying) {
        live.x0 += (goal.x0 - live.x0) * k;
        live.x1 += (goal.x1 - live.x1) * k;
        live.y0 += (goal.y0 - live.y0) * k;
        live.y1 += (goal.y1 - live.y1) * k;
        live.width += (goal.width - live.width) * k;
      } else {
        live.width += (0 - live.width) * k;
        if (live.width < 0.3) links.current.delete(key);
      }
    }

    const liveLinks = [...links.current.values()];
    const liveNodes = [...nodes.current.values()];
    const cursor = pointer.current;
    let hoverLink: LiveLink | null = null;
    let hoverNode: LiveNode | null = null;
    if (cursor) {
      for (const node of liveNodes) {
        if (cursor.x >= node.x0 - 6 && cursor.x <= node.x1 + 6 && cursor.y >= node.y0 - 3 && cursor.y <= node.y1 + 3) hoverNode = node;
      }
      if (!hoverNode) {
        for (const link of liveLinks) {
          if (cursor.x < link.x0 || cursor.x > link.x1) continue;
          let lo = 0;
          let hi = 1;
          for (let i = 0; i < 14; i += 1) {
            const mid = (lo + hi) / 2;
            if (bezier(link, mid).x < cursor.x) lo = mid;
            else hi = mid;
          }
          if (Math.abs(bezier(link, lo).y - cursor.y) <= Math.max(4, link.width / 2 + 2)) hoverLink = link;
        }
      }
    }

    for (const link of liveLinks) {
      const mx = (link.x0 + link.x1) / 2;
      ctx.beginPath();
      ctx.moveTo(link.x0, link.y0);
      ctx.bezierCurveTo(mx, link.y0, mx, link.y1, link.x1, link.y1);
      ctx.strokeStyle = groupColor(tokens, link.group);
      const related = hoverNode ? link.source === hoverNode.id || link.target === hoverNode.id : link === hoverLink;
      ctx.globalAlpha = related ? 0.55 : hoverNode || hoverLink ? 0.16 : 0.3;
      ctx.lineWidth = Math.max(1, link.width);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    const peak = Math.max(0.001, ...liveLinks.map((link) => link.width));
    for (const link of liveLinks) {
      if (link.width < 0.6) continue;
      const length = Math.max(20, link.x1 - link.x0);
      const count = Math.max(1, Math.min(16, Math.round((length / 46) * Math.min(3, 0.6 + link.width / 9))));
      const speed = reduced ? 0 : 14 + 86 * Math.sqrt(link.width / peak);
      ctx.fillStyle = groupColor(tokens, link.group);
      for (let i = 0; i < count; i += 1) {
        const lane = hash(`${link.key}${i}`);
        const t = (((now / 1000) * speed) / length + i / count + link.seed) % 1;
        const point = bezier(link, t);
        const offset = (lane - 0.5) * Math.max(0, link.width - 3);
        ctx.globalAlpha = Math.min(1, Math.min(t, 1 - t) * 8);
        ctx.beginPath();
        ctx.arc(point.x, point.y + offset, link.width > 6 ? 1.8 : 1.4, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;

    const font = Math.round(0.8125 * rem);
    const lineHeight = Math.round(1.1 * rem);
    ctx.textBaseline = "middle";
    const placed: { left: number; right: number; top: number; bottom: number }[] = [];
    const columnX = [...new Set(liveNodes.map((node) => Math.round(node.x0)))].sort((a, b) => a - b);
    const ordered = [...liveNodes].sort((a, b) => Number(b.bornAt > 0) - Number(a.bornAt > 0) || b.y1 - b.y0 - (a.y1 - a.y0));

    for (const node of liveNodes) {
      const h = Math.max(2, node.y1 - node.y0);
      ctx.fillStyle = node.kind === "person" ? tokens.ink : node.kind === "room" ? tokens.ink2 : node.kind === "sink" ? tokens.line : groupColor(tokens, node.group);
      ctx.fillRect(node.x0, node.y0, node.x1 - node.x0, h);
      const fresh = node.bornAt > 0 && now - node.bornAt < NEW_MS;
      if (fresh || node === hoverNode) {
        ctx.strokeStyle = tokens.ink;
        ctx.lineWidth = 2;
        ctx.strokeRect(node.x0 - 2, node.y0 - 2, node.x1 - node.x0 + 4, h + 4);
      }
    }

    for (const node of ordered) {
      const h = node.y1 - node.y0;
      const fresh = node.bornAt > 0 && now - node.bornAt < NEW_MS;
      const forced = fresh || node === hoverNode;
      if (h < 1.5 && !forced) continue;
      const mid = (node.y0 + node.y1) / 2;
      const twoLines = h >= lineHeight * 2 - 2 || forced;
      const top = mid - lineHeight / 2;
      const bottom = mid + lineHeight / 2;
      let x = node.x1 + 0.45 * rem;
      const nextColumn = columnX.find((cx) => cx > node.x1 + 1);
      const room = (nextColumn ?? width) - x - 0.4 * rem - (node.kind === "person" ? 1.7 * rem : 0);
      let name = fresh ? `${node.label} on` : node.label;
      const value = totalsText(node);
      ctx.font = `${fresh ? 700 : 500} ${font}px ${tokens.fontSans}`;
      if (ctx.measureText(name).width > room) {
        const short = shortLabel(node.label);
        if (short !== node.label) name = fresh ? `${short} on` : short;
      }
      while (name.length > 4 && ctx.measureText(name).width > room) name = `${name.slice(0, -2).trimEnd()}…`;
      const nameWidth = ctx.measureText(name).width;
      ctx.font = `400 ${font}px ${tokens.fontMono}`;
      const valueWidth = ctx.measureText(value).width;
      const stacked = twoLines || nameWidth + 0.45 * rem + valueWidth > room;
      if (stacked && !twoLines && !forced) {
        const spare = placed.some((p) => x < p.right && x + room > p.left && top - lineHeight / 2 < p.bottom && bottom + lineHeight / 2 > p.top);
        if (spare) continue;
      }
      const boxHeight = stacked ? lineHeight * 2 : lineHeight;
      const boxTop = Math.max(2, Math.min(height - boxHeight - 2, mid - boxHeight / 2));
      const textWidth = stacked ? Math.max(nameWidth, valueWidth) : nameWidth + 0.45 * rem + valueWidth;
      const box = { left: x - 4, right: x + textWidth + (node.kind === "person" ? 1.7 * rem : 0) + 4, top: boxTop, bottom: boxTop + boxHeight };
      const clash = placed.some((p) => box.left < p.right && box.right > p.left && box.top < p.bottom - 1 && box.bottom > p.top + 1);
      if (clash && !forced) continue;
      placed.push(box);

      if (node.kind === "person") {
        const r = 0.62 * rem;
        const cx = x + r;
        const cy = box.top + boxHeight / 2;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fillStyle = tokens.person(node.id.replace("person:", ""));
        ctx.fill();
        ctx.fillStyle = tokens.well;
        ctx.font = `600 ${font}px ${tokens.fontSans}`;
        ctx.textAlign = "center";
        ctx.fillText(node.label.slice(0, 1).toUpperCase(), cx, cy + 0.5);
        x = cx + r + 0.4 * rem;
      }
      ctx.textAlign = "left";
      ctx.fillStyle = tokens.well;
      ctx.globalAlpha = 0.8;
      ctx.fillRect(x - 3, box.top, textWidth + 6, boxHeight);
      ctx.globalAlpha = 1;
      const quiet = node.kind === "sink";
      ctx.font = `${fresh || node.kind === "person" ? 700 : quiet ? 400 : 500} ${font}px ${tokens.fontSans}`;
      ctx.fillStyle = quiet ? tokens.ink3 : tokens.ink;
      ctx.fillText(name, x, stacked ? box.top + lineHeight / 2 : box.top + boxHeight / 2);
      ctx.font = `400 ${font}px ${tokens.fontMono}`;
      ctx.fillStyle = quiet ? tokens.ink3 : tokens.ink2;
      if (stacked) ctx.fillText(value, x, box.top + lineHeight * 1.5);
      else ctx.fillText(value, x + nameWidth + 0.45 * rem, box.top + boxHeight / 2);
    }

    const next: Hover | null = hoverNode
      ? { x: cursor!.x, y: cursor!.y, title: hoverNode.label, lines: [totalsText(hoverNode)] }
      : hoverLink
        ? {
            x: cursor!.x,
            y: cursor!.y,
            title: `${hoverLink.sourceLabel} to ${hoverLink.targetLabel}`,
            lines: [formatFlow(hoverLink.value, hoverLink.unit)],
          }
        : null;
    if ((next?.title ?? "") !== (hover?.title ?? "") || (next && hover && (Math.abs(next.x - hover.x) > 6 || Math.abs(next.y - hover.y) > 6))) {
      queueMicrotask(() => setHover(next));
    }
  };

  const ref = useCanvas(draw, true);
  const summary = target.current.links;

  return (
    <div
      className="relative size-full min-h-0"
      onMouseMove={(event) => {
        const rect = event.currentTarget.getBoundingClientRect();
        pointer.current = { x: event.clientX - rect.left, y: event.clientY - rect.top };
      }}
      onMouseLeave={() => {
        pointer.current = null;
      }}
    >
      <canvas ref={ref} className="block size-full" role="img" aria-label="Sankey diagram of electricity, heat and water flowing through the house right now" />
      {hover && (
        <div
          className="pointer-events-none absolute z-10 max-w-64 rounded-panel border border-line-strong bg-raised px-3 py-2 text-meta text-ink shadow-float"
          style={{ left: Math.min(hover.x + 14, size.current.width - 200), top: Math.max(0, hover.y - 48) }}
        >
          <span className="block font-semibold">{hover.title}</span>
          {hover.lines.map((line) => (
            <span key={line} className="readout block text-ink-2">
              {line}
            </span>
          ))}
        </div>
      )}
      <div className="sr-only">
        <table>
          <caption>Flows right now</caption>
          <tbody>
            {summary.map((link) => (
              <tr key={link.key} data-flow={link.key}>
                <td>{link.sourceLabel}</td>
                <td>{link.targetLabel}</td>
                <td>{formatFlow(link.value, link.unit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
