import type { TraceStage } from "@hackathon418/shared";
import { MAIN_STAGES, type ProcessEdge, type ProcessNode } from "./model";

export type LaneStage = "learn" | "plan";
export type NodeBox = { id: string; x: number; y: number; w: number; h: number; band: "main" | LaneStage; col: number; sub: number; row: number };
export type ColumnBox = { stage: TraceStage; x: number; w: number; count: number; subs: number; rows: number; top: number };
export type LaneBox = { stage: LaneStage; x: number; y: number; w: number; h: number; count: number; captionW: number };
export type EdgePath = {
  key: string;
  from: string | null;
  to: string | null;
  d: string;
  count: number;
  kind: "observed" | "assumed";
  arrow: { x: number; y: number; angle: number } | null;
};

export type MapLayout = {
  width: number;
  height: number;
  rem: number;
  dense: boolean;
  nodes: Map<string, NodeBox>;
  columns: ColumnBox[];
  lanes: LaneBox[];
  edges: EdgePath[];
  header: { y: number; h: number };
  band: { y: number; h: number };
  legend: { x: number; y: number; w: number; h: number };
};

const TIP = 6;
const f = (n: number): string => n.toFixed(1);

class Route {
  private parts: string[];
  x: number;
  y: number;

  constructor(x: number, y: number) {
    this.parts = [`M${f(x)},${f(y)}`];
    this.x = x;
    this.y = y;
  }

  line(x: number, y: number): this {
    this.parts.push(`L${f(x)},${f(y)}`);
    this.x = x;
    this.y = y;
    return this;
  }

  curve(x: number, y: number): this {
    const dx = (x - this.x) / 2;
    this.parts.push(`C${f(this.x + dx)},${f(this.y)} ${f(x - dx)},${f(y)} ${f(x)},${f(y)}`);
    this.x = x;
    this.y = y;
    return this;
  }

  bend(c1x: number, c1y: number, c2x: number, c2y: number, x: number, y: number): this {
    this.parts.push(`C${f(c1x)},${f(c1y)} ${f(c2x)},${f(c2y)} ${f(x)},${f(y)}`);
    this.x = x;
    this.y = y;
    return this;
  }

  elbow(turnX: number, y: number, endX: number): this {
    const dy = y - this.y;
    if (Math.abs(dy) < 2) return this.line(endX, y);
    const s = Math.sign(dy);
    const r = Math.min(Math.abs(turnX - this.x), Math.abs(endX - turnX), Math.abs(dy) / 2, 7);
    const dir = Math.sign(endX - turnX) || 1;
    this.line(turnX - Math.sign(turnX - this.x) * r, this.y);
    this.parts.push(`Q${f(turnX)},${f(this.y)} ${f(turnX)},${f(this.y + s * r)}`);
    this.parts.push(`L${f(turnX)},${f(y - s * r)}`);
    this.parts.push(`Q${f(turnX)},${f(y)} ${f(turnX + dir * r)},${f(y)}`);
    this.x = turnX + dir * r;
    this.y = y;
    return this.line(endX, y);
  }

  turn(x: number, y: number): this {
    const sx = Math.sign(x - this.x) || 1;
    const sy = Math.sign(y - this.y) || 1;
    const r = Math.min(7, Math.abs(x - this.x), Math.abs(y - this.y));
    this.line(x - sx * r, this.y);
    this.parts.push(`Q${f(x)},${f(this.y)} ${f(x)},${f(this.y + sy * r)}`);
    this.x = x;
    this.y += sy * r;
    return this.line(x, y);
  }

  rise(y: number, towardX: number): this {
    const sx = Math.sign(towardX - this.x) || 1;
    const sy = Math.sign(y - this.y) || 1;
    const r = Math.min(7, Math.abs(y - this.y), Math.abs(towardX - this.x));
    this.line(this.x, y - sy * r);
    this.parts.push(`Q${f(this.x)},${f(y)} ${f(this.x + sx * r)},${f(y)}`);
    this.x += sx * r;
    this.y = y;
    return this;
  }

  get d(): string {
    return this.parts.join(" ");
  }
}

function orderColumn(ids: string[], areaOf: Map<string, string>, neighbours: Map<string, string[]>, position: Map<string, number>): string[] {
  const index = new Map(ids.map((id, i) => [id, i]));
  const own = new Set(ids);
  const bary = new Map<string, number>();
  for (const id of ids) {
    const values = (neighbours.get(id) ?? []).filter((n) => !own.has(n) && position.has(n)).map((n) => position.get(n)!);
    if (values.length > 0) bary.set(id, values.reduce((a, b) => a + b, 0) / values.length);
  }
  const areas = new Map<string, { first: number; sum: number; n: number }>();
  for (const id of ids) {
    const area = areaOf.get(id) ?? id;
    const entry = areas.get(area) ?? { first: index.get(id)!, sum: 0, n: 0 };
    const b = bary.get(id);
    if (b !== undefined) {
      entry.sum += b;
      entry.n += 1;
    }
    areas.set(area, entry);
  }
  const span = Math.max(1, ids.length - 1);
  const areaKey = (id: string): number => {
    const entry = areas.get(areaOf.get(id) ?? id)!;
    return entry.n > 0 ? entry.sum / entry.n : entry.first / span;
  };
  return [...ids].sort((a, b) => {
    const byArea = areaKey(a) - areaKey(b);
    if (Math.abs(byArea) > 1e-6) return byArea;
    const areaA = areaOf.get(a) ?? a;
    const areaB = areaOf.get(b) ?? b;
    if (areaA !== areaB) return areas.get(areaA)!.first - areas.get(areaB)!.first;
    const byNode = (bary.get(a) ?? index.get(a)! / span) - (bary.get(b) ?? index.get(b)! / span);
    return Math.abs(byNode) > 1e-6 ? byNode : index.get(a)! - index.get(b)!;
  });
}

function flowOrder(ids: string[], edges: ProcessEdge[]): string[] {
  const own = new Set(ids);
  const incoming = new Map(ids.map((id) => [id, 0]));
  const inner = edges.filter((e) => own.has(e.from) && own.has(e.to));
  for (const e of inner) incoming.set(e.to, incoming.get(e.to)! + 1);
  const out: string[] = [];
  const left = new Set(ids);
  while (left.size > 0) {
    const next = [...left].find((id) => incoming.get(id) === 0) ?? [...left][0];
    left.delete(next);
    out.push(next);
    for (const e of inner) if (e.from === next && left.has(e.to)) incoming.set(e.to, incoming.get(e.to)! - 1);
  }
  return out;
}

export function layoutMap(nodes: ProcessNode[], edges: ProcessEdge[], width: number, height: number, rem: number): MapLayout {
  const gy = 0.3125 * rem;
  const subGap = 1 * rem;
  const pad = 4;
  const gutter = Math.max(1.9 * rem, Math.min(3 * rem, width * 0.028));
  const lanePad = 0.375 * rem;
  const laneNodeH = 2.5 * rem;
  const laneH = laneNodeH + lanePad * 2;
  const learnNodeH = 3.3 * rem;
  const learnH = learnNodeH + lanePad * 2;
  const loopGap = 1 * rem;
  const header = { y: learnH + loopGap, h: 1.5 * rem };
  const band = { y: header.y + header.h + 0.25 * rem, h: 0 };
  band.h = Math.max(4 * rem, height - band.y - laneH - loopGap);

  const areaOf = new Map(nodes.map((n) => [n.id, n.area]));
  const byStage = new Map<TraceStage, string[]>();
  for (const node of nodes) {
    const list = byStage.get(node.stage);
    if (list) list.push(node.id);
    else byStage.set(node.stage, [node.id]);
  }
  const neighbours = new Map<string, string[]>();
  const link = (a: string, b: string): void => {
    const list = neighbours.get(a);
    if (list) list.push(b);
    else neighbours.set(a, [b]);
  };
  for (const e of edges) {
    link(e.from, e.to);
    link(e.to, e.from);
  }

  const minH = 3.3 * rem;
  const maxH = 4.5 * rem;
  const columnIds = MAIN_STAGES.map((stage) => byStage.get(stage) ?? []);
  const rowsFor = (n: number, sub: number): number => Math.max(1, Math.ceil(n / sub));
  const heightFor = (n: number, sub: number): number => {
    const rows = rowsFor(n, sub);
    return (band.h - (rows - 1) * gy) / rows;
  };
  const subs = columnIds.map((ids) => {
    let sub = 1;
    while (sub < 4 && heightFor(ids.length, sub) < minH) sub += 1;
    return sub;
  });
  const totalSubs = subs.reduce((a, b) => a + b, 0);
  const innerGaps = subs.reduce((a, s) => a + (s - 1) * subGap, 0);
  const labelOf = new Map(nodes.map((n) => [n.id, n.short]));
  const lineNeed = (label: string): number => {
    const words = label.split(" ");
    let best = label.length;
    for (let i = 1; i < words.length; i += 1) {
      best = Math.min(best, Math.max(words.slice(0, i).join(" ").length, words.slice(i).join(" ").length));
    }
    return best;
  };
  const needs = columnIds.map((ids) => Math.max(10.2 * rem, ...ids.map((id) => (lineNeed(labelOf.get(id) ?? id) + 1.5) * 0.52 * rem + 1.9 * rem)));
  const availW = width - gutter * (MAIN_STAGES.length - 1) - innerGaps;
  const scaleW = availW / Math.max(1, needs.reduce((sum, need, i) => sum + need * subs[i], 0));
  const colNodeW = needs.map((need) => Math.max(5.5 * rem, need * scaleW));
  const nodeW = availW / totalSubs;
  const nodeH = Math.min(maxH, ...columnIds.map((ids, i) => heightFor(ids.length, subs[i])));
  const dense = nodeH < minH;

  const position = new Map<string, number>();
  for (const id of byStage.get("learn") ?? []) position.set(id, -0.2);
  for (const id of byStage.get("plan") ?? []) position.set(id, 1.2);
  const assign = (ids: string[]): void => ids.forEach((id, i) => position.set(id, ids.length > 1 ? i / (ids.length - 1) : 0.5));
  columnIds.forEach(assign);
  const sweep = (order: number[]): void => {
    for (const c of order) {
      columnIds[c] = orderColumn(columnIds[c], areaOf, neighbours, position);
      assign(columnIds[c]);
    }
  };
  sweep([0, 1, 2, 3, 4]);
  sweep([3, 2, 1, 0]);
  sweep([1, 2, 3, 4]);

  const boxes = new Map<string, NodeBox>();
  const columns: ColumnBox[] = [];
  let x = 0;
  columnIds.forEach((ids, c) => {
    const sub = subs[c];
    const own = colNodeW[c];
    const w = sub * own + (sub - 1) * subGap;
    const rows = rowsFor(ids.length, sub);
    const top = band.y + (band.h - (rows * nodeH + (rows - 1) * gy)) / 2;
    columns.push({ stage: MAIN_STAGES[c], x, w, count: ids.length, subs: sub, rows, top });
    ids.forEach((id, i) => {
      const s = Math.floor(i / rows);
      const row = i % rows;
      boxes.set(id, { id, x: x + s * (own + subGap), y: top + row * (nodeH + gy), w: own, h: nodeH, band: "main", col: c, sub: s, row });
    });
    x += w + gutter;
  });
  const gapY = (c: number, row: number): number => columns[c].top + row * (nodeH + gy) - gy / 2;
  const nearestGap = (c: number, y: number): number => {
    let best = gapY(c, 0);
    for (let row = 1; row <= columns[c].rows; row += 1) if (Math.abs(gapY(c, row) - y) < Math.abs(best - y)) best = gapY(c, row);
    return best;
  };
  const right = (c: number): number => columns[c].x + columns[c].w;

  const decide = columns[3];
  const act = columns[4];
  const sense = columns[0];
  const captionW = 8.25 * rem;
  const learnIds = flowOrder(byStage.get("learn") ?? [], edges);
  const planIds = flowOrder(byStage.get("plan") ?? [], edges);
  const fuse = columns[2];
  const learnLane: LaneBox = { stage: "learn", x: fuse.x, y: 0, w: act.x + act.w - fuse.x, h: learnH, count: learnIds.length, captionW };
  const planLane: LaneBox = { stage: "plan", x: 0, y: height - laneH, w: width, h: laneH, count: planIds.length, captionW };

  const laneGap = 2 * rem;
  const placeLane = (lane: LaneBox, ids: string[], fromRight: boolean): void => {
    if (ids.length === 0) return;
    const avail = lane.w - captionW - lanePad * 2;
    const w = Math.min(Math.max(nodeW * 1.6, 22 * rem), (avail - (ids.length - 1) * laneGap) / ids.length);
    ids.forEach((id, i) => {
      const offset = i * (w + laneGap);
      const nx = fromRight ? lane.x + lane.w - lanePad - w - offset : lane.x + captionW + offset;
      boxes.set(id, { id, x: nx, y: lane.y + lanePad, w, h: lane.h - lanePad * 2, band: lane.stage, col: -1, sub: 0, row: i });
    });
  };
  placeLane(learnLane, learnIds, true);
  placeLane(planLane, planIds, false);

  const paths: EdgePath[] = [];
  const linked = new Set<string>();
  const observedPair = new Set<string>();
  const facing = (box: NodeBox): number => (box.band === "learn" ? box.y + box.h : box.y);
  const away = (box: NodeBox): number => (box.band === "learn" ? 1 : -1);
  const cy = (box: NodeBox): number => box.y + box.h / 2;
  const corridor = (lane: NodeBox): number => (lane.band === "learn" ? learnH + loopGap / 2 : band.y + band.h + loopGap / 2);

  const leave = (a: NodeBox, towardY: number): Route => {
    const route = new Route(a.x + a.w, cy(a));
    if (a.sub < columns[a.col].subs - 1) {
      const channel = gapY(a.col, towardY < cy(a) ? a.row : a.row + 1);
      route.elbow(a.x + a.w + subGap / 2, channel, right(a.col) + pad);
    }
    return route;
  };

  const forward = (a: NodeBox, b: NodeBox): { d: string; arrow: EdgePath["arrow"] } => {
    const route = leave(a, cy(b));
    const startY = route.y;
    for (let c = a.col + 1; c < b.col; c += 1) {
      if (columns[c].count === 0) continue;
      const t = (c - a.col) / (b.col - a.col);
      const channel = nearestGap(c, startY + (cy(b) - startY) * t);
      route.curve(columns[c].x - pad, channel).line(right(c) + pad, channel);
    }
    if (b.sub > 0) {
      const channel = gapY(b.col, route.y < cy(b) ? b.row : b.row + 1);
      route.curve(columns[b.col].x - pad, channel).elbow(b.x - subGap / 2, cy(b), b.x - TIP);
    } else route.curve(b.x - TIP, cy(b));
    return { d: route.d, arrow: { x: b.x, y: cy(b), angle: 0 } };
  };

  for (const edge of edges) {
    const a = boxes.get(edge.from);
    const b = boxes.get(edge.to);
    if (!a || !b) continue;
    linked.add(edge.from);
    linked.add(edge.to);
    observedPair.add(`${edge.from}>${edge.to}`);
    let shape: { d: string; arrow: EdgePath["arrow"] };
    if (a.band === "main" && b.band === "main") {
      if (a.col < b.col) shape = forward(a, b);
      else if (a.col === b.col && a.sub === b.sub) {
        const bulge = a.sub === 0 ? Math.min(gutter * 0.42, 1.3 * rem) : subGap * 0.5;
        const route = new Route(a.x, cy(a)).bend(a.x - bulge * 1.6, cy(a), b.x - bulge * 1.6, cy(b), b.x - TIP, cy(b));
        shape = { d: route.d, arrow: { x: b.x, y: cy(b), angle: 0 } };
      } else if (a.col === b.col && a.sub + 1 === b.sub) {
        const route = new Route(a.x + a.w, cy(a)).elbow(a.x + a.w + subGap / 2, cy(b), b.x - TIP);
        shape = { d: route.d, arrow: { x: b.x, y: cy(b), angle: 0 } };
      } else {
        const from = { x: a.x + a.w / 2, y: a.y };
        const to = { x: b.x + b.w / 2, y: b.y };
        const route = new Route(from.x, from.y).bend(from.x, from.y - 2.5 * rem, to.x, to.y - 2.5 * rem, to.x, to.y - TIP);
        shape = { d: route.d, arrow: { x: to.x, y: to.y, angle: Math.PI / 2 } };
      }
    } else if (a.band === "main") {
      const to = { x: b.x + b.w * 0.62, y: facing(b) };
      const route = leave(a, to.y);
      const gx = right(a.col) + gutter / 2;
      route.elbow(gx, corridor(b), gx + (Math.sign(to.x - gx) || 1) * 8).turn(to.x, to.y + away(b) * TIP);
      shape = { d: route.d, arrow: { x: to.x, y: to.y, angle: (-away(b) * Math.PI) / 2 } };
    } else if (b.band === "main" && b.col > 0) {
      const from = { x: a.x + a.w * 0.38, y: facing(a) };
      const gx = columns[b.col].x - gutter / 2;
      const route = new Route(from.x, from.y).rise(corridor(a), gx);
      if (b.sub > 0) {
        const channel = gapY(b.col, route.y < cy(b) ? b.row : b.row + 1);
        route.elbow(gx, channel, columns[b.col].x - pad).elbow(b.x - subGap / 2, cy(b), b.x - TIP);
      } else route.elbow(gx, cy(b), b.x - TIP);
      shape = { d: route.d, arrow: { x: b.x, y: cy(b), angle: 0 } };
    } else if (b.band === "main") {
      const from = { x: a.x + a.w / 2, y: facing(a) };
      const route = new Route(from.x, from.y);
      if (b.sub > 0) {
        const channel = gapY(b.col, from.y < cy(b) ? b.row : b.row + 1);
        route.bend(from.x, from.y + away(a) * 2.5 * rem, columns[b.col].x - pad - gutter * 0.6, channel, columns[b.col].x - pad, channel);
        route.elbow(b.x - subGap / 2, cy(b), b.x - TIP);
      } else route.bend(from.x, from.y + away(a) * 2.5 * rem, b.x - gutter * 0.6, cy(b), b.x - TIP, cy(b));
      shape = { d: route.d, arrow: { x: b.x, y: cy(b), angle: 0 } };
    } else if (a.band === b.band) {
      const fwd = a.x < b.x;
      const to = fwd ? b.x : b.x + b.w;
      const route = new Route(fwd ? a.x + a.w : a.x, cy(a)).line(to - (fwd ? TIP : -TIP), cy(b));
      shape = { d: route.d, arrow: { x: to, y: cy(b), angle: fwd ? 0 : Math.PI } };
    } else {
      const from = { x: a.x + a.w / 2, y: facing(a) };
      const to = { x: b.x + b.w / 2, y: facing(b) };
      const mid = (from.y + to.y) / 2;
      const route = new Route(from.x, from.y).bend(from.x, mid, to.x, mid, to.x, to.y + away(b) * TIP);
      shape = { d: route.d, arrow: { x: to.x, y: to.y, angle: (-away(b) * Math.PI) / 2 } };
    }
    paths.push({ key: `${edge.from}>${edge.to}`, from: edge.from, to: edge.to, count: edge.count, kind: "observed", ...shape });
  }

  const headerMid = header.y + header.h / 2;
  columnIds.forEach((ids, c) => {
    if (c === columnIds.length - 1) return;
    const loose = ids.filter((id) => !linked.has(id));
    if (loose.length === 0) return;
    const busX = right(c) + gutter / 2;
    let lowest = headerMid;
    for (const id of loose) {
      const box = boxes.get(id)!;
      const route = leave(box, 0);
      route.line(busX, route.y);
      lowest = Math.max(lowest, route.y);
      paths.push({ key: `assumed:${id}`, from: id, to: null, count: 0, kind: "assumed", d: route.d, arrow: null });
    }
    const next = columns[c + 1];
    const r = Math.min(8, gutter / 4);
    paths.push({
      key: `assumed-bus:${columns[c].stage}`,
      from: null,
      to: null,
      count: 0,
      kind: "assumed",
      d: `M${f(busX)},${f(lowest)} L${f(busX)},${f(headerMid + r)} Q${f(busX)},${f(headerMid)} ${f(busX + r)},${f(headerMid)} L${f(next.x - 2 - TIP)},${f(headerMid)}`,
      arrow: { x: next.x - 2, y: headerMid, angle: 0 },
    });
  });

  const vertical = (key: string, xAt: number, y1: number, y2: number): void => {
    const dir = y2 > y1 ? 1 : -1;
    paths.push({
      key,
      from: null,
      to: null,
      count: 0,
      kind: "assumed",
      d: `M${f(xAt)},${f(y1)} L${f(xAt)},${f(y2 - dir * TIP)}`,
      arrow: { x: xAt, y: y2, angle: (dir * Math.PI) / 2 },
    });
  };
  const bandBottom = band.y + band.h + 2;
  vertical("loop:act-learn", act.x + act.w * 0.85, header.y - 2, learnH + 2);
  vertical("loop:learn-decide", decide.x + decide.w * 0.12, learnH + 2, header.y - 2);
  vertical("loop:sense-plan", sense.x + captionW * 0.5, bandBottom, planLane.y - 2);
  vertical("loop:plan-act", act.x + act.w * 0.5, planLane.y - 2, bandBottom);

  for (const ids of [learnIds, planIds]) {
    for (let i = 0; i + 1 < ids.length; i += 1) {
      const a = boxes.get(ids[i])!;
      const b = boxes.get(ids[i + 1])!;
      if (observedPair.has(`${a.id}>${b.id}`) || observedPair.has(`${b.id}>${a.id}`)) continue;
      const fwd = a.x < b.x;
      const to = fwd ? b.x : b.x + b.w;
      paths.push({
        key: `assumed:${a.id}>${b.id}`,
        from: a.id,
        to: b.id,
        count: 0,
        kind: "assumed",
        d: `M${f(fwd ? a.x + a.w : a.x)},${f(cy(a))} L${f(to - (fwd ? TIP : -TIP))},${f(cy(a))}`,
        arrow: { x: to, y: cy(a), angle: fwd ? 0 : Math.PI },
      });
    }
  }

  return {
    width,
    height,
    rem,
    dense,
    nodes: boxes,
    columns,
    lanes: [learnLane, planLane],
    edges: paths,
    header,
    band,
    legend: { x: 0, y: 0, w: Math.max(0, fuse.x - gutter * 0.5), h: learnH },
  };
}
