import type { Edge, Room } from "@hackathon418/shared";

export const FLOOR_H = 2.7;
export const SLAB = 0.14;
export const WALL_LOW = 1.05;
export const WALL_HIGH = 2.4;
export const FLOOR_GAP = 1.3;

export type Rect = { x0: number; z0: number; x1: number; z1: number };
export type Wall = {
  key: string;
  floor: number;
  room: string;
  along: "x" | "z";
  at: number;
  from: number;
  to: number;
  exterior: boolean;
  nx: number;
  nz: number;
};
export type Point = { x: number; z: number; f: number };
export type Stair = { key: string; floor: number; x: number; z: number; width: number; run: number; steps: number; bottom: Point; top: Point; hole: Rect; upper: string };
export type Block = { key: string; x: number; z: number; w: number; d: number; h: number; y: number; tone: "mass" | "soft" | "dark" };
export type RoomModel = {
  id: string;
  floor: number;
  rect: Rect;
  cx: number;
  cz: number;
  w: number;
  d: number;
  stand: { x: number; z: number };
  slabs: Rect[];
  blocks: Block[];
  radiator: { x: number; z: number; len: number; along: "x" | "z"; nx: number; nz: number } | null;
  wet: { x: number; z: number; top: number; bottom: number };
  appliance: { x: number; z: number; y: number; dz: number };
  csi: [{ x: number; z: number }, { x: number; z: number }];
  label: { x: number; y: number; z: number; align: "left" | "right" };
};
export type HouseModel = {
  rooms: RoomModel[];
  byId: Record<string, RoomModel>;
  walls: Wall[];
  stairs: Stair[];
  doors: Record<string, Point>;
  floors: number[];
  w: number;
  d: number;
  top: number;
};

const pairKey = (a: string, b: string): string => (a < b ? `${a}~${b}` : `${b}~${a}`);
const round = (v: number): number => Math.round(v * 100) / 100;

function subtract(rect: Rect, hole: Rect): Rect[] {
  const x0 = Math.max(rect.x0, hole.x0);
  const x1 = Math.min(rect.x1, hole.x1);
  const z0 = Math.max(rect.z0, hole.z0);
  const z1 = Math.min(rect.z1, hole.z1);
  if (x0 >= x1 || z0 >= z1) return [rect];
  const out: Rect[] = [];
  if (z0 > rect.z0) out.push({ x0: rect.x0, x1: rect.x1, z0: rect.z0, z1: z0 });
  if (z1 < rect.z1) out.push({ x0: rect.x0, x1: rect.x1, z0: z1, z1: rect.z1 });
  if (x0 > rect.x0) out.push({ x0: rect.x0, x1: x0, z0, z1 });
  if (x1 < rect.x1) out.push({ x0: x1, x1: rect.x1, z0, z1 });
  return out.filter((r) => r.x1 - r.x0 > 0.02 && r.z1 - r.z0 > 0.02);
}

function furnish(room: Room, rect: Rect): { blocks: Block[]; stand: { x: number; z: number } } {
  const W = rect.x1 - rect.x0;
  const D = rect.z1 - rect.z0;
  const blocks: Block[] = [];
  const add = (name: string, lx: number, lz: number, w: number, d: number, h: number, y = 0, tone: Block["tone"] = "mass") => {
    const x0 = Math.max(0.08, lx);
    const z0 = Math.max(0.08, lz);
    const x1 = Math.min(W - 0.08, lx + w);
    const z1 = Math.min(D - 0.08, lz + d);
    if (x1 - x0 < 0.2 || z1 - z0 < 0.2) return;
    blocks.push({ key: `${room.id}:${name}`, x: rect.x0 + (x0 + x1) / 2, z: rect.z0 + (z0 + z1) / 2, w: x1 - x0, d: z1 - z0, h, y, tone });
  };
  let stand = { x: 0.5, z: 0.5 };
  if (room.kind === "living") {
    const len = Math.min(2.2, D - 1.6);
    const z = (D - len) / 2;
    add("rug", 1.15, z - 0.1, 1.5, len + 0.2, 0.02, 0, "soft");
    add("sofa", 0.14, z, 0.92, len, 0.42);
    add("sofa-back", 0.14, z, 0.26, len, 0.8);
    add("table", 1.55, D / 2 - 0.5, 0.6, 1.0, 0.32);
    add("console", 0.35, 0.1, 1.3, 0.4, 0.48);
    add("screen", 0.45, 0.2, 1.1, 0.06, 0.62, 0.48, "dark");
    stand = { x: 0.68, z: 0.55 };
  } else if (room.kind === "kitchen") {
    add("counter", 0.1, 0.35, 0.62, D - 0.7, 0.9);
    add("counter-top", 0.08, 0.33, 0.66, D - 0.66, 0.04, 0.9, "soft");
    add("counter-back", 0.7, D - 0.72, Math.min(1.9, W * 0.4), 0.62, 0.9);
    add("table", W * 0.6, D * 0.62, 1.4, 0.85, 0.05, 0.7, "soft");
    add("table-leg", W * 0.6 + 0.55, D * 0.62 + 0.3, 0.3, 0.25, 0.7);
    stand = { x: 0.5, z: 0.42 };
  } else if (room.kind === "bedroom") {
    add("rug", 0.9, 1.5, 1.7, 1.3, 0.02, 0, "soft");
    add("bed", 0.14, 0.3, 2.05, 1.5, 0.34);
    add("mattress", 0.24, 0.36, 1.9, 1.38, 0.14, 0.34, "soft");
    add("headboard", 0.1, 0.3, 0.1, 1.5, 0.9);
    add("pillow", 0.34, 0.5, 0.36, 1.1, 0.1, 0.48, "mass");
    add("bedside", 0.14, 1.9, 0.45, 0.45, 0.48);
    stand = { x: 0.62, z: 0.7 };
  } else if (room.kind === "study") {
    add("desk", 0.3, 0.1, 1.5, 0.62, 0.05, 0.7, "soft");
    add("desk-side", 0.3, 0.1, 0.06, 0.62, 0.7);
    add("desk-side-2", 1.74, 0.1, 0.06, 0.62, 0.7);
    add("monitor", 0.75, 0.2, 0.6, 0.05, 0.36, 0.82, "dark");
    add("chair", 0.82, 0.86, 0.46, 0.46, 0.46);
    stand = { x: 0.66, z: 0.62 };
  } else if (room.kind === "bathroom") {
    add("bath", 0.12, 0.45, 0.78, 1.7, 0.56);
    add("bath-water", 0.2, 0.53, 0.62, 1.54, 0.02, 0.56, "soft");
    add("basin", W * 0.42, D - 0.55, 0.62, 0.45, 0.84);
    add("basin-top", W * 0.42 + 0.08, D - 0.49, 0.46, 0.33, 0.02, 0.84, "soft");
    add("toilet", W * 0.7, D - 0.74, 0.4, 0.5, 0.42);
    add("cistern", W * 0.7, D - 0.3, 0.4, 0.2, 0.82);
    stand = { x: 0.55, z: 0.42 };
  }
  return { blocks, stand: { x: rect.x0 + W * stand.x, z: rect.z0 + D * stand.z } };
}

export function buildHouse(rooms: Room[], edges: Edge[]): HouseModel {
  const minX = Math.min(...rooms.map((r) => r.plan.x));
  const minZ = Math.min(...rooms.map((r) => r.plan.y));
  const maxX = Math.max(...rooms.map((r) => r.plan.x + r.plan.w));
  const maxZ = Math.max(...rooms.map((r) => r.plan.y + r.plan.h));
  const ox = (minX + maxX) / 2;
  const oz = (minZ + maxZ) / 2;
  const floors = [...new Set(rooms.map((r) => r.floor))].sort((a, b) => a - b);
  const rectOf = (r: Room): Rect => ({ x0: round(r.plan.x - ox), z0: round(r.plan.y - oz), x1: round(r.plan.x + r.plan.w - ox), z1: round(r.plan.y + r.plan.h - oz) });
  const rects: Record<string, Rect> = Object.fromEntries(rooms.map((r) => [r.id, rectOf(r)]));
  const roomOf: Record<string, Room> = Object.fromEntries(rooms.map((r) => [r.id, r]));
  const edgeBetween = new Map<string, Edge>();
  for (const e of edges) edgeBetween.set(pairKey(e.a, e.b), e);

  type Side = { room: string; from: number; to: number; nx: number; nz: number };
  const lines = new Map<string, { floor: number; along: "x" | "z"; at: number; sides: Side[] }>();
  const push = (floor: number, along: "x" | "z", at: number, side: Side) => {
    const key = `${floor}|${along}|${at.toFixed(2)}`;
    const line = lines.get(key) ?? { floor, along, at, sides: [] };
    line.sides.push(side);
    lines.set(key, line);
  };
  for (const r of rooms) {
    const q = rects[r.id];
    push(r.floor, "x", q.z0, { room: r.id, from: q.x0, to: q.x1, nx: 0, nz: -1 });
    push(r.floor, "x", q.z1, { room: r.id, from: q.x0, to: q.x1, nx: 0, nz: 1 });
    push(r.floor, "z", q.x0, { room: r.id, from: q.z0, to: q.z1, nx: -1, nz: 0 });
    push(r.floor, "z", q.x1, { room: r.id, from: q.z0, to: q.z1, nx: 1, nz: 0 });
  }

  type Shared = { line: string; floor: number; along: "x" | "z"; at: number; from: number; to: number; a: string; b: string };
  const walls: Wall[] = [];
  const shared: Shared[] = [];
  for (const [key, line] of lines) {
    const cuts = [...new Set(line.sides.flatMap((s) => [s.from, s.to]))].sort((a, b) => a - b);
    for (let i = 0; i < cuts.length - 1; i += 1) {
      const from = cuts[i];
      const to = cuts[i + 1];
      if (to - from < 0.05) continue;
      const cover = line.sides.filter((s) => s.from <= from + 0.01 && s.to >= to - 0.01);
      if (cover.length === 1) {
        walls.push({ key: `${key}|${from}`, floor: line.floor, room: cover[0].room, along: line.along, at: line.at, from, to, exterior: true, nx: cover[0].nx, nz: cover[0].nz });
      } else if (cover.length > 1) {
        shared.push({ line: key, floor: line.floor, along: line.along, at: line.at, from, to, a: cover[0].room, b: cover[1].room });
      }
    }
  }

  const doors: Record<string, Point> = {};
  const widest = new Map<string, Shared>();
  for (const s of shared) {
    const k = pairKey(s.a, s.b);
    const best = widest.get(k);
    if (edgeBetween.has(k) && (!best || s.to - s.from > best.to - best.from)) widest.set(k, s);
  }
  for (const s of shared) {
    const k = pairKey(s.a, s.b);
    const edge = widest.get(k) === s ? edgeBetween.get(k) : undefined;
    const base = { floor: s.floor, room: s.a, along: s.along, at: s.at, exterior: false, nx: 0, nz: 0 };
    if (!edge) {
      walls.push({ ...base, key: `${s.line}|${s.from}`, from: s.from, to: s.to });
      continue;
    }
    const len = s.to - s.from;
    const mid = (s.from + s.to) / 2;
    const gap = edge.via === "open" ? Math.max(0.8, len - 0.7) : Math.min(0.95, Math.max(0.6, len - 0.3));
    doors[k] = s.along === "x" ? { x: mid, z: s.at, f: s.floor } : { x: s.at, z: mid, f: s.floor };
    if (mid - gap / 2 - s.from > 0.05) walls.push({ ...base, key: `${s.line}|${s.from}`, from: s.from, to: mid - gap / 2 });
    if (s.to - (mid + gap / 2) > 0.05) walls.push({ ...base, key: `${s.line}|${s.from}b`, from: mid + gap / 2, to: s.to });
  }

  const stairs: Stair[] = [];
  const holes: Record<string, Rect[]> = {};
  for (const e of edges) {
    const a = roomOf[e.a];
    const b = roomOf[e.b];
    if (!a || !b || a.floor === b.floor) continue;
    const lower = a.floor < b.floor ? a : b;
    const upper = a.floor < b.floor ? b : a;
    const L = rects[lower.id];
    const U = rects[upper.id];
    let o: Rect = { x0: Math.max(L.x0, U.x0), x1: Math.min(L.x1, U.x1), z0: Math.max(L.z0, U.z0), z1: Math.min(L.z1, U.z1) };
    if (o.x1 - o.x0 < 0.6 || o.z1 - o.z0 < 0.6) o = L;
    const width = Math.min(0.82, o.x1 - o.x0 - 0.5);
    const depth = o.z1 - o.z0;
    const run = Math.max(1.2, Math.min(3.4, depth - 1.9));
    const z = o.z0 + Math.max(0.7, (depth - run) * 0.42);
    const right = (o.x0 + o.x1) / 2 >= 0;
    const x = right ? o.x1 - 0.1 - width / 2 : o.x0 + 0.1 + width / 2;
    const hole = { x0: x - width / 2 - 0.04, x1: x + width / 2 + 0.04, z0: z + run * 0.28, z1: z + run + 0.05 };
    stairs.push({
      key: e.id,
      floor: lower.floor,
      x,
      z,
      width,
      run,
      steps: 13,
      bottom: { x, z: z - 0.35, f: lower.floor },
      top: { x, z: z + run + 0.4, f: upper.floor },
      hole,
      upper: upper.id,
    });
    (holes[upper.id] ??= []).push(hole);
  }

  const lo = { x: round(minX - ox), z: round(minZ - oz) };
  const hi = { x: round(maxX - ox), z: round(maxZ - oz) };
  const models: RoomModel[] = rooms.map((r) => {
    const rect = rects[r.id];
    const w = rect.x1 - rect.x0;
    const d = rect.z1 - rect.z0;
    const { blocks, stand } = furnish(r, rect);
    let slabs: Rect[] = [rect];
    for (const hole of holes[r.id] ?? []) slabs = slabs.flatMap((s) => subtract(s, hole));
    const outer = walls.filter((wall) => wall.exterior && wall.room === r.id && wall.to - wall.from >= 1.2);
    const order = (wall: Wall): number => (wall.nz === -1 ? 0 : wall.nx === 1 ? 1 : wall.nz === 1 ? 2 : 3);
    const host = [...outer].sort((p, q) => order(p) - order(q))[0];
    let radiator: RoomModel["radiator"] = null;
    if (host) {
      const len = Math.min(1.05, host.to - host.from - 0.4);
      const c = host.from + (host.to - host.from) * 0.78;
      const mid = Math.min(host.to - 0.2 - len / 2, Math.max(host.from + 0.2 + len / 2, c));
      radiator = host.along === "x" ? { x: mid, z: host.at - host.nz * 0.13, len, along: "x", nx: host.nx, nz: host.nz } : { x: host.at - host.nx * 0.13, z: mid, len, along: "z", nx: host.nx, nz: host.nz };
    }
    const kitchen = r.kind === "kitchen";
    const bath = r.kind === "bathroom";
    return {
      id: r.id,
      floor: r.floor,
      rect,
      cx: (rect.x0 + rect.x1) / 2,
      cz: (rect.z0 + rect.z1) / 2,
      w,
      d,
      stand,
      slabs,
      blocks,
      radiator,
      wet: bath ? { x: rect.x0 + 0.5, z: rect.z0 + 0.75, top: 1.75, bottom: 0.58 } : kitchen ? { x: rect.x0 + 0.4, z: rect.z0 + d * 0.72, top: 1.3, bottom: 0.94 } : { x: rect.x1 - 0.4, z: rect.z1 - 0.4, top: 0.9, bottom: 0.02 },
      appliance: kitchen ? { x: rect.x0 + 0.4, z: rect.z0 + 0.75, y: 0.96, dz: 0.62 } : { x: rect.x1 - 0.45, z: rect.z0 + 0.5, y: 0.1, dz: 0.5 },
      csi: [
        { x: rect.x0 + 0.22, z: rect.z1 - 0.22 },
        { x: rect.x1 - 0.22, z: rect.z0 + 0.22 },
      ],
      label:
        rect.z0 <= lo.z + 0.01
          ? { x: rect.x0 + 0.1, y: 1.3, z: rect.z0 + 0.1, align: "left" }
          : rect.z1 >= hi.z - 0.01
            ? { x: rect.x0 + 0.1, y: 0, z: rect.z1 + 0.3, align: "left" }
            : rect.x0 <= lo.x + 0.01
              ? { x: rect.x0 - 0.15, y: 1.2, z: (rect.z0 + rect.z1) / 2, align: "right" }
              : { x: rect.x1 + 0.15, y: 1.2, z: (rect.z0 + rect.z1) / 2, align: "left" },
    };
  });

  return {
    rooms: models,
    byId: Object.fromEntries(models.map((m) => [m.id, m])),
    walls,
    stairs,
    doors,
    floors,
    w: maxX - minX,
    d: maxZ - minZ,
    top: (floors.length - 1) * FLOOR_H + WALL_HIGH,
  };
}

export function roomAt(model: HouseModel, floor: number, x: number, z: number): string | null {
  for (const r of model.rooms) {
    if (r.floor === floor && x >= r.rect.x0 && x <= r.rect.x1 && z >= r.rect.z0 && z <= r.rect.z1) return r.id;
  }
  return null;
}

export function walkPath(model: HouseModel, ids: string[], from: Point, to: Point): Point[] {
  const points: Point[] = [from];
  for (let i = 0; i < ids.length - 1; i += 1) {
    const a = model.byId[ids[i]];
    const b = model.byId[ids[i + 1]];
    if (!a || !b) continue;
    if (a.floor !== b.floor) {
      const stair = model.stairs.find((s) => (s.upper === a.id || s.upper === b.id) && (s.floor === a.floor || s.floor === b.floor));
      if (stair) {
        const up = a.floor < b.floor;
        const lo = up ? a : b;
        const hi = up ? b : a;
        const foot = { x: Math.min(lo.rect.x1 - 0.3, Math.max(lo.rect.x0 + 0.3, stair.bottom.x)), z: stair.bottom.z, f: lo.floor };
        const head = { x: Math.min(hi.rect.x1 - 0.3, Math.max(hi.rect.x0 + 0.3, stair.top.x)), z: stair.top.z, f: hi.floor };
        points.push(...(up ? [foot, head] : [head, foot]));
      }
      continue;
    }
    const door = model.doors[pairKey(a.id, b.id)];
    if (door) points.push(door);
  }
  points.push(to);
  return points;
}

export function slotAt(room: RoomModel, index: number, count: number): Point {
  if (count <= 1) return { x: room.stand.x, z: room.stand.z, f: room.floor };
  const r = Math.min(0.5, Math.min(room.w, room.d) / 2 - 0.35);
  const a = (index / count) * Math.PI * 2 + Math.PI / 5;
  return { x: room.stand.x + Math.cos(a) * r, z: room.stand.z + Math.sin(a) * r, f: room.floor };
}
