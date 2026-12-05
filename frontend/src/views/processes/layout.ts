import type { TraceStage } from "@hackathon418/shared";
import { MAIN_STAGES, type ProcessEdge, type ProcessNode } from "./model";

export type LaneStage = "learn" | "plan";
export type NodeBox = { id: string; x: number; y: number; w: number; h: number; band: "main" | LaneStage };
export type ColumnBox = { stage: TraceStage; x: number; w: number; count: number };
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

type Point = { x: number; y: number };

function cubic(a: Point, c1: Point, c2: Point, b: Point): { d: string; arrow: EdgePath["arrow"] } {
  const angle = Math.atan2(b.y - c2.y, b.x - c2.x);
  const tip = 5;
  const end = { x: b.x - Math.cos(angle) * tip, y: b.y - Math.sin(angle) * tip };
  const r = (n: number): string => n.toFixed(1);
  return {
    d: `M${r(a.x)},${r(a.y)} C${r(c1.x)},${r(c1.y)} ${r(c2.x)},${r(c2.y)} ${r(end.x)},${r(end.y)}`,
    arrow: { x: b.x, y: b.y, angle },
  };
}

function orderColumn(
  ids: string[],
  areaOf: Map<string, string>,
  neighbours: Map<string, string[]>,
  position: Map<string, number>,
): string[] {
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
  const gy = 0.375 * rem;
  const subGap = 0.625 * rem;
  const gutter = Math.max(2 * rem, Math.min(3.25 * rem, width * 0.035));
  const lanePad = 0.5 * rem;
  const laneNodeH = 2.75 * rem;
  const laneH = laneNodeH + lanePad * 2;
  const header = { y: laneH + 0.625 * rem, h: 1.5 * rem };
  const band = { y: header.y + header.h + 0.25 * rem, h: 0 };
  band.h = Math.max(4 * rem, height - band.y - laneH - 0.75 * rem);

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

  const minH = 2.9 * rem;
  const maxH = 3.5 * rem;
  const columnIds = MAIN_STAGES.map((stage) => byStage.get(stage) ?? []);
  const rowsFor = (n: number, sub: number): number => Math.max(1, Math.ceil(n / sub));
  const heightFor = (n: number, sub: number): number => {
    const rows = rowsFor(n, sub);
    return (band.h - (rows - 1) * gy) / rows;
  };
  const subs = columnIds.map((ids) => {
    let sub = 1;
    while (sub < 3 && heightFor(ids.length, sub) < minH) sub += 1;
    return sub;
  });
  const totalSubs = subs.reduce((a, b) => a + b, 0);
  const innerGaps = subs.reduce((a, s) => a + (s - 1) * subGap, 0);
  const nodeW = Math.max(6 * rem, (width - gutter * (MAIN_STAGES.length - 1) - innerGaps) / totalSubs);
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
    const w = sub * nodeW + (sub - 1) * subGap;
    columns.push({ stage: MAIN_STAGES[c], x, w, count: ids.length });
    const rows = rowsFor(ids.length, sub);
    ids.forEach((id, i) => {
      const s = Math.floor(i / rows);
      const row = i % rows;
      const inColumn = Math.min(rows, ids.length - s * rows);
      const top = band.y + (band.h - (inColumn * nodeH + (inColumn - 1) * gy)) / 2;
      boxes.set(id, { id, x: x + s * (nodeW + subGap), y: top + row * (nodeH + gy), w: nodeW, h: nodeH, band: "main" });
    });
    x += w + gutter;
  });

  const decide = columns[3];
  const act = columns[4];
  const captionW = 6.25 * rem;
  const lanes: LaneBox[] = [];
  const learnIds = flowOrder(byStage.get("learn") ?? [], edges);
  const planIds = flowOrder(byStage.get("plan") ?? [], edges);
  const learnLane: LaneBox = { stage: "learn", x: decide.x, y: 0, w: act.x + act.w - decide.x, h: laneH, count: learnIds.length, captionW };
  const planLane: LaneBox = { stage: "plan", x: 0, y: height - laneH, w: width, h: laneH, count: planIds.length, captionW };
  lanes.push(learnLane, planLane);

  const laneGap = 1.75 * rem;
  const placeLane = (lane: LaneBox, ids: string[], fromRight: boolean): void => {
    if (ids.length === 0) return;
    const avail = lane.w - captionW - lanePad * 2;
    const w = Math.min(nodeW, (avail - (ids.length - 1) * laneGap) / ids.length);
    ids.forEach((id, i) => {
      const offset = i * (w + laneGap);
      const nx = fromRight ? lane.x + lane.w - lanePad - w - offset : lane.x + captionW + lanePad + offset;
      boxes.set(id, { id, x: nx, y: lane.y + lanePad, w, h: laneNodeH, band: lane.stage });
    });
  };
  placeLane(learnLane, learnIds, true);
  placeLane(planLane, planIds, false);

  const paths: EdgePath[] = [];
  const linked = new Set<string>();
  const observedPair = new Set<string>();
  const facing = (box: NodeBox): number => (box.band === "learn" ? box.y + box.h : box.y);
  const away = (box: NodeBox): number => (box.band === "learn" ? 1 : -1);

  for (const edge of edges) {
    const a = boxes.get(edge.from);
    const b = boxes.get(edge.to);
    if (!a || !b) continue;
    linked.add(edge.from);
    linked.add(edge.to);
    observedPair.add(`${edge.from}>${edge.to}`);
    const out = { x: a.x + a.w, y: a.y + a.h / 2 };
    const into = { x: b.x, y: b.y + b.h / 2 };
    let shape: { d: string; arrow: EdgePath["arrow"] };
    if (a.band === "main" && b.band === "main") {
      if (out.x <= into.x) {
        const dx = Math.max(12, (into.x - out.x) * 0.5);
        shape = cubic(out, { x: out.x + dx, y: out.y }, { x: into.x - dx, y: into.y }, into);
      } else if (Math.abs(a.x - b.x) < 1) {
        const bulge = Math.min(gutter * 0.45, 1.4 * rem);
        const from = { x: a.x, y: a.y + a.h / 2 };
        shape = cubic(from, { x: a.x - bulge, y: from.y }, { x: b.x - bulge, y: into.y }, into);
      } else {
        const from = { x: a.x + a.w / 2, y: a.y };
        const to = { x: b.x + b.w / 2, y: b.y };
        shape = cubic(from, { x: from.x, y: from.y - 2.5 * rem }, { x: to.x, y: to.y - 2.5 * rem }, to);
      }
    } else if (a.band === "main") {
      const to = { x: b.x + b.w / 2, y: facing(b) };
      shape = cubic(out, { x: out.x + gutter * 0.6, y: out.y }, { x: to.x, y: to.y + away(b) * 2.5 * rem }, to);
    } else if (b.band === "main") {
      const from = { x: a.x + a.w / 2, y: facing(a) };
      shape = cubic(from, { x: from.x, y: from.y + away(a) * 2.5 * rem }, { x: into.x - gutter * 0.6, y: into.y }, into);
    } else if (a.band === b.band) {
      const y = a.y + a.h / 2;
      const forward = a.x < b.x;
      const from = { x: forward ? a.x + a.w : a.x, y };
      const to = { x: forward ? b.x : b.x + b.w, y };
      const dx = (to.x - from.x) / 2;
      shape = cubic(from, { x: from.x + dx, y }, { x: to.x - dx, y }, to);
    } else {
      const from = { x: a.x + a.w / 2, y: facing(a) };
      const to = { x: b.x + b.w / 2, y: facing(b) };
      shape = cubic(from, { x: from.x, y: (from.y + to.y) / 2 }, { x: to.x, y: (from.y + to.y) / 2 }, to);
    }
    paths.push({ key: `${edge.from}>${edge.to}`, from: edge.from, to: edge.to, count: edge.count, kind: "observed", ...shape });
  }

  columnIds.forEach((ids, c) => {
    if (c === columnIds.length - 1) return;
    const loose = ids.filter((id) => !linked.has(id));
    if (loose.length === 0) return;
    const column = columns[c];
    const next = columns[c + 1];
    const centres = loose.map((id) => boxes.get(id)!.y + boxes.get(id)!.h / 2);
    const hub = { x: column.x + column.w + gutter * 0.5, y: centres.reduce((s, v) => s + v, 0) / centres.length };
    for (const id of loose) {
      const box = boxes.get(id)!;
      const out = { x: box.x + box.w, y: box.y + box.h / 2 };
      const dx = Math.max(8, (hub.x - out.x) * 0.55);
      const r = (n: number): string => n.toFixed(1);
      paths.push({
        key: `assumed:${id}`,
        from: id,
        to: null,
        count: 0,
        kind: "assumed",
        d: `M${r(out.x)},${r(out.y)} C${r(out.x + dx)},${r(out.y)} ${r(hub.x - dx * 0.6)},${r(hub.y)} ${r(hub.x)},${r(hub.y)}`,
        arrow: null,
      });
    }
    const end = { x: next.x - 2, y: hub.y };
    paths.push({
      key: `assumed-trunk:${column.stage}`,
      from: null,
      to: null,
      count: 0,
      kind: "assumed",
      d: `M${hub.x.toFixed(1)},${hub.y.toFixed(1)} L${(end.x - 5).toFixed(1)},${end.y.toFixed(1)}`,
      arrow: { x: end.x, y: end.y, angle: 0 },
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
      d: `M${xAt.toFixed(1)},${y1.toFixed(1)} L${xAt.toFixed(1)},${(y2 - dir * 5).toFixed(1)}`,
      arrow: { x: xAt, y: y2, angle: (dir * Math.PI) / 2 },
    });
  };
  const sense = columns[0];
  vertical("loop:act-learn", act.x + act.w * 0.5, header.y, laneH);
  vertical("loop:learn-decide", decide.x + decide.w * 0.5, laneH, header.y);
  vertical("loop:sense-plan", sense.x + captionW * 0.5, band.y + band.h + 0.125 * rem, planLane.y);
  vertical("loop:plan-act", act.x + act.w * 0.5, planLane.y, band.y + band.h + 0.125 * rem);

  for (const ids of [learnIds, planIds]) {
    for (let i = 0; i + 1 < ids.length; i += 1) {
      const a = boxes.get(ids[i])!;
      const b = boxes.get(ids[i + 1])!;
      if (observedPair.has(`${a.id}>${b.id}`) || observedPair.has(`${b.id}>${a.id}`)) continue;
      const forward = a.x < b.x;
      const y = a.y + a.h / 2;
      const from = forward ? a.x + a.w : a.x;
      const to = forward ? b.x : b.x + b.w;
      paths.push({
        key: `assumed:${a.id}>${b.id}`,
        from: a.id,
        to: b.id,
        count: 0,
        kind: "assumed",
        d: `M${from.toFixed(1)},${y.toFixed(1)} L${(to - (forward ? 5 : -5)).toFixed(1)},${y.toFixed(1)}`,
        arrow: { x: to, y, angle: forward ? 0 : Math.PI },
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
    lanes,
    edges: paths,
    header,
    band,
    legend: { x: 0, y: 0, w: Math.max(0, decide.x - gutter * 0.5), h: laneH },
  };
}
