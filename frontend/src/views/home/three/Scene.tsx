import type { Edge, Person } from "@hackathon418/shared";
import { Line, OrbitControls, QuadraticBezierLine } from "@react-three/drei";
import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { memo, useEffect, useLayoutEffect, useMemo, useRef, type ReactNode } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { ChartTokens } from "@/design/tokens";
import { roomPath } from "../geometry";
import { FLOOR_GAP, FLOOR_H, SLAB, WALL_HIGH, WALL_LOW, roomAt, slotAt, walkPath, type HouseModel, type Point, type RoomModel, type Wall } from "./model";

export type Layers = { people: boolean; light: boolean; heat: boolean; signals: boolean; labels: boolean };
export type View = "home" | "front" | "top";
export type Anchor = { x: number; y: number; z: number; f: number };
export type Stage = {
  offset: THREE.Vector3;
  explode: number;
  flat: number;
  anchors: Map<string, Anchor>;
  drag: { person: string; x: number; y: number; z: number } | null;
  labels: HTMLDivElement | null;
  pick: (clientX: number, clientY: number) => { room: string | null; x: number; y: number; z: number } | null;
  fly: (view: View | { room: string }) => void;
  orbit: (az: number, pol: number) => void;
  zoom: (factor: number) => void;
  setExplode: (on: boolean) => void;
  enter: () => void;
  leave: (done: () => void) => void;
  lock: (locked: boolean) => void;
  invalidate: () => void;
};

export function createStage(): Stage {
  return {
    offset: new THREE.Vector3(0, FLOOR_H, 0),
    explode: 1,
    flat: 1,
    anchors: new Map(),
    drag: null,
    labels: null,
    pick: () => null,
    fly: () => {},
    orbit: () => {},
    zoom: () => {},
    setExplode: () => {},
    enter: () => {},
    leave: (done) => done(),
    lock: () => {},
    invalidate: () => {},
  };
}

export type RoomLive = {
  light: number;
  hasLight: boolean;
  heating: boolean;
  hasHeating: boolean;
  tempC: number | undefined;
  csi: "none" | "idle" | "present" | "moving";
  water: number;
  leak: boolean;
  appliances: { id: string; label: string }[];
};
export type FigureSpec = { person: Person; room: string | null; index: number; count: number; prob: number; truth: string | null; heading: { room: string; prob: number } | null; away: boolean };
export type SoundSpec = { id: string; room: string; t0: number };

export type SceneProps = {
  model: HouseModel;
  edges: Edge[];
  stage: Stage;
  tokens: ChartTokens;
  dark: boolean;
  layers: Layers;
  bare: boolean;
  hour: number;
  live: boolean;
  reduced: boolean;
  rooms: Record<string, RoomLive>;
  figures: FigureSpec[];
  sounds: SoundSpec[];
  selectedRoom: string | null;
  selectedPerson: string | null;
  posterior: Record<string, number> | null;
  hoverRoom: string | null;
  dropRoom: string | null;
  canDrag: boolean;
  onHover: (room: string | null, event?: PointerEvent) => void;
  onSelectRoom: (room: string) => void;
  onPersonDown: (person: string, event: PointerEvent) => void;
};

export const WARM = "#ffe8c6";
const FOV = 30;
const ease = (k: number): number => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));
const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;

type Palette = ReturnType<typeof makePalette>;
function makePalette(tokens: ChartTokens, dark: boolean) {
  const mix = (a: string, b: string, t: number) => new THREE.Color(a).lerp(new THREE.Color(b), t);
  return {
    plate: mix(tokens.ground, tokens.ink, dark ? 0.1 : 0.16),
    floor: dark ? mix(tokens.raised, tokens.ink, 0.25) : mix(tokens.well, tokens.ink, 0.1),
    wall: dark ? mix(tokens.raised, tokens.ink, 0.5) : mix(tokens.well, tokens.ink, 0.02),
    cap: dark ? mix(tokens.raised, tokens.ink, 0.92) : mix(tokens.well, tokens.ink, 0.72),
    mass: dark ? mix(tokens.raised, tokens.ink, 0.3) : mix(tokens.well, tokens.ink, 0.16),
    soft: dark ? mix(tokens.raised, tokens.ink, 0.5) : mix(tokens.well, tokens.ink, 0.04),
    dim: dark ? mix(tokens.well, tokens.ink, 0.06) : mix(tokens.well, tokens.ink, 0.66),
    ink: new THREE.Color(tokens.ink),
    ink2: new THREE.Color(tokens.ink2),
    line: new THREE.Color(tokens.line),
    heat: new THREE.Color(tokens.domain.heat),
    water: new THREE.Color(tokens.domain.water),
    radio: new THREE.Color(tokens.domain.radio),
    sound: new THREE.Color(tokens.domain.sound),
    electricity: new THREE.Color(tokens.domain.electricity),
    crit: new THREE.Color(tokens.crit),
    well: new THREE.Color(tokens.well),
  };
}

type Pose = { az: number; pol: number; dist: number; tx: number; ty: number; tz: number };

function Rig({ model, stage, reduced }: { model: HouseModel; stage: Stage; reduced: boolean }) {
  const camera = useThree((s) => s.camera);
  const invalidate = useThree((s) => s.invalidate);
  const size = useThree((s) => s.size);
  const controls = useRef<OrbitControlsImpl>(null);
  const tween = useRef<{ t0: number; dur: number; from: Pose; to: Pose; flat: [number, number]; explode: [number, number]; done?: () => void } | null>(null);
  const aspect = useRef(1);
  const framed = useRef<[number, number] | null>(null);
  aspect.current = size.width / Math.max(1, size.height);
  const levels = Math.max(1, model.floors.length);
  const spreadX = (model.w + FLOOR_GAP) * (levels - 1);

  const api = useMemo(() => {
    const syncOffset = () => {
      const spread = Math.max(stage.explode, stage.flat);
      const up = 1 - stage.flat;
      stage.offset.set((model.w + FLOOR_GAP) * spread, (FLOOR_H * (1 - stage.explode) + 0.45 * stage.explode + Math.sin(Math.PI * stage.explode) * 1.1) * up, 0);
    };
    const poseFor = (az: number, pol: number, explode: number, flat: number): Pose => {
      const spread = Math.max(explode, flat);
      const m = 1.15;
      const lo = new THREE.Vector3(-model.w / 2 - m, -0.3, -model.d / 2 - m);
      const hi = new THREE.Vector3(model.w / 2 + spreadX * spread + m, flat > 0.5 ? 0.2 : explode > 0.5 ? WALL_HIGH + 0.8 : model.top + 0.3, model.d / 2 + m);
      const sp = Math.sin(pol);
      const back = new THREE.Vector3(sp * Math.sin(az), Math.cos(pol), sp * Math.cos(az));
      const right = new THREE.Vector3(Math.cos(az), 0, -Math.sin(az));
      const up = new THREE.Vector3().crossVectors(back, right);
      const tanV = Math.tan(THREE.MathUtils.degToRad(FOV / 2));
      const tanH = tanV * aspect.current * 0.95;
      const t = lo.clone().add(hi).multiplyScalar(0.5);
      const v = new THREE.Vector3();
      let dist = 10;
      for (let pass = 0; pass < 4; pass += 1) {
        dist = 0;
        const seen: [number, number, number][] = [];
        for (let i = 0; i < 8; i += 1) {
          v.set(i & 1 ? hi.x : lo.x, i & 2 ? hi.y : lo.y, i & 4 ? hi.z : lo.z).sub(t);
          const r = v.dot(right);
          const u = v.dot(up);
          const f = v.dot(back);
          seen.push([r, u, f]);
          dist = Math.max(dist, f + Math.abs(r) / tanH, f + Math.abs(u) / (tanV * 0.86));
        }
        const a = seen.map(([r, , f]) => r / (dist - f));
        const b = seen.map(([, u, f]) => u / (dist - f));
        t.addScaledVector(right, ((Math.min(...a) + Math.max(...a)) / 2) * dist).addScaledVector(up, ((Math.min(...b) + Math.max(...b)) / 2) * dist);
      }
      return { az, pol, dist, tx: t.x, ty: t.y, tz: t.z };
    };
    const current = (): Pose => {
      const t = controls.current?.target ?? new THREE.Vector3();
      const v = camera.position.clone().sub(t);
      const dist = v.length() || 1;
      return { az: Math.atan2(v.x, v.z), pol: Math.acos(clamp(v.y / dist, -1, 1)), dist, tx: t.x, ty: t.y, tz: t.z };
    };
    const apply = (p: Pose) => {
      const s = Math.sin(p.pol);
      camera.position.set(p.tx + p.dist * s * Math.sin(p.az), p.ty + p.dist * Math.cos(p.pol), p.tz + p.dist * s * Math.cos(p.az));
      controls.current?.target.set(p.tx, p.ty, p.tz);
      camera.lookAt(p.tx, p.ty, p.tz);
      controls.current?.update();
    };
    const go = (to: Pose, opts: { dur?: number; flat?: number; explode?: number; done?: () => void } = {}) => {
      const flat = opts.flat ?? stage.flat;
      const explode = opts.explode ?? stage.explode;
      if (reduced || opts.dur === 0) {
        stage.flat = flat;
        stage.explode = explode;
        syncOffset();
        apply(to);
        tween.current = null;
        if (controls.current) controls.current.enabled = true;
        invalidate();
        opts.done?.();
        return;
      }
      if (controls.current) controls.current.enabled = false;
      tween.current = { t0: performance.now(), dur: opts.dur ?? 900, from: current(), to, flat: [stage.flat, flat], explode: [stage.explode, explode], done: opts.done };
      invalidate();
    };
    const HOME: [number, number] = [0.5, 0.9];
    return { syncOffset, poseFor, current, apply, go, HOME };
  }, [camera, invalidate, model, reduced, spreadX, stage]);

  useLayoutEffect(() => {
    stage.invalidate = invalidate;
    stage.lock = (locked) => {
      if (controls.current && !tween.current) controls.current.enabled = !locked;
    };
    stage.fly = (view) => {
      if (typeof view === "object") {
        const room = model.byId[view.room];
        if (!room) return;
        const now = api.current();
        framed.current = null;
        const pol = clamp(now.pol, 0.5, 1.05);
        api.go({ az: now.az, pol, dist: Math.max(room.w, room.d) * 1.5 + 7, tx: room.cx + stage.offset.x * room.floor, ty: stage.offset.y * room.floor + 0.4, tz: room.cz });
        return;
      }
      const [az, pol] = view === "front" ? [0, 1.2] : view === "top" ? [0, 0.02] : api.HOME;
      const explode = view === "home" || stage.explode > 0.5 ? 1 : 0;
      framed.current = [az, pol];
      api.go(api.poseFor(az, pol, explode, 0), { flat: 0, explode });
    };
    stage.orbit = (az, pol) => {
      const now = api.current();
      framed.current = null;
      api.go({ ...now, az: now.az + az, pol: clamp(now.pol + pol, 0.02, 1.5) }, { dur: 200 });
    };
    stage.zoom = (factor) => {
      const now = api.current();
      framed.current = null;
      api.go({ ...now, dist: clamp(now.dist * factor, 6, 70) }, { dur: 200 });
    };
    stage.setExplode = (on) => {
      const now = api.current();
      const pol = Math.max(now.pol, 0.5);
      framed.current = [now.az, pol];
      api.go(api.poseFor(now.az, pol, on ? 1 : 0, 0), { explode: on ? 1 : 0, flat: 0, dur: 1000 });
    };
    stage.enter = () => {
      stage.flat = 1;
      api.syncOffset();
      api.apply(api.poseFor(0, 0.02, stage.explode, 1));
      invalidate();
      framed.current = api.HOME;
      api.go(api.poseFor(api.HOME[0], api.HOME[1], stage.explode > 0.5 ? 1 : 0, 0), { flat: 0, dur: 950 });
    };
    stage.leave = (done) => api.go(api.poseFor(0, 0.02, stage.explode, 1), { flat: 1, dur: 700, done });
  }, [api, invalidate, model, stage]);

  useLayoutEffect(() => {
    api.syncOffset();
    api.apply(api.poseFor(0, 0.02, stage.explode, stage.flat > 0.5 ? 1 : 0));
    if (stage.flat <= 0.5) api.apply(api.poseFor(api.HOME[0], api.HOME[1], stage.explode > 0.5 ? 1 : 0, 0));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!framed.current || tween.current || stage.flat > 0.5) return;
    api.apply(api.poseFor(framed.current[0], framed.current[1], stage.explode > 0.5 ? 1 : 0, 0));
    invalidate();
  }, [size.width, size.height, api, invalidate, stage]);

  useFrame(() => {
    const t = tween.current;
    if (!t) return;
    const k = clamp((performance.now() - t.t0) / t.dur, 0, 1);
    const e = ease(k);
    let daz = t.to.az - t.from.az;
    while (daz > Math.PI) daz -= 2 * Math.PI;
    while (daz < -Math.PI) daz += 2 * Math.PI;
    stage.flat = lerp(t.flat[0], t.flat[1], e);
    stage.explode = lerp(t.explode[0], t.explode[1], e);
    api.syncOffset();
    api.apply({
      az: t.from.az + daz * e,
      pol: lerp(t.from.pol, t.to.pol, e),
      dist: lerp(t.from.dist, t.to.dist, e),
      tx: lerp(t.from.tx, t.to.tx, e),
      ty: lerp(t.from.ty, t.to.ty, e),
      tz: lerp(t.from.tz, t.to.tz, e),
    });
    if (k >= 1) {
      tween.current = null;
      if (controls.current) controls.current.enabled = true;
      if (framed.current && stage.flat < 0.5) api.apply(api.poseFor(framed.current[0], framed.current[1], stage.explode > 0.5 ? 1 : 0, 0));
      t.done?.();
    }
    invalidate();
  });

  return <OrbitControls ref={controls} makeDefault onStart={() => (framed.current = null)} enableDamping dampingFactor={0.12} minDistance={6} maxDistance={70} maxPolarAngle={1.5} zoomSpeed={0.8} rotateSpeed={0.7} />;
}

const SKY: { h: number; sun: string; sunI: number; sky: string; ground: string; hemi: number; bgD: string; bgL: string }[] = [
  { h: 0, sun: "#9db0ee", sunI: 1.5, sky: "#5d70ad", ground: "#232b4a", hemi: 2.5, bgD: "#070a16", bgL: "#b3bbcf" },
  { h: 5.5, sun: "#9db0ee", sunI: 1.5, sky: "#5d70ad", ground: "#232b4a", hemi: 2.5, bgD: "#070a16", bgL: "#b3bbcf" },
  { h: 7.5, sun: "#ffb48a", sunI: 1.6, sky: "#93a2c6", ground: "#3a3340", hemi: 0.75, bgD: "#171826", bgL: "#ecdfda" },
  { h: 12, sun: "#fff4e2", sunI: 2.7, sky: "#d3deec", ground: "#5a5e63", hemi: 1.0, bgD: "#161a1f", bgL: "#f6f7f7" },
  { h: 16, sun: "#ffe6c2", sunI: 2.3, sky: "#c6d1e0", ground: "#5a5e63", hemi: 0.9, bgD: "#16191e", bgL: "#f3f3f0" },
  { h: 18.5, sun: "#ff9462", sunI: 1.2, sky: "#8183b0", ground: "#40303a", hemi: 0.65, bgD: "#191320", bgL: "#e8d8d3" },
  { h: 20.5, sun: "#9db0ee", sunI: 1.5, sky: "#5d70ad", ground: "#232b4a", hemi: 2.5, bgD: "#070a16", bgL: "#b3bbcf" },
  { h: 24, sun: "#9db0ee", sunI: 1.5, sky: "#5d70ad", ground: "#232b4a", hemi: 2.5, bgD: "#070a16", bgL: "#b3bbcf" },
];

function Sky({ hour, bare, dark, well, reduced }: { hour: number; bare: boolean; dark: boolean; well: THREE.Color; reduced: boolean }) {
  const scene = useThree((s) => s.scene);
  const invalidate = useThree((s) => s.invalidate);
  const sun = useRef<THREE.DirectionalLight>(null);
  const hemi = useRef<THREE.HemisphereLight>(null);
  const goal = useMemo(() => {
    const out = { sun: new THREE.Color("#ffffff"), sunI: dark ? 1 : 1.6, sky: new THREE.Color("#b8bcc4"), ground: new THREE.Color("#4a4c50"), hemi: dark ? 0.55 : 1, bg: well.clone(), pos: new THREE.Vector3(-5, 12, 7) };
    if (bare) return out;
    let i = 0;
    while (i < SKY.length - 2 && SKY[i + 1].h <= hour) i += 1;
    const a = SKY[i];
    const b = SKY[i + 1];
    const t = clamp((hour - a.h) / (b.h - a.h || 1), 0, 1);
    out.sun.set(a.sun).lerp(new THREE.Color(b.sun), t);
    out.sunI = lerp(a.sunI, b.sunI, t) * (dark ? 0.62 : 1);
    out.sky.set(a.sky).lerp(new THREE.Color(b.sky), t);
    out.ground.set(a.ground).lerp(new THREE.Color(b.ground), t);
    out.hemi = lerp(a.hemi, b.hemi, t) * (dark ? 0.6 : 1.25);
    if (!dark) {
      out.sky.lerp(new THREE.Color("#c6c9ce"), 0.65);
      out.ground.lerp(new THREE.Color("#8f9195"), 0.65);
      out.sun.lerp(new THREE.Color("#ffffff"), 0.4);
      out.hemi = Math.min(out.hemi, 1.4);
    }
    out.bg.set(dark ? a.bgD : a.bgL).lerp(new THREE.Color(dark ? b.bgD : b.bgL), t);
    const angle = ((hour - 6) / 12) * Math.PI;
    if (angle > 0.06 && angle < Math.PI - 0.06) out.pos.set(-Math.cos(angle) * 11, 3 + Math.sin(angle) * 12, 7);
    else out.pos.set(-6, 11, 5);
    return out;
  }, [hour, bare, dark, well]);
  const first = useRef(true);

  useEffect(() => {
    if (!(scene.background instanceof THREE.Color)) scene.background = goal.bg.clone();
    invalidate();
  }, [goal, scene, invalidate]);

  useFrame((_, dt) => {
    const s = sun.current;
    const h = hemi.current;
    const bg = scene.background;
    if (!s || !h || !(bg instanceof THREE.Color)) return;
    const k = first.current || reduced ? 1 : 1 - Math.exp(-dt * 2.5);
    first.current = false;
    const far = Math.abs(s.intensity - goal.sunI) + s.position.distanceTo(goal.pos) * 0.05 + Math.abs(bg.r - goal.bg.r) + Math.abs(bg.b - goal.bg.b) + Math.abs(h.intensity - goal.hemi);
    s.color.lerp(goal.sun, k);
    s.intensity = lerp(s.intensity, goal.sunI, k);
    s.position.lerp(goal.pos, k);
    h.color.lerp(goal.sky, k);
    h.groundColor.lerp(goal.ground, k);
    h.intensity = lerp(h.intensity, goal.hemi, k);
    bg.lerp(goal.bg, k);
    if (far > 0.004) invalidate();
  });

  return (
    <>
      <hemisphereLight ref={hemi} intensity={0.8} />
      <directionalLight ref={sun} castShadow intensity={1.5} position={[-5, 12, 7]} shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.04}>
        <orthographicCamera attach="shadow-camera" args={[-16, 16, 14, -14, 1, 60]} />
      </directionalLight>
    </>
  );
}

function FloorGroup({ index, stage, children }: { index: number; stage: Stage; children: ReactNode }) {
  const ref = useRef<THREE.Group>(null);
  useFrame(() => {
    ref.current?.position.set(stage.offset.x * index, stage.offset.y * index, stage.offset.z * index);
  });
  return <group ref={ref}>{children}</group>;
}

function Squash({ stage, children }: { stage: Stage; children: ReactNode }) {
  const ref = useRef<THREE.Group>(null);
  useFrame(() => {
    if (ref.current) ref.current.scale.y = Math.max(0.03, 1 - stage.flat * 0.97);
  });
  return <group ref={ref}>{children}</group>;
}

const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1);

function Walls({ walls, stage, wall, cap }: { walls: Wall[]; stage: Stage; wall: THREE.Material; cap: THREE.Material }) {
  const group = useRef<THREE.Group>(null);
  const materials = useMemo(() => [wall, wall, cap, wall, wall, wall], [wall, cap]);
  const invalidate = useThree((s) => s.invalidate);
  const controls = useThree((s) => s.controls) as OrbitControlsImpl | null;
  const camera = useThree((s) => s.camera);
  const dir = useMemo(() => new THREE.Vector3(), []);
  const snap = useRef(true);
  useFrame((_, dt) => {
    const g = group.current;
    if (!g) return;
    dir.copy(camera.position);
    if (controls) dir.sub(controls.target);
    const steep = dir.y / (dir.length() || 1) > 0.9;
    dir.y = 0;
    dir.normalize();
    const k = snap.current ? 1 : 1 - Math.exp(-dt * 9);
    snap.current = false;
    const rise = Math.max(0.03, 1 - stage.flat * 0.97);
    let moving = false;
    for (const mesh of g.children) {
      const w = mesh.userData.wall as Wall;
      const open = !w.exterior || steep || w.nx * dir.x + w.nz * dir.z > 0.12;
      const goal = (open ? WALL_LOW : WALL_HIGH) * rise;
      const h = Math.abs(mesh.scale.y - goal) < 0.004 ? goal : lerp(mesh.scale.y, goal, k);
      if (h !== mesh.scale.y) moving = true;
      mesh.scale.y = h;
      mesh.position.y = h / 2;
    }
    if (moving) invalidate();
  });
  return (
    <group ref={group}>
      {walls.map((w) => {
        const thick = w.exterior ? 0.16 : 0.1;
        const len = w.to - w.from + (w.exterior ? thick : 0);
        const mid = (w.from + w.to) / 2;
        return (
          <mesh
            key={w.key}
            geometry={UNIT_BOX}
            material={materials}
            userData={{ wall: w }}
            position={w.along === "x" ? [mid, WALL_LOW / 2, w.at] : [w.at, WALL_LOW / 2, mid]}
            scale={w.along === "x" ? [len, WALL_LOW, thick] : [thick, WALL_LOW, len]}
            castShadow
            receiveShadow
          />
        );
      })}
    </group>
  );
}

function outline(room: RoomModel, inset: number, y: number): [number, number, number][] {
  const { x0, x1, z0, z1 } = room.rect;
  return [
    [x0 + inset, y, z0 + inset],
    [x1 - inset, y, z0 + inset],
    [x1 - inset, y, z1 - inset],
    [x0 + inset, y, z1 - inset],
    [x0 + inset, y, z0 + inset],
  ];
}

function Pulse({ room, color, live }: { room: RoomModel; color: THREE.Color; live: boolean }) {
  const ref = useRef<{ material: { opacity: number } }>(null);
  useFrame((state) => {
    if (ref.current) ref.current.material.opacity = live ? 0.55 + 0.45 * Math.sin(state.clock.elapsedTime * 5) : 1;
  });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return <Line ref={ref as any} points={outline(room, 0.1, 0.05)} color={color} lineWidth={5} transparent toneMapped={false} depthTest={false} renderOrder={8} />;
}

function CsiLink({ room, level, color, post, live }: { room: RoomModel; level: RoomLive["csi"]; color: THREE.Color; post: THREE.Material; live: boolean }) {
  const lines = useRef<({ material: { dashOffset: number } } | null)[]>([]);
  const [a, b] = room.csi;
  const speed = level === "moving" ? 2.4 : level === "present" ? 0.8 : 0.25;
  useFrame((_, dt) => {
    if (!live) return;
    for (const line of lines.current) if (line) line.material.dashOffset -= dt * speed;
  });
  const lifts = level === "moving" ? [0.25, 0.75, 1.3] : [0.2, 0.6];
  return (
    <group>
      {[a, b].map((p, i) => (
        <group key={i} position={[p.x, 0, p.z]}>
          <mesh geometry={UNIT_BOX} material={post} position={[0, 0.5, 0]} scale={[0.03, 1, 0.03]} />
          <mesh geometry={UNIT_BOX} position={[0, 1.04, 0]} scale={[0.12, 0.12, 0.12]}>
            <meshBasicMaterial color={color} toneMapped={false} />
          </mesh>
        </group>
      ))}
      {lifts.map((lift, i) => (
        <QuadraticBezierLine
          key={`${level}-${i}`}
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          ref={(el: any) => {
            lines.current[i] = el;
          }}
          start={[a.x, 1.04, a.z]}
          end={[b.x, 1.04, b.z]}
          mid={[(a.x + b.x) / 2, 1.04 + lift, (a.z + b.z) / 2]}
          color={color}
          lineWidth={level === "moving" ? 2.2 : 1.4}
          dashed
          dashSize={0.16}
          gapSize={0.12}
          transparent
          opacity={level === "moving" ? 0.95 : level === "present" ? 0.6 : 0.32}
          toneMapped={false}
        />
      ))}
    </group>
  );
}

function SoundRing({ room, t0, color, reduced }: { room: RoomModel; t0: number; color: THREE.Color; reduced: boolean }) {
  const group = useRef<THREE.Group>(null);
  const reach = Math.max(0.6, Math.min(room.w, room.d) / 2 - 0.1);
  useFrame((state) => {
    const g = group.current;
    if (!g) return;
    const age = (performance.now() - t0) / 1000;
    g.children.forEach((child, i) => {
      const k = reduced ? 0.4 + i * 0.3 : (age / 1.5 - i * 0.33) % 1;
      const mesh = child as THREE.Mesh<THREE.RingGeometry, THREE.MeshBasicMaterial>;
      mesh.visible = k >= 0;
      mesh.scale.setScalar(Math.max(0.05, k) * reach);
      mesh.material.opacity = reduced ? 0.7 : (1 - k) * 0.95 * clamp(5 - age, 0, 1);
    });
    if (!reduced && age < 5.2) state.invalidate();
  });
  return (
    <group ref={group} position={[room.cx, 0.04, room.cz]} rotation-x={-Math.PI / 2}>
      {[0, 1, 2].map((i) => (
        <mesh key={i}>
          <ringGeometry args={[0.93, 1, 56]} />
          <meshBasicMaterial color={color} transparent toneMapped={false} depthWrite={false} side={THREE.DoubleSide} />
        </mesh>
      ))}
    </group>
  );
}

function Droplets({ room, flow, color, live }: { room: RoomModel; flow: number; color: THREE.Color; live: boolean }) {
  const group = useRef<THREE.Group>(null);
  const n = clamp(Math.round(flow * 2), 4, 9);
  const { top, bottom } = room.wet;
  useFrame((state) => {
    const t = live ? state.clock.elapsedTime : 0.35;
    group.current?.children.forEach((child, i) => {
      const k = (t * 1.5 + i / n) % 1;
      child.position.set(Math.sin(i * 2.4) * 0.07, top - k * k * (top - bottom), Math.cos(i * 1.7) * 0.07);
    });
  });
  return (
    <group ref={group} position={[room.wet.x, 0, room.wet.z]}>
      {Array.from({ length: n }, (_, i) => (
        <mesh key={i} scale={[0.035, 0.06, 0.035]}>
          <sphereGeometry args={[1, 10, 8]} />
          <meshBasicMaterial color={color} toneMapped={false} />
        </mesh>
      ))}
    </group>
  );
}

type RoomNodeProps = {
  room: RoomModel;
  data: RoomLive | undefined;
  palette: Palette;
  mats: { mass: THREE.Material; soft: THREE.Material; dim: THREE.Material };
  layers: Layers;
  bare: boolean;
  live: boolean;
  reduced: boolean;
  selected: boolean;
  hovered: boolean;
  drop: boolean;
  tint: { color: string; opacity: number } | null;
  sounds: SoundSpec[];
  stage: Stage;
  onHover: SceneProps["onHover"];
  onSelectRoom: SceneProps["onSelectRoom"];
};

const RoomNode = memo(function RoomNode({ room, data, palette, mats, layers, bare, live, reduced, selected, hovered, drop, tint, sounds, stage, onHover, onSelectRoom }: RoomNodeProps) {
  const invalidate = useThree((s) => s.invalidate);
  const floorMat = useMemo(() => new THREE.MeshStandardMaterial({ roughness: 0.94, metalness: 0 }), []);
  const bulbMat = useMemo(() => new THREE.MeshStandardMaterial({ roughness: 0.5 }), []);
  const lamp = useRef<THREE.PointLight>(null);
  useEffect(
    () => () => {
      floorMat.dispose();
      bulbMat.dispose();
    },
    [floorMat, bulbMat],
  );
  const level = !bare && layers.light ? (data?.light ?? 0) : 0;
  const snap = useRef(true);
  useLayoutEffect(() => {
    floorMat.color.copy(palette.floor);
    floorMat.emissive.set(WARM);
    bulbMat.color.copy(palette.soft);
    bulbMat.emissive.set(WARM);
    invalidate();
  }, [palette, floorMat, bulbMat, invalidate]);
  useEffect(() => invalidate(), [level, invalidate]);
  useFrame((_, dt) => {
    const k = snap.current || reduced ? 1 : 1 - Math.exp(-dt * 6);
    snap.current = false;
    const now = floorMat.userData.level ?? 0;
    const next = Math.abs(now - level) < 0.004 ? level : lerp(now, level, k);
    if (next === now && floorMat.userData.applied) return;
    floorMat.userData.level = next;
    floorMat.userData.applied = true;
    floorMat.emissiveIntensity = next * 0.4;
    bulbMat.emissiveIntensity = next * 3.2;
    if (lamp.current) lamp.current.intensity = next * 9;
    if (next !== level) invalidate();
  });

  const over = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation();
    onHover(room.id, e.nativeEvent);
  };
  const temp = data?.tempC;
  const warmth = temp === undefined ? 0 : clamp((temp - 15) / 9, 0, 1);
  const rad = room.radiator;

  return (
    <group>
      {room.slabs.map((s, i) => (
        <mesh
          key={i}
          geometry={UNIT_BOX}
          material={floorMat}
          position={[(s.x0 + s.x1) / 2, -SLAB / 2, (s.z0 + s.z1) / 2]}
          scale={[s.x1 - s.x0 - 0.015, SLAB, s.z1 - s.z0 - 0.015]}
          receiveShadow
          castShadow
          onPointerOver={over}
          onPointerMove={over}
          onPointerOut={() => onHover(null)}
          onClick={(e) => {
            e.stopPropagation();
            if (e.delta < 6) onSelectRoom(room.id);
          }}
          onDoubleClick={(e) => {
            e.stopPropagation();
            stage.fly({ room: room.id });
          }}
        />
      ))}
      {tint && (
        <mesh position={[room.cx, 0.012, room.cz]} rotation-x={-Math.PI / 2}>
          <planeGeometry args={[room.w - 0.2, room.d - 0.2]} />
          <meshBasicMaterial color={tint.color} transparent opacity={tint.opacity} depthWrite={false} toneMapped={false} />
        </mesh>
      )}
      {(selected || hovered || drop) && (
        <Line
          points={outline(room, 0.16, 0.03)}
          color={selected || drop ? palette.ink : palette.ink2}
          lineWidth={drop ? 4.5 : selected ? 3 : 1.5}
          dashed={drop}
          dashSize={0.22}
          gapSize={0.14}
          toneMapped={false}
          transparent
          depthTest={false}
          renderOrder={7}
        />
      )}
      {data?.leak && !bare && <Pulse room={room} color={palette.crit} live={live} />}
      <Squash stage={stage}>
        {room.blocks.map((b) => (
          <mesh key={b.key} geometry={UNIT_BOX} material={b.tone === "soft" ? mats.soft : b.tone === "dark" ? mats.dim : mats.mass} position={[b.x, b.y + b.h / 2, b.z]} scale={[b.w, b.h, b.d]} castShadow receiveShadow />
        ))}
        {data?.hasLight && (
          <group position={[room.cx, 0, room.cz]}>
            <mesh geometry={UNIT_BOX} material={mats.dim} position={[0, 2.12, 0]} scale={[0.012, 0.5, 0.012]} />
            <mesh material={bulbMat} position={[0, 1.82, 0]}>
              <sphereGeometry args={[0.1, 20, 14]} />
            </mesh>
            <pointLight ref={lamp} color={WARM} position={[0, 1.6, 0]} intensity={0} distance={Math.max(room.w, room.d) * 1.5 + 2} decay={1.6} />
          </group>
        )}
        {rad && data?.hasHeating && layers.heat && !bare && (
          <group position={[rad.x, 0, rad.z]} rotation-y={rad.along === "x" ? 0 : Math.PI / 2}>
            <mesh geometry={UNIT_BOX} position={[0, 0.4, 0]} scale={[rad.len, 0.48, 0.07]} castShadow>
              <meshStandardMaterial color={data.heating ? palette.heat : palette.soft} emissive={palette.heat} emissiveIntensity={data.heating ? 1.5 : 0} roughness={0.7} toneMapped={!data.heating} />
            </mesh>
          </group>
        )}
        {rad && temp !== undefined && layers.heat && !bare && (
          <group position={[rad.x, 0, rad.z]} rotation-y={rad.along === "x" ? 0 : Math.PI / 2}>
            <mesh geometry={UNIT_BOX} position={[0, 0.78, 0]} scale={[rad.len, 0.04, 0.03]}>
              <meshBasicMaterial color={palette.line} toneMapped={false} />
            </mesh>
            <mesh geometry={UNIT_BOX} position={[-(rad.len * (1 - warmth)) / 2, 0.78, 0.002]} scale={[Math.max(0.04, rad.len * warmth), 0.05, 0.034]}>
              <meshBasicMaterial color={palette.heat} toneMapped={false} />
            </mesh>
          </group>
        )}
        {layers.signals && !bare && data && data.csi !== "none" && <CsiLink room={room} level={data.csi} color={palette.radio} post={mats.dim} live={live} />}
        {layers.signals && !bare && data && data.water > 0.05 && <Droplets room={room} flow={data.water} color={palette.water} live={live} />}
        {layers.signals &&
          !bare &&
          data?.appliances.map((a, i) => (
            <group key={a.id} position={[room.appliance.x, room.appliance.y, room.appliance.z + i * room.appliance.dz]}>
              <mesh geometry={UNIT_BOX} material={mats.dim} position={[0, 0.12, 0]} scale={[0.014, 0.24, 0.014]} />
              <mesh position={[0, 0.34, 0]}>
                <octahedronGeometry args={[0.12, 0]} />
                <meshBasicMaterial color={palette.electricity} toneMapped={false} />
              </mesh>
            </group>
          ))}
      </Squash>
      {layers.signals && sounds.map((s) => <SoundRing key={s.id} room={room} t0={s.t0} color={palette.sound} reduced={reduced} />)}
    </group>
  );
});

function Stairs({ model, material, stage }: { model: HouseModel; material: THREE.Material; stage: Stage }) {
  return (
    <Squash stage={stage}>
      {model.stairs.map((s) =>
        Array.from({ length: s.steps }, (_, i) => {
          const run = s.run / s.steps;
          const h = ((i + 1) * FLOOR_H) / s.steps;
          return <mesh key={`${s.key}:${i}`} geometry={UNIT_BOX} material={material} position={[s.x, h / 2, s.z + (i + 0.5) * run]} scale={[s.width, h, run]} castShadow receiveShadow />;
        }),
      )}
    </Squash>
  );
}

type FigureProps = {
  spec: FigureSpec;
  color: string;
  ink: THREE.Color;
  model: HouseModel;
  edges: Edge[];
  stage: Stage;
  reduced: boolean;
  live: boolean;
  selected: boolean;
  canDrag: boolean;
  onDown: SceneProps["onPersonDown"];
};

function Figure({ spec, color, ink, model, edges, stage, reduced, live, selected, canDrag, onDown }: FigureProps) {
  const group = useRef<THREE.Group>(null);
  const pos = useRef<Point | null>(null);
  const walk = useRef<{ pts: Point[]; lens: number[]; total: number; t0: number; dur: number } | null>(null);
  const prevRoom = useRef(spec.room);
  const gl = useThree((s) => s.gl);
  const id = spec.person.id;
  const room = spec.room ? model.byId[spec.room] : undefined;
  const front = model.rooms.find((r) => r.floor === model.floors[0]);
  const target: Point | null = room ? slotAt(room, spec.index, spec.count) : spec.away && front ? { x: -model.w / 2 - 0.75, z: model.d / 2 - 0.9 - spec.index * 0.75, f: 0 } : null;
  const tx = target?.x ?? 0;
  const tz = target?.z ?? 0;
  const tf = target?.f ?? 0;
  const present = target !== null;

  useEffect(() => {
    const before = prevRoom.current;
    prevRoom.current = spec.room;
    if (!present) {
      pos.current = null;
      walk.current = null;
      return;
    }
    const to = { x: tx, z: tz, f: tf };
    const from = pos.current;
    if (!from || reduced || !before || !spec.room) {
      pos.current = to;
      walk.current = null;
      stage.invalidate();
      return;
    }
    if (Math.hypot(from.x - to.x, from.z - to.z) < 0.02 && from.f === to.f) return;
    const pts = walkPath(model, before === spec.room ? [spec.room] : roomPath(edges, before, spec.room), from, to);
    const lens = [0];
    for (let i = 1; i < pts.length; i += 1) lens.push(lens[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z, (pts[i].f - pts[i - 1].f) * FLOOR_H));
    const total = lens[lens.length - 1];
    walk.current = { pts, lens, total, t0: performance.now(), dur: clamp((total / 2.3) * 1000, 800, 3800) };
    stage.invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tx, tz, tf, present, spec.room]);

  useEffect(
    () => () => {
      stage.anchors.delete(`person:${id}`);
    },
    [id, stage],
  );

  useFrame((state) => {
    const g = group.current;
    if (!g) return;
    let p = pos.current;
    if (!p) {
      g.visible = false;
      stage.anchors.delete(`person:${id}`);
      return;
    }
    g.visible = true;
    let bob = 0;
    const w = walk.current;
    if (w) {
      const k = clamp((performance.now() - w.t0) / w.dur, 0, 1);
      const d = ease(k) * w.total;
      let i = 1;
      while (i < w.lens.length - 1 && w.lens[i] < d) i += 1;
      const f = (d - w.lens[i - 1]) / (w.lens[i] - w.lens[i - 1] || 1);
      p = { x: lerp(w.pts[i - 1].x, w.pts[i].x, f), z: lerp(w.pts[i - 1].z, w.pts[i].z, f), f: lerp(w.pts[i - 1].f, w.pts[i].f, f) };
      pos.current = p;
      bob = Math.abs(Math.sin(d * 4.2)) * 0.06;
      if (k >= 1) walk.current = null;
      state.invalidate();
    }
    const drag = stage.drag;
    const rise = Math.max(0.08, 1 - stage.flat * 0.92);
    if (drag && drag.person === id) g.position.set(drag.x, drag.y + 0.3, drag.z);
    else g.position.set(p.x + stage.offset.x * p.f, stage.offset.y * p.f + bob, p.z + stage.offset.z * p.f);
    const breath = live && !w ? 1 + Math.sin(state.clock.elapsedTime * 1.7 + id.length * 1.3) * 0.02 : 1;
    g.scale.set(1.22, 1.22 * breath * rise, 1.22);
    stage.anchors.set(`person:${id}`, { x: g.position.x, y: g.position.y + 1.72 * rise, z: g.position.z, f: -1 });
  });

  const opacity = spec.away ? 0.4 : 0.5 + 0.5 * spec.prob;
  return (
    <group
      ref={group}
      visible={false}
      onPointerDown={(e) => {
        e.stopPropagation();
        onDown(id, e.nativeEvent);
      }}
      onPointerOver={(e) => {
        e.stopPropagation();
        gl.domElement.style.cursor = canDrag ? "grab" : "pointer";
      }}
      onPointerOut={() => {
        gl.domElement.style.cursor = "";
      }}
    >
      <mesh position={[0, 0.5, 0]} castShadow>
        <capsuleGeometry args={[0.17, 0.62, 6, 16]} />
        <meshStandardMaterial color={color} emissive={color} emissiveIntensity={0.42} roughness={0.55} transparent={opacity < 0.99} opacity={opacity} />
      </mesh>
      <mesh position={[0, 1.16, 0]} castShadow>
        <sphereGeometry args={[0.155, 20, 16]} />
        <meshStandardMaterial color={color} emissive={color} emissiveIntensity={0.42} roughness={0.55} transparent={opacity < 0.99} opacity={opacity} />
      </mesh>
      <mesh position={[0, 0.03, 0]} rotation-x={-Math.PI / 2}>
        <ringGeometry args={[0.3, 0.33, 48]} />
        <meshBasicMaterial color={color} transparent opacity={0.3} toneMapped={false} depthWrite={false} />
      </mesh>
      <mesh position={[0, 0.034, 0]} rotation-x={-Math.PI / 2} rotation-z={Math.PI / 2}>
        <ringGeometry args={[0.28, 0.36, 48, 1, 0, Math.max(0.02, spec.prob) * Math.PI * 2]} />
        <meshBasicMaterial color={color} toneMapped={false} depthWrite={false} />
      </mesh>
      {selected && (
        <mesh position={[0, 0.03, 0]} rotation-x={-Math.PI / 2}>
          <ringGeometry args={[0.43, 0.46, 48]} />
          <meshBasicMaterial color={ink} toneMapped={false} depthWrite={false} />
        </mesh>
      )}
    </group>
  );
}

function Ghost({ spec, ink, model, stage }: { spec: FigureSpec; ink: THREE.Color; model: HouseModel; stage: Stage }) {
  const group = useRef<THREE.Group>(null);
  const room = spec.truth ? model.byId[spec.truth] : undefined;
  const id = spec.person.id;
  useEffect(
    () => () => {
      stage.anchors.delete(`ghost:${id}`);
    },
    [id, stage],
  );
  useFrame(() => {
    const g = group.current;
    if (!g || !room) return;
    const rise = Math.max(0.08, 1 - stage.flat * 0.92);
    g.position.set(room.stand.x + 0.42 + spec.index * 0.2 + stage.offset.x * room.floor, stage.offset.y * room.floor, room.stand.z + 0.36 + stage.offset.z * room.floor);
    g.scale.set(1.22, 1.22 * rise, 1.22);
    stage.anchors.set(`ghost:${id}`, { x: g.position.x, y: g.position.y + 1.72 * rise, z: g.position.z, f: -1 });
  });
  if (!room) return null;
  return (
    <group ref={group}>
      <mesh position={[0, 0.5, 0]}>
        <capsuleGeometry args={[0.17, 0.62, 2, 9]} />
        <meshBasicMaterial color={ink} wireframe transparent opacity={0.75} toneMapped={false} />
      </mesh>
      <mesh position={[0, 1.16, 0]}>
        <sphereGeometry args={[0.155, 9, 6]} />
        <meshBasicMaterial color={ink} wireframe transparent opacity={0.75} toneMapped={false} />
      </mesh>
      <mesh position={[0, 0.03, 0]} rotation-x={-Math.PI / 2}>
        <ringGeometry args={[0.3, 0.325, 40]} />
        <meshBasicMaterial color={ink} transparent opacity={0.8} toneMapped={false} depthWrite={false} />
      </mesh>
    </group>
  );
}

function Heading({ spec, color, model, stage }: { spec: FigureSpec; color: string; model: HouseModel; stage: Stage }) {
  const from = spec.room ? model.byId[spec.room] : undefined;
  const to = spec.heading ? model.byId[spec.heading.room] : undefined;
  const id = spec.person.id;
  let end: { x: number; z: number } | null = null;
  if (from && to) {
    if (from.floor === to.floor) end = to.stand;
    else {
      const stair = model.stairs.find((s) => s.floor === Math.min(from.floor, to.floor));
      end = stair ? (from.floor < to.floor ? stair.bottom : stair.top) : null;
    }
  }
  useEffect(() => {
    if (from && end) stage.anchors.set(`heading:${id}`, { x: (from.stand.x + end.x) / 2, y: 0.95, z: (from.stand.z + end.z) / 2, f: from.floor });
    return () => {
      stage.anchors.delete(`heading:${id}`);
    };
  });
  if (!from || !end) return null;
  const a = slotAt(from, spec.index, spec.count);
  return (
    <FloorGroup index={from.floor} stage={stage}>
      <QuadraticBezierLine start={[a.x, 0.06, a.z]} end={[end.x, 0.06, end.z]} mid={[(a.x + end.x) / 2, 0.9, (a.z + end.z) / 2]} color={color} lineWidth={2.4} dashed dashSize={0.2} gapSize={0.14} toneMapped={false} />
      <mesh position={[end.x, 0.05, end.z]} rotation-x={-Math.PI / 2}>
        <ringGeometry args={[0.1, 0.17, 24]} />
        <meshBasicMaterial color={color} toneMapped={false} depthWrite={false} />
      </mesh>
    </FloorGroup>
  );
}

function Ground({ model, stage, color, dark }: { model: HouseModel; stage: Stage; color: THREE.Color; dark: boolean }) {
  const plate = useRef<THREE.Mesh>(null);
  const blobs = useRef<THREE.Group>(null);
  const texture = useMemo(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 160;
    const ctx = canvas.getContext("2d")!;
    ctx.shadowColor = "rgba(0,0,0,1)";
    ctx.shadowBlur = 22;
    ctx.fillStyle = "rgba(0,0,0,0.9)";
    ctx.fillRect(40, 40, 80, 80);
    const tex = new THREE.CanvasTexture(canvas);
    return tex;
  }, []);
  useEffect(() => () => texture.dispose(), [texture]);
  const levels = model.floors.length;
  useFrame(() => {
    const spread = stage.offset.x * (levels - 1);
    if (plate.current) {
      plate.current.scale.set(model.w + spread + 2.6, 0.24, model.d + 2.6);
      plate.current.position.set(spread / 2, -SLAB - 0.12, 0);
    }
    blobs.current?.children.forEach((child, i) => {
      child.position.set(stage.offset.x * i, -SLAB + 0.006 + i * 0.001, 0);
      ((child as THREE.Mesh).material as THREE.MeshBasicMaterial).opacity = (dark ? 0.6 : 0.26) * (i === 0 ? 1 : Math.max(stage.explode, stage.flat));
    });
  });
  return (
    <>
      <mesh ref={plate} geometry={UNIT_BOX} receiveShadow>
        <meshStandardMaterial color={color} roughness={1} />
      </mesh>
      <group ref={blobs}>
        {model.floors.map((f) => (
          <mesh key={f} rotation-x={-Math.PI / 2}>
            <planeGeometry args={[model.w * 2, model.d * 2]} />
            <meshBasicMaterial map={texture} transparent depthWrite={false} toneMapped={false} />
          </mesh>
        ))}
      </group>
    </>
  );
}

function Projector({ model, stage }: { model: HouseModel; stage: Stage }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  const hit = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    const host = stage.labels;
    if (!host) return;
    const top = model.floors.length - 1;
    const stacked = stage.explode < 0.4 && stage.flat < 0.4;
    type Item = { el: HTMLElement; x: number; y: number; w: number; h: number; pri: number };
    const items: Item[] = [];
    for (const el of Array.from(host.children) as HTMLElement[]) {
      const a = stage.anchors.get(el.dataset.label ?? "");
      if (!a) {
        el.style.visibility = "hidden";
        continue;
      }
      const spot = el.dataset.spot !== undefined;
      const f = Math.max(0, a.f);
      v.set(a.x + stage.offset.x * f, a.y + stage.offset.y * f, a.z + stage.offset.z * f);
      let covered = false;
      if (stacked && a.f >= 0 && a.f < top) {
        const planeY = stage.offset.y * (a.f + 1) - SLAB;
        const t = (planeY - camera.position.y) / (v.y - camera.position.y);
        if (t > 0 && t < 1) {
          hit.copy(camera.position).lerp(v, t);
          covered = roomAt(model, model.floors[a.f + 1], hit.x - stage.offset.x * (a.f + 1), hit.z - stage.offset.z * (a.f + 1)) !== null;
        }
      }
      v.project(camera);
      if (covered || v.z > 1 || Math.abs(v.x) > 1.05 || Math.abs(v.y) > 1.05) {
        el.style.visibility = "hidden";
        continue;
      }
      if (spot) {
        el.style.visibility = "visible";
        el.style.transform = `translate3d(${Math.round((v.x * 0.5 + 0.5) * size.width)}px, ${Math.round((-v.y * 0.5 + 0.5) * size.height)}px, 0)`;
        continue;
      }
      items.push({ el, x: (v.x * 0.5 + 0.5) * size.width, y: (-v.y * 0.5 + 0.5) * size.height, w: el.offsetWidth, h: el.offsetHeight, pri: Number(el.dataset.pri ?? 0) });
    }
    items.sort((p, q) => q.pri - p.pri);
    const placed: Item[] = [];
    for (const it of items) {
      const x0 = clamp(it.el.dataset.align === "left" ? it.x : it.el.dataset.align === "right" ? it.x - it.w : it.x - it.w / 2, 4, Math.max(4, size.width - it.w - 4));
      it.x = x0 + it.w / 2;
      const base = it.y;
      const free = (y: number) => !placed.some((p) => x0 < p.x + p.w / 2 + 3 && x0 + it.w + 3 > p.x - p.w / 2 && y - it.h < p.y + 3 && y + 3 > p.y - p.h);
      const step = it.h + 4;
      it.y = (it.pri >= 100 ? [0, -step, -2 * step] : [0, -step, step, -2 * step, 2 * step, -3 * step]).map((d) => base + d).find(free) ?? base;
      placed.push(it);
      it.el.style.visibility = "visible";
      it.el.style.transform = `translate3d(${Math.round(x0)}px, ${Math.round(it.y - it.h)}px, 0)`;
    }
  });
  return null;
}

function Picker({ model, stage }: { model: HouseModel; stage: Stage }) {
  const camera = useThree((s) => s.camera);
  const gl = useThree((s) => s.gl);
  useLayoutEffect(() => {
    const ray = new THREE.Raycaster();
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    const point = new THREE.Vector3();
    const ndc = new THREE.Vector2();
    stage.pick = (clientX, clientY) => {
      const rect = gl.domElement.getBoundingClientRect();
      ndc.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      let fallback: { room: string | null; x: number; y: number; z: number } | null = null;
      for (let i = model.floors.length - 1; i >= 0; i -= 1) {
        plane.constant = -stage.offset.y * i;
        if (!ray.ray.intersectPlane(plane, point)) continue;
        const room = roomAt(model, model.floors[i], point.x - stage.offset.x * i, point.z - stage.offset.z * i);
        if (room) return { room, x: point.x, y: point.y, z: point.z };
        if (i === 0) fallback = { room: null, x: point.x, y: point.y, z: point.z };
      }
      return fallback;
    };
    return () => {
      stage.pick = () => null;
    };
  }, [camera, gl, model, stage]);
  return null;
}

function Ticker({ live }: { live: boolean }) {
  useFrame((state) => {
    if (live) state.invalidate();
  });
  return null;
}

export function Scene(props: SceneProps) {
  const { model, edges, stage, tokens, dark, layers, bare, hour, live, reduced, rooms, figures, sounds, selectedRoom, selectedPerson, posterior, hoverRoom, dropRoom, canDrag, onHover, onSelectRoom, onPersonDown } = props;
  const palette = useMemo(() => makePalette(tokens, dark), [tokens, dark]);
  const mats = useMemo(() => {
    const make = (color: THREE.Color, roughness = 0.92) => new THREE.MeshStandardMaterial({ color, roughness, metalness: 0 });
    return { wall: make(palette.wall), cap: make(palette.cap, 1), mass: make(palette.mass), soft: make(palette.soft, 0.85), dim: make(palette.dim, 0.6) };
  }, [palette]);
  useEffect(() => () => Object.values(mats).forEach((m) => m.dispose()), [mats]);
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => invalidate());

  const tintColor = selectedPerson ? tokens.person(selectedPerson) : null;
  const animate = live && !bare;

  return (
    <>
      <Rig model={model} stage={stage} reduced={reduced} />
      <Sky hour={hour} bare={bare} dark={dark} well={palette.well} reduced={reduced} />
      <Ground model={model} stage={stage} color={palette.plate} dark={dark} />
      {model.floors.map((floor, index) => (
        <FloorGroup key={floor} index={index} stage={stage}>
          <Walls walls={model.walls.filter((w) => w.floor === floor)} stage={stage} wall={mats.wall} cap={mats.cap} />
          {index === 0 && <Stairs model={model} material={mats.mass} stage={stage} />}
          {model.rooms
            .filter((r) => r.floor === floor)
            .map((room) => {
              const p = posterior && tintColor ? (posterior[room.id] ?? 0) : 0;
              return (
                <RoomNode
                  key={room.id}
                  room={room}
                  data={rooms[room.id]}
                  palette={palette}
                  mats={mats}
                  layers={layers}
                  bare={bare}
                  live={animate}
                  reduced={reduced}
                  selected={selectedRoom === room.id}
                  hovered={hoverRoom === room.id}
                  drop={dropRoom === room.id}
                  tint={p > 0.02 && tintColor && layers.people ? { color: tintColor, opacity: 0.08 + p * 0.5 } : null}
                  sounds={sounds.filter((s) => s.room === room.id)}
                  stage={stage}
                  onHover={onHover}
                  onSelectRoom={onSelectRoom}
                />
              );
            })}
        </FloorGroup>
      ))}
      {layers.people &&
        !bare &&
        figures.map((spec) => {
          const color = tokens.person(spec.person.id) || spec.person.color;
          return (
            <group key={spec.person.id}>
              <Figure spec={spec} color={color} ink={palette.ink} model={model} edges={edges} stage={stage} reduced={reduced} live={animate} selected={selectedPerson === spec.person.id} canDrag={canDrag} onDown={onPersonDown} />
              {spec.truth && spec.truth !== spec.room && <Ghost spec={spec} ink={palette.ink} model={model} stage={stage} />}
              {spec.heading && spec.room && <Heading spec={spec} color={color} model={model} stage={stage} />}
            </group>
          );
        })}
      <Projector model={model} stage={stage} />
      <Picker model={model} stage={stage} />
      <Ticker live={animate} />
    </>
  );
}
