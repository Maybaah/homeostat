import type { FlowGraph } from "@hackathon418/shared";
import { useEffect, useRef, useState } from "react";
import type { ChartTokens } from "@/design/tokens";
import { formatMoneyRate, GBP_TARIFF } from "@/lib/format";
import { useMotionOff } from "@/motion";
import { useCanvas, type CanvasFrame } from "@/primitives";
import { layoutFlows, WATER_KW_PER_LPM, type CarrierGroup, type LaidLink, type LaidNode, type Layout } from "./sankeyLayout";

type LiveNode = LaidNode & { bornAt: number; dying: boolean };
type LiveLink = LaidLink & { dying: boolean; seed: number };
type Hover = { x: number; y: number; title: string; lines: string[]; hint?: string };
type TraceSet = { links: Set<string>; nodes: Set<string> };

const NEW_MS = 8000;
const SETTLE_MS = 150;
const NEW_MIN_KW = 0.25;
const TRACE_MS = 50;
const SHARE_NAME: Record<string, string> = { electricity: "electricity", gas: "gas", heat: "heat", water: "water" };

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

// Everything that feeds the seed and everything the seed feeds: the flow from its source to the people it reaches.
function traceFrom(links: LiveLink[], up: string[], down: string[], seed?: LiveLink): TraceSet {
  const set: TraceSet = { links: new Set(seed ? [seed.key] : []), nodes: new Set([...up, ...down]) };
  const walk = (start: string[], from: "target" | "source", to: "target" | "source") => {
    const queue = [...start];
    const seen = new Set(start);
    while (queue.length > 0) {
      const id = queue.pop()!;
      for (const link of links) {
        if (link.dying || link[from] !== id) continue;
        set.links.add(link.key);
        set.nodes.add(link[to]);
        if (!seen.has(link[to])) {
          seen.add(link[to]);
          queue.push(link[to]);
        }
      }
    }
  };
  walk(up, "target", "source");
  walk(down, "source", "target");
  return set;
}

function hitTest(cursor: { x: number; y: number }, liveNodes: LiveNode[], liveLinks: LiveLink[]): { node: LiveNode | null; link: LiveLink | null } {
  let node: LiveNode | null = null;
  let link: LiveLink | null = null;
  for (const n of liveNodes) {
    if (cursor.x >= n.x0 - 6 && cursor.x <= n.x1 + 6 && cursor.y >= n.y0 - 3 && cursor.y <= n.y1 + 3) node = n;
  }
  if (node) return { node, link };
  for (const l of liveLinks) {
    if (cursor.x < l.x0 || cursor.x > l.x1) continue;
    let lo = 0;
    let hi = 1;
    for (let i = 0; i < 14; i += 1) {
      const mid = (lo + hi) / 2;
      if (bezier(l, mid).x < cursor.x) lo = mid;
      else hi = mid;
    }
    if (Math.abs(bezier(l, lo).y - cursor.y) <= Math.max(4, l.width / 2 + 2)) link = l;
  }
  return { node, link };
}

// Cost and share of one link. Electricity is priced at the live unit rate; gas and the heat made from it share what is left of the bill.
function linkFacts(link: LaidLink, fromSource: boolean, graph: FlowGraph | null): { costPerH: number | null; share: number | null; of: string } {
  const rates = graph?.rates;
  const of = link.group === "heat" ? (fromSource ? "gas" : "heat") : link.group;
  if (!rates) return { costPerH: null, share: null, of };
  const price = rates.price ?? rates.priceP / 100;
  const total = of === "electricity" ? rates.electricityKw : of === "gas" ? rates.gasKw : of === "heat" ? rates.heatKw : rates.waterLpm;
  const share = total > 0.0005 ? Math.min(1, link.value / total) : null;
  if (link.group === "electricity") return { costPerH: link.value * price, share, of };
  if (link.group === "heat" && share !== null) {
    const gasBill = Math.max(0, (rates.costPerH ?? rates.costGbpPerH) - rates.electricityKw * price);
    return { costPerH: gasBill > 0.00005 ? share * gasBill : null, share, of };
  }
  return { costPerH: null, share, of };
}

export type SankeyProps = {
  graph: FlowGraph | null;
  enabled: Record<CarrierGroup, boolean>;
  onScale?: (pxPerKw: number) => void;
  onNewNodes?: (ids: string[]) => void;
  pinned?: string | null;
  onPin?: (pin: { id: string; label: string } | null) => void;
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

export function Sankey({ graph, enabled, onScale, onNewNodes, pinned = null, onPin }: SankeyProps) {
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
  const traced = useRef<TraceSet | null>(null);
  const traceMix = useRef(0);
  const reduced = useMotionOff();

  useEffect(() => {
    if (pinned === null) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onPin?.(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pinned, onPin]);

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
    const hit = cursor ? hitTest(cursor, liveNodes, liveLinks) : { node: null, link: null };
    const hoverNode = hit.node;
    const hoverLink = hit.link;
    const pinNode = pinned ? (nodes.current.get(pinned) ?? null) : null;
    const focus = hoverLink
      ? traceFrom(liveLinks, [hoverLink.source], [hoverLink.target], hoverLink)
      : (hoverNode ?? pinNode)
        ? traceFrom(liveLinks, [(hoverNode ?? pinNode)!.id], [(hoverNode ?? pinNode)!.id])
        : null;
    if (focus) traced.current = focus;
    const mixGoal = focus ? 1 : 0;
    traceMix.current += (mixGoal - traceMix.current) * (reduced ? 1 : 1 - Math.exp(-dt / TRACE_MS));
    if (Math.abs(mixGoal - traceMix.current) < 0.01) traceMix.current = mixGoal;
    const mix = traceMix.current;
    const trace = mix > 0 ? traced.current : null;
    const lerp = (rest: number, on: number, off: number, inTrace: boolean) => rest + ((inTrace ? on : off) - rest) * mix;

    for (const link of liveLinks) {
      const mx = (link.x0 + link.x1) / 2;
      ctx.beginPath();
      ctx.moveTo(link.x0, link.y0);
      ctx.bezierCurveTo(mx, link.y0, mx, link.y1, link.x1, link.y1);
      ctx.strokeStyle = groupColor(tokens, link.group);
      ctx.globalAlpha = lerp(0.3, 0.6, 0.07, trace?.links.has(link.key) ?? false);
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
        ctx.globalAlpha = Math.min(1, Math.min(t, 1 - t) * 8) * lerp(1, 1, 0.12, trace?.links.has(link.key) ?? false);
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
      ctx.globalAlpha = lerp(1, 1, 0.25, trace?.nodes.has(node.id) ?? false);
      ctx.fillStyle = node.kind === "person" ? tokens.ink : node.kind === "room" ? tokens.ink2 : node.kind === "sink" ? tokens.line : groupColor(tokens, node.group);
      ctx.fillRect(node.x0, node.y0, node.x1 - node.x0, h);
      const fresh = node.bornAt > 0 && now - node.bornAt < NEW_MS;
      if (fresh || node === hoverNode || node === pinNode) {
        ctx.globalAlpha = 1;
        ctx.strokeStyle = tokens.ink;
        ctx.lineWidth = 2;
        ctx.strokeRect(node.x0 - 2, node.y0 - 2, node.x1 - node.x0 + 4, h + 4);
      }
    }

    ctx.globalAlpha = 1;
    for (const node of ordered) {
      const h = node.y1 - node.y0;
      const fresh = node.bornAt > 0 && now - node.bornAt < NEW_MS;
      const forced = fresh || node === hoverNode || node === pinNode;
      const fade = lerp(1, 1, 0.3, trace?.nodes.has(node.id) ?? false);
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
        ctx.globalAlpha = fade;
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
      ctx.globalAlpha = fade;
      const quiet = node.kind === "sink";
      ctx.font = `${fresh || node.kind === "person" ? 700 : quiet ? 400 : 500} ${font}px ${tokens.fontSans}`;
      ctx.fillStyle = quiet ? tokens.ink3 : tokens.ink;
      ctx.fillText(name, x, stacked ? box.top + lineHeight / 2 : box.top + boxHeight / 2);
      ctx.font = `400 ${font}px ${tokens.fontMono}`;
      ctx.fillStyle = quiet ? tokens.ink3 : tokens.ink2;
      if (stacked) ctx.fillText(value, x, box.top + lineHeight * 1.5);
      else ctx.fillText(value, x + nameWidth + 0.45 * rem, box.top + boxHeight / 2);
    }

    ctx.globalAlpha = 1;

    const cur = graph?.currency ?? GBP_TARIFF;
    const kinds = new Map(liveNodes.map((node) => [node.id, node.kind]));
    const factLines = (list: LaidLink[]): string[] => {
      const facts = list.map((link) => ({ link, ...linkFacts(link, kinds.get(link.source) === "source", graph) }));
      const cost = facts.reduce((sum, f) => sum + (f.costPerH ?? 0), 0);
      const lines: string[] = [];
      if (facts.some((f) => f.costPerH !== null)) lines.push(formatMoneyRate(cost, cur));
      const names = [...new Set(facts.map((f) => f.of))];
      if (names.length === 1 && facts.every((f) => f.share !== null)) {
        const share = Math.min(1, facts.reduce((sum, f) => sum + (f.share ?? 0), 0));
        lines.push(`${Math.round(share * 100)}% of ${SHARE_NAME[names[0]]} right now`);
      }
      return lines;
    };
    let next: Hover | null = null;
    if (hoverNode) {
      const into = liveLinks.filter((link) => !link.dying && link.target === hoverNode.id);
      const through = into.length > 0 ? into : liveLinks.filter((link) => !link.dying && link.source === hoverNode.id);
      next = {
        x: cursor!.x,
        y: cursor!.y,
        title: hoverNode.label,
        lines: [totalsText(hoverNode), ...factLines(through)],
        hint: pinned === hoverNode.id ? "Pinned. Click again or press Esc to release" : "Click to pin this trace",
      };
    } else if (hoverLink) {
      next = {
        x: cursor!.x,
        y: cursor!.y,
        title: `${hoverLink.sourceLabel} to ${hoverLink.targetLabel}`,
        lines: [formatFlow(hoverLink.value, hoverLink.unit), ...factLines([hoverLink])],
      };
    }
    const sign = (h: Hover | null) => (h ? `${h.title}|${h.lines.join("|")}|${h.hint ?? ""}` : "");
    if (sign(next) !== sign(hover) || (next && hover && (Math.abs(next.x - hover.x) > 6 || Math.abs(next.y - hover.y) > 6))) {
      queueMicrotask(() => setHover(next));
    }
    const wantCursor = hoverNode ? "pointer" : "";
    if (ctx.canvas.style.cursor !== wantCursor) ctx.canvas.style.cursor = wantCursor;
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
      onClick={(event) => {
        const rect = event.currentTarget.getBoundingClientRect();
        const { node } = hitTest({ x: event.clientX - rect.left, y: event.clientY - rect.top }, [...nodes.current.values()], []);
        if (node) onPin?.(pinned === node.id ? null : { id: node.id, label: node.label });
      }}
      data-pinned={pinned ?? undefined}
    >
      <canvas ref={ref} className="block size-full" role="img" aria-label="Sankey diagram of electricity, heat and water flowing through the house right now" />
      {hover && (
        <div
          data-sankey-tip
          className="pointer-events-none absolute z-10 max-w-64 rounded-panel border border-line-strong bg-raised px-3 py-2 text-meta whitespace-nowrap text-ink shadow-float"
          style={{
            ...(hover.x > size.current.width - 230 ? { right: size.current.width - hover.x + 14 } : { left: hover.x + 14 }),
            ...(hover.y > size.current.height - 110 ? { bottom: size.current.height - hover.y + 10 } : { top: Math.max(0, hover.y - 20) }),
          }}
        >
          <span className="block font-semibold">{hover.title}</span>
          {hover.lines.map((line) => (
            <span key={line} className="readout block text-ink-2">
              {line}
            </span>
          ))}
          {hover.hint && <span className="mt-1 block text-ink-3">{hover.hint}</span>}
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
