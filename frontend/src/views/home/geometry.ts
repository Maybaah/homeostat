import type { Edge, Room } from "@hackathon418/shared";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3-force";

export type Pt = { x: number; y: number };
export type Box = { x: number; y: number; w: number; h: number };
export type Quad = [Pt, Pt, Pt, Pt];

export type Size = { w: number; h: number; rem: number };

export type HouseLayout = {
  size: Size;
  radius: number;
  plan: Record<string, Box>;
  node: Record<string, Pt>;
  edgePlan: Record<string, Quad>;
  edgeAdjacent: Record<string, boolean>;
  floors: { floor: number; label: string; x: number; y: number }[];
  trays: Record<"away" | "unknown", Box>;
};

export const TRAY_IDS = ["away", "unknown"] as const;
const FLOOR_GAP_M = 1.3;
const EPS = 0.06;

export const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;
export const lerpPt = (a: Pt, b: Pt, t: number): Pt => ({ x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t) });
export const center = (box: Box): Pt => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 });

export function floorLabel(floor: number): string {
  if (floor === 0) return "Ground floor";
  if (floor === 1) return "First floor";
  return floor < 0 ? "Basement" : `Floor ${floor}`;
}

function towards(box: Box, target: Pt): Pt {
  const c = center(box);
  const dx = target.x - c.x;
  const dy = target.y - c.y;
  if (dx === 0 && dy === 0) return c;
  const k = Math.min(box.w / 2 / Math.abs(dx || 1e-9), box.h / 2 / Math.abs(dy || 1e-9));
  return { x: c.x + dx * k, y: c.y + dy * k };
}

function doorQuad(a: Box, b: Box, via: Edge["via"], unit: number): Quad | null {
  const share = via === "open" ? 0.7 : 0.42;
  const cap = via === "open" ? 2.4 * unit : 1.0 * unit;
  const gap = EPS * unit + 4;
  const y0 = Math.max(a.y, b.y);
  const y1 = Math.min(a.y + a.h, b.y + b.h);
  const x0 = Math.max(a.x, b.x);
  const x1 = Math.min(a.x + a.w, b.x + b.w);
  const span = (lo: number, hi: number): [number, number] => {
    const len = Math.min(cap, (hi - lo) * share);
    const mid = (lo + hi) / 2;
    return [mid - len / 2, mid + len / 2];
  };
  if (y1 - y0 > 8) {
    const wall = Math.abs(a.x + a.w - b.x) < gap ? (a.x + a.w + b.x) / 2 : Math.abs(b.x + b.w - a.x) < gap ? (b.x + b.w + a.x) / 2 : null;
    if (wall !== null) {
      const [s, e] = span(y0, y1);
      return [{ x: wall, y: s }, { x: wall, y: lerp(s, e, 1 / 3) }, { x: wall, y: lerp(s, e, 2 / 3) }, { x: wall, y: e }];
    }
  }
  if (x1 - x0 > 8) {
    const wall = Math.abs(a.y + a.h - b.y) < gap ? (a.y + a.h + b.y) / 2 : Math.abs(b.y + b.h - a.y) < gap ? (b.y + b.h + a.y) / 2 : null;
    if (wall !== null) {
      const [s, e] = span(x0, x1);
      return [{ x: s, y: wall }, { x: lerp(s, e, 1 / 3), y: wall }, { x: lerp(s, e, 2 / 3), y: wall }, { x: e, y: wall }];
    }
  }
  return null;
}

type SimNode = SimulationNodeDatum & { id: string; ax: number; ay: number };

function graphPositions(rooms: Room[], edges: Edge[], anchors: Record<string, Pt>): Record<string, Pt> {
  const nodes: SimNode[] = rooms.map((room) => ({ id: room.id, x: anchors[room.id].x, y: anchors[room.id].y, ax: anchors[room.id].x, ay: anchors[room.id].y }));
  const ids = new Set(nodes.map((n) => n.id));
  const links = edges.filter((e) => ids.has(e.a) && ids.has(e.b)).map((e) => ({ source: e.a, target: e.b }));
  const sim = forceSimulation(nodes)
    .force("link", forceLink<SimNode, { source: string; target: string }>(links).id((n) => n.id).distance(3.4).strength(0.5))
    .force("charge", forceManyBody().strength(-14))
    .force("collide", forceCollide(2.5))
    .force("x", forceX<SimNode>((n) => n.ax).strength(0.12))
    .force("y", forceY<SimNode>((n) => n.ay).strength(0.12))
    .stop();
  for (let i = 0; i < 260; i += 1) sim.tick();
  return Object.fromEntries(nodes.map((n) => [n.id, { x: n.x ?? n.ax, y: n.y ?? n.ay }]));
}

export function structureKey(rooms: Room[], edges: Edge[]): string {
  return `${rooms.map((r) => `${r.id}:${r.floor}:${r.plan.x},${r.plan.y},${r.plan.w},${r.plan.h}`).join("|")}#${edges.map((e) => `${e.id}:${e.via}`).join("|")}`;
}

export function computeLayout(rooms: Room[], edges: Edge[], size: Size): HouseLayout {
  const { w, h, rem } = size;
  const pad = 0.75 * rem;
  const top = 3.4 * rem;
  const trayH = 2.9 * rem;
  const bottom = trayH + 1.1 * rem;
  const floorIds = [...new Set(rooms.map((r) => r.floor))].sort((a, b) => a - b);
  const bounds = floorIds.map((floor) => {
    const own = rooms.filter((r) => r.floor === floor);
    const minX = Math.min(...own.map((r) => r.plan.x));
    const minY = Math.min(...own.map((r) => r.plan.y));
    return { floor, minX, minY, w: Math.max(...own.map((r) => r.plan.x + r.plan.w)) - minX, h: Math.max(...own.map((r) => r.plan.y + r.plan.h)) - minY };
  });
  const totalW = bounds.reduce((sum, b) => sum + b.w, 0) + FLOOR_GAP_M * Math.max(0, bounds.length - 1) || 1;
  const totalH = Math.max(1, ...bounds.map((b) => b.h));
  const availW = Math.max(40, w - 2 * pad);
  const availH = Math.max(40, h - top - bottom);
  const unit = Math.min(availW / totalW, availH / totalH);
  const originX = pad + (availW - totalW * unit) / 2;
  const originY = top + (availH - totalH * unit) / 2;

  const plan: Record<string, Box> = {};
  const anchors: Record<string, Pt> = {};
  const floors: HouseLayout["floors"] = [];
  let cursor = 0;
  for (const b of bounds) {
    floors.push({ floor: b.floor, label: floorLabel(b.floor), x: originX + cursor * unit, y: originY - 0.6 * rem });
    for (const room of rooms.filter((r) => r.floor === b.floor)) {
      const mx = cursor + room.plan.x - b.minX;
      const my = room.plan.y - b.minY;
      plan[room.id] = { x: originX + mx * unit + 2, y: originY + my * unit + 2, w: room.plan.w * unit - 4, h: room.plan.h * unit - 4 };
      anchors[room.id] = { x: mx + room.plan.w / 2, y: my + room.plan.h / 2 };
    }
    cursor += b.w + FLOOR_GAP_M;
  }

  const radius = Math.max(3.2 * rem, Math.min(5 * rem, Math.min(availW, availH) * 0.128));
  const raw = graphPositions(rooms, edges, anchors);
  const xs = Object.values(raw).map((p) => p.x);
  const ys = Object.values(raw).map((p) => p.y);
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const gx0 = pad + radius + 0.5 * rem;
  const gx1 = w - pad - radius - 0.5 * rem;
  const gy0 = top - 1.6 * rem + radius;
  const gy1 = h - bottom - radius - 1.2 * rem;
  const node: Record<string, Pt> = {};
  for (const room of rooms) {
    const p = raw[room.id];
    node[room.id] = {
      x: maxX - minX < 1e-6 ? (gx0 + gx1) / 2 : lerp(gx0, gx1, (p.x - minX) / (maxX - minX)),
      y: maxY - minY < 1e-6 ? (gy0 + gy1) / 2 : lerp(gy0, gy1, (p.y - minY) / (maxY - minY)),
    };
  }

  const minDist = radius * 2 + 2.4 * rem;
  const ids = rooms.map((r) => r.id);
  for (let pass = 0; pass < 80; pass += 1) {
    let moved = false;
    for (let i = 0; i < ids.length; i += 1) {
      for (let j = i + 1; j < ids.length; j += 1) {
        const a = node[ids[i]];
        const b = node[ids[j]];
        const dx = b.x - a.x || 0.01 * (j - i);
        const dy = b.y - a.y || 0.01;
        const d = Math.hypot(dx, dy);
        if (d >= minDist) continue;
        const push = (minDist - d) / 2;
        a.x -= (dx / d) * push;
        a.y -= (dy / d) * push;
        b.x += (dx / d) * push;
        b.y += (dy / d) * push;
        moved = true;
      }
    }
    for (const id of ids) {
      node[id].x = Math.min(gx1, Math.max(gx0, node[id].x));
      node[id].y = Math.min(gy1, Math.max(gy0, node[id].y));
    }
    if (!moved) break;
  }

  const edgePlan: Record<string, Quad> = {};
  const edgeAdjacent: Record<string, boolean> = {};
  const roomById = new Map(rooms.map((r) => [r.id, r]));
  let bridge = 0;
  for (const edge of edges) {
    const a = plan[edge.a];
    const b = plan[edge.b];
    if (!a || !b) continue;
    const sameFloor = roomById.get(edge.a)?.floor === roomById.get(edge.b)?.floor;
    const door = sameFloor ? doorQuad(a, b, edge.via, unit) : null;
    edgeAdjacent[edge.id] = door !== null;
    if (door) {
      edgePlan[edge.id] = door;
    } else if (sameFloor) {
      const p0 = towards(a, center(b));
      const p3 = towards(b, center(a));
      edgePlan[edge.id] = [p0, lerpPt(p0, p3, 1 / 3), lerpPt(p0, p3, 2 / 3), p3];
    } else {
      const lane = originY - (1.9 + 0.55 * bridge) * rem;
      bridge += 1;
      const ax = a.x + a.w / 2;
      const bx = b.x + b.w / 2;
      edgePlan[edge.id] = [{ x: ax, y: a.y }, { x: ax, y: lane }, { x: bx, y: lane }, { x: bx, y: b.y }];
    }
  }

  const trayW = Math.min(13 * rem, (w - 2 * pad - rem) / 2);
  const trayY = h - trayH - 0.5 * rem;
  const trays = {
    away: { x: w - pad - trayW, y: trayY, w: trayW, h: trayH },
    unknown: { x: pad, y: trayY, w: trayW, h: trayH },
  };
  return { size, radius, plan, node, edgePlan, edgeAdjacent, floors, trays };
}

export function roomBox(layout: HouseLayout, id: string, t: number): Box | undefined {
  if (id === "away" || id === "unknown") return layout.trays[id];
  const p = layout.plan[id];
  const n = layout.node[id];
  if (!p || !n) return undefined;
  const d = layout.radius * 2;
  return { x: lerp(p.x, n.x - layout.radius, t), y: lerp(p.y, n.y - layout.radius, t), w: lerp(p.w, d, t), h: lerp(p.h, d, t) };
}

export function edgeQuad(layout: HouseLayout, edge: Edge, t: number): Quad | undefined {
  const plan = layout.edgePlan[edge.id];
  const a = layout.node[edge.a];
  const b = layout.node[edge.b];
  if (!plan || !a || !b) return undefined;
  const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  const off = layout.radius / len;
  const g0 = lerpPt(a, b, off);
  const g3 = lerpPt(a, b, 1 - off);
  const graph: Quad = [g0, lerpPt(g0, g3, 1 / 3), lerpPt(g0, g3, 2 / 3), g3];
  const flip = Math.hypot(plan[0].x - a.x, plan[0].y - a.y) + Math.hypot(plan[3].x - b.x, plan[3].y - b.y) > Math.hypot(plan[3].x - a.x, plan[3].y - a.y) + Math.hypot(plan[0].x - b.x, plan[0].y - b.y);
  const from: Quad = flip ? [plan[3], plan[2], plan[1], plan[0]] : plan;
  return [lerpPt(from[0], graph[0], t), lerpPt(from[1], graph[1], t), lerpPt(from[2], graph[2], t), lerpPt(from[3], graph[3], t)];
}

export function slot(box: Box, index: number, count: number, markerR: number): Pt {
  const gap = Math.min(markerR * 2.35, (box.w - markerR * 1.2) / Math.max(1, count));
  return { x: box.x + box.w / 2 + (index - (count - 1) / 2) * gap, y: box.y + box.h / 2 + markerR * 0.35 };
}

export function hitRoom(layout: HouseLayout, ids: string[], t: number, p: Pt): string | null {
  for (const id of [...ids, ...TRAY_IDS]) {
    const box = roomBox(layout, id, t);
    if (!box) continue;
    if (t > 0.5 && id !== "away" && id !== "unknown") {
      const c = center(box);
      if (Math.hypot(p.x - c.x, p.y - c.y) <= layout.radius * 1.15) return id;
    } else if (p.x >= box.x && p.x <= box.x + box.w && p.y >= box.y && p.y <= box.y + box.h) {
      return id;
    }
  }
  return null;
}

export function roomPath(edges: Edge[], from: string, to: string): string[] {
  if (from === to) return [from];
  const next = new Map<string, string[]>();
  for (const e of edges) {
    next.set(e.a, [...(next.get(e.a) ?? []), e.b]);
    next.set(e.b, [...(next.get(e.b) ?? []), e.a]);
  }
  const prev = new Map<string, string>([[from, from]]);
  const queue = [from];
  while (queue.length > 0) {
    const cur = queue.shift()!;
    if (cur === to) break;
    for (const n of next.get(cur) ?? []) {
      if (!prev.has(n)) {
        prev.set(n, cur);
        queue.push(n);
      }
    }
  }
  if (!prev.has(to)) return [from, to];
  const path = [to];
  while (path[0] !== from) path.unshift(prev.get(path[0])!);
  return path;
}

export function waypoints(layout: HouseLayout, edges: Edge[], rooms: string[], t: number): Pt[] {
  const points: Pt[] = [];
  for (let i = 0; i < rooms.length - 1; i += 1) {
    const edge = edges.find((e) => (e.a === rooms[i] && e.b === rooms[i + 1]) || (e.b === rooms[i] && e.a === rooms[i + 1]));
    const quad = edge ? edgeQuad(layout, edge, t) : undefined;
    if (quad && edge) {
      if (t < 0.5 && layout.edgeAdjacent[edge.id]) {
        points.push(lerpPt(quad[0], quad[3], 0.5));
      } else {
        const forward = edge.a === rooms[i];
        points.push(...(forward ? quad : [...quad].reverse()));
      }
    }
    if (i < rooms.length - 2) {
      const box = roomBox(layout, rooms[i + 1], t);
      if (box && t < 0.5) points.push(center(box));
    }
  }
  return points;
}
