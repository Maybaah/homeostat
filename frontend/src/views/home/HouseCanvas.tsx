import type { Edge, OutputKind, Person, Room, RoomOutput } from "@hackathon418/shared";
import { BellRing, Blinds, Fan, Heater, Lightbulb, Plug, Speaker, Tv, type LucideIcon } from "lucide-react";
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { useAllDynamics, useAllIntelligence, useBeliefs, useEdges, useOutputs, usePeople, useRooms, useTruth } from "@/data";
import { useTheme } from "@/design/theme";
import { personColor } from "@/design/tokens";
import {
  center,
  computeLayout,
  edgeQuad,
  hitRoom,
  lerp,
  lerpPt,
  roomBox,
  roomPath,
  slot,
  structureKey,
  waypoints,
  type Box,
  type HouseLayout,
  type Pt,
} from "./geometry";

export const OUTPUT_ICON: Record<OutputKind, LucideIcon> = {
  light: Lightbulb,
  heating: Heater,
  speaker: Speaker,
  tv: Tv,
  blind: Blinds,
  alert: BellRing,
  plug: Plug,
  fan: Fan,
};

const MORPH_MS = 760;
const formatEta = (s: number): string => (s >= 90 ? `${Math.round(s / 60)} min` : `${Math.max(1, Math.round(s))} s`);
const ease = (k: number): number => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
const reducedMotion = (): boolean => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

function useElementSize<T extends HTMLElement>(): [React.RefObject<T | null>, { w: number; h: number; rem: number }] {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ w: 0, h: 0, rem: 16 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      setSize((prev) => (Math.abs(prev.w - rect.width) < 1 && Math.abs(prev.h - rect.height) < 1 && prev.rem === rem ? prev : { w: rect.width, h: rect.height, rem }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, size];
}

function useMorph(target: number): number {
  const [t, setT] = useState(target);
  const current = useRef(target);
  useEffect(() => {
    const from = current.current;
    if (from === target) return;
    if (reducedMotion()) {
      current.current = target;
      setT(target);
      return;
    }
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - start) / MORPH_MS);
      current.current = lerp(from, target, ease(k));
      setT(current.current);
      if (k < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target]);
  return t;
}

type MarkerProps = {
  person: Person;
  room: string;
  x: number;
  y: number;
  r: number;
  ghost?: boolean;
  selected?: boolean;
  instant: boolean;
  route: (from: string, to: string) => Pt[];
  toLocal?: (e: { clientX: number; clientY: number }) => Pt;
  onPick?: (person: string) => void;
  onDragOver?: (p: Pt | null) => void;
  onDrop?: (person: string, p: Pt) => void;
};

const Marker = memo(function Marker({ person, room, x, y, r, ghost = false, selected = false, instant, route, toLocal, onPick, onDragOver, onDrop }: MarkerProps) {
  const g = useRef<SVGGElement>(null);
  const pos = useRef<Pt | null>(null);
  const prevRoom = useRef(room);
  const frame = useRef(0);
  const drag = useRef<{ sx: number; sy: number; active: boolean } | null>(null);
  const color = personColor(person);

  const apply = useCallback((p: Pt) => {
    pos.current = p;
    g.current?.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`);
  }, []);

  const travel = useCallback(
    (points: Pt[]) => {
      cancelAnimationFrame(frame.current);
      const lengths = [0];
      for (let i = 1; i < points.length; i += 1) lengths.push(lengths[i - 1] + Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y));
      const total = lengths[lengths.length - 1];
      if (total < 2 || reducedMotion()) return apply(points[points.length - 1]);
      const duration = Math.min(1900, Math.max(520, total * 3.4));
      const start = performance.now();
      const step = (now: number) => {
        const k = Math.min(1, (now - start) / duration);
        const d = ease(k) * total;
        let i = 1;
        while (i < lengths.length - 1 && lengths[i] < d) i += 1;
        const seg = lengths[i] - lengths[i - 1] || 1;
        const f = (d - lengths[i - 1]) / seg;
        apply({ x: lerp(points[i - 1].x, points[i].x, f), y: lerp(points[i - 1].y, points[i].y, f) });
        if (k < 1) frame.current = requestAnimationFrame(step);
      };
      frame.current = requestAnimationFrame(step);
    },
    [apply],
  );

  useLayoutEffect(() => {
    const from = pos.current;
    const before = prevRoom.current;
    prevRoom.current = room;
    if (drag.current?.active) return;
    if (!from || before === room || instant) {
      cancelAnimationFrame(frame.current);
      apply({ x, y });
      return;
    }
    travel([from, ...route(before, room), { x, y }]);
  }, [x, y, room, instant, route, apply, travel]);

  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const down = (e: ReactPointerEvent<SVGGElement>) => {
    if (ghost) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { sx: e.clientX, sy: e.clientY, active: false };
  };
  const move = (e: ReactPointerEvent<SVGGElement>) => {
    const d = drag.current;
    if (!d || !toLocal || !onDrop) return;
    if (!d.active && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 6) return;
    d.active = true;
    cancelAnimationFrame(frame.current);
    const p = toLocal(e);
    apply(p);
    onDragOver?.(p);
  };
  const up = (e: ReactPointerEvent<SVGGElement>) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.active && toLocal) {
      const p = toLocal(e);
      onDragOver?.(null);
      onDrop?.(person.id, p);
      travel([p, { x, y }]);
    } else {
      onPick?.(person.id);
    }
  };

  return (
    <g
      ref={g}
      data-person={person.id}
      data-marker={ghost ? "truth" : "belief"}
      data-room={room}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={() => {
        drag.current = null;
        onDragOver?.(null);
        apply({ x, y });
      }}
      style={{ cursor: ghost ? "default" : onDrop ? "grab" : "pointer", touchAction: "none", pointerEvents: ghost ? "none" : "auto" }}
    >
      <title>{ghost ? `${person.name} is actually here (twin truth)` : `${person.name}: where the home believes they are`}</title>
      {selected && !ghost && <circle r={r + 4} fill="none" stroke="var(--ink)" strokeWidth={2} />}
      {ghost ? (
        <circle r={r - 1} fill="var(--well)" fillOpacity={0.7} stroke={color} strokeWidth={2} strokeDasharray="4 3" />
      ) : (
        <circle r={r} fill={color} stroke="var(--well)" strokeWidth={2} />
      )}
      <text textAnchor="middle" dominantBaseline="central" className="text-label font-semibold select-none" fill={ghost ? "var(--ink)" : "var(--ink-inverse)"}>
        {person.name.slice(0, 1).toUpperCase()}
      </text>
    </g>
  );
});

type RoomShapeProps = {
  room: Room;
  box: Box;
  rx: number;
  t: number;
  rem: number;
  light: number;
  tempC: number | undefined;
  iq: number | undefined;
  outputs: RoomOutput[];
  selected: boolean;
  target: boolean;
  occupied: boolean;
  lightTheme: boolean;
  tint: string | null;
  prob: number | null;
  onSelect: (id: string) => void;
};

const RoomShape = memo(function RoomShape({ room, box, rx, t, rem, light, tempC, iq, outputs, selected, target, occupied, lightTheme, tint, prob, onSelect }: RoomShapeProps) {
  const cx = box.x + box.w / 2;
  const nameY = box.y + lerp(1.45 * rem, box.h * 0.33, t);
  const subY = lerp(nameY + 1.2 * rem, box.y + box.h + 1.15 * rem, t);
  const iconSize = 1.05 * rem;
  const iconGap = 0.3 * rem;
  const baseY = box.y + box.h - lerp(0.55 * rem + iconSize, box.h * 0.17 + iconSize / 2, t);
  const chord = lerp(box.w - 3.6 * rem, box.w * 0.74, t);
  const maxIcons = Math.max(1, Math.floor((chord + iconGap) / (iconSize + iconGap)));
  const shown = outputs.slice(0, maxIcons);
  const rowW = shown.length * iconSize + Math.max(0, shown.length - 1) * iconGap;
  const iconX = lerp(box.x + 0.6 * rem, cx - rowW / 2, t);
  const ringR = 0.82 * rem;
  const ringX = lerp(box.x + box.w - ringR - 0.5 * rem, cx + (box.w / 2) * 0.72, t);
  const ringY = lerp(box.y + box.h - ringR - 0.5 * rem, box.y + box.h / 2 - (box.h / 2) * 0.72, t);
  const circumference = 2 * Math.PI * ringR;
  const share = Math.min(1, Math.max(0, (iq ?? 0) / 100));
  const narrow = box.w < 6.5 * rem;
  return (
    <g data-room-shape={room.id} onClick={() => onSelect(room.id)} style={{ cursor: "pointer" }}>
      <rect x={box.x} y={box.y} width={box.w} height={box.h} rx={rx} fill="var(--well)" />
      {tint ? (
        <rect x={box.x} y={box.y} width={box.w} height={box.h} rx={rx} fill={tint} fillOpacity={Math.min(0.7, (prob ?? 0) * 0.7)} />
      ) : (
        <rect x={box.x} y={box.y} width={box.w} height={box.h} rx={rx} fill="var(--ink)" fillOpacity={lightTheme ? (light > 0 ? 0 : 0.14) : light > 0 ? 0.17 + light * 0.25 : 0} data-lit={light > 0} />
      )}
      <rect
        x={box.x}
        y={box.y}
        width={box.w}
        height={box.h}
        rx={rx}
        fill="none"
        stroke={selected || target ? "var(--ink)" : occupied ? "var(--ink-2)" : "var(--line-strong)"}
        strokeWidth={selected || target ? 3 : occupied ? 1.75 : 1}
        strokeDasharray={target && !selected ? "6 5" : undefined}
      />
      <text x={cx} y={nameY} textAnchor="middle" className={narrow ? "text-meta font-semibold select-none" : "text-label font-semibold select-none"} fill={occupied || selected || light > 0 ? "var(--ink)" : "var(--ink-2)"}>
        {room.name}
      </text>
      {t > 0 && (prob !== null || tempC !== undefined) && (
        <rect x={cx - 1.9 * rem} y={subY - 0.95 * rem} width={3.8 * rem} height={1.3 * rem} rx={3} fill="var(--well)" opacity={t} />
      )}
      <text x={cx} y={subY} textAnchor="middle" className="readout text-meta select-none" fill="var(--ink-2)" stroke="var(--well)" strokeWidth={4 * t} paintOrder="stroke">
        {prob !== null ? `${Math.round(prob * 100)}%` : tempC !== undefined ? `${tempC.toFixed(1)}°C` : ""}
      </text>
      {shown.map((output, i) => {
        const Icon = OUTPUT_ICON[output.kind] ?? Plug;
        const alert = output.kind === "alert" && output.on;
        return (
          <Icon
            key={output.id}
            x={iconX + i * (iconSize + iconGap)}
            y={baseY}
            width={iconSize}
            height={iconSize}
            strokeWidth={output.on ? 2.4 : 1.6}
            color={alert ? "var(--crit)" : output.on ? "var(--ink)" : "var(--ink-3)"}
            opacity={output.on ? 1 : 0.5}
            aria-label={`${output.label} ${output.on ? "on" : "off"}`}
          />
        );
      })}
      <g transform={`translate(${ringX} ${ringY})`}>
        <circle r={ringR} fill="var(--well)" stroke="var(--line-strong)" strokeWidth={2.5} />
        <circle
          r={ringR}
          fill="none"
          stroke="var(--ink)"
          strokeWidth={2.5}
          strokeDasharray={`${circumference * share} ${circumference}`}
          transform="rotate(-90)"
          style={{ transition: "stroke-dasharray 480ms cubic-bezier(0.2,0,0,1)" }}
        />
        <text textAnchor="middle" dominantBaseline="central" className="readout text-meta select-none" fill="var(--ink)">
          {Math.round(iq ?? 0)}
        </text>
      </g>
      <title>{`${room.name}: room IQ ${Math.round(iq ?? 0)} of 100`}</title>
    </g>
  );
});

export type HouseCanvasProps = {
  graph: boolean;
  selectedRoom: string | null;
  selectedPerson: string | null;
  canMove: boolean;
  onSelectRoom: (id: string) => void;
  onSelectPerson: (id: string) => void;
  onMove: (person: string, room: string) => void;
};

export function HouseCanvas({ graph, selectedRoom, selectedPerson, canMove, onSelectRoom, onSelectPerson, onMove }: HouseCanvasProps) {
  const rooms = useRooms();
  const edges = useEdges();
  const people = usePeople();
  const beliefs = useBeliefs();
  const truth = useTruth();
  const dynamics = useAllDynamics();
  const intelligence = useAllIntelligence();
  const outputs = useOutputs();
  const [wrap, size] = useElementSize<HTMLDivElement>();
  const svg = useRef<SVGSVGElement>(null);
  const t = useMorph(graph ? 1 : 0);
  const morphing = t > 0.001 && t < 0.999;
  const [dragOver, setDragOver] = useState<string | null>(null);
  const lightTheme = useTheme((state) => state.theme) === "light";

  const key = structureKey(rooms, edges);
  const layout: HouseLayout | null = useMemo(
    () => (size.w > 40 && size.h > 40 && rooms.length > 0 ? computeLayout(rooms, edges, size) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key, size.w, size.h, size.rem],
  );

  const live = useRef({ layout, edges, t, rooms });
  live.current = { layout, edges, t, rooms };

  const route = useCallback((from: string, to: string): Pt[] => {
    const now = live.current;
    if (!now.layout || !now.layout.node[from] || !now.layout.node[to]) return [];
    return waypoints(now.layout, now.edges, roomPath(now.edges, from, to), now.t);
  }, []);

  const toLocal = useCallback((e: { clientX: number; clientY: number }): Pt => {
    const rect = svg.current?.getBoundingClientRect();
    return { x: e.clientX - (rect?.left ?? 0), y: e.clientY - (rect?.top ?? 0) };
  }, []);

  const roomAt = useCallback((p: Pt): string | null => {
    const now = live.current;
    if (!now.layout) return null;
    const hit = hitRoom(now.layout, now.rooms.map((r) => r.id), now.t, p);
    return hit === "unknown" ? null : hit;
  }, []);

  const handleDragOver = useCallback((p: Pt | null) => setDragOver(p ? roomAt(p) : null), [roomAt]);
  const handleDrop = useCallback(
    (person: string, p: Pt) => {
      const room = roomAt(p);
      if (room) onMove(person, room);
    },
    [roomAt, onMove],
  );

  const outputsByRoom = useMemo(() => {
    const map: Record<string, RoomOutput[]> = {};
    for (const output of outputs) (map[output.room] ??= []).push(output);
    return map;
  }, [outputs]);

  if (!layout) return <div ref={wrap} className="h-full w-full" />;

  const rem = size.rem;
  const markerR = 0.95 * rem;
  const selected = selectedPerson ? people.find((p) => p.id === selectedPerson) : undefined;
  const selectedBelief = selected ? beliefs[selected.id] : undefined;
  const known = (id: string): boolean => id === "away" || id === "unknown" || layout.plan[id] !== undefined;

  const believedIn: Record<string, Person[]> = {};
  const actualIn: Record<string, Person[]> = {};
  for (const person of people) {
    const belief = beliefs[person.id];
    const believed = belief && known(belief.room) ? belief.room : "unknown";
    (believedIn[believed] ??= []).push(person);
    const actual = truth[person.id]?.room;
    if (actual && known(actual) && actual !== believed) (actualIn[actual] ??= []).push(person);
  }

  const markerBox = (id: string): Box | undefined => {
    const box = roomBox(layout, id, t);
    if (!box) return undefined;
    if (id === "away" || id === "unknown") return { x: box.x + box.w * 0.52, y: box.y - markerR * 0.35, w: box.w * 0.46, h: box.h };
    const minY = box.y + lerp(1.45 * rem, box.h * 0.33, t) + lerp(1.2 * rem, 0, t) + markerR + 0.4 * rem;
    const cy = Math.max(box.y + box.h / 2 + markerR * 0.35, minY);
    return { x: box.x, y: cy - box.h / 2 - markerR * 0.35, w: box.w, h: box.h };
  };

  const rx = (id: string): number => {
    const box = roomBox(layout, id, t)!;
    return lerp(5, Math.min(box.w, box.h) / 2, t * t);
  };

  const beliefPos: Record<string, Pt> = {};
  for (const [room, list] of Object.entries(believedIn)) {
    const box = markerBox(room);
    if (!box) continue;
    list.forEach((person, i) => (beliefPos[person.id] = slot(box, i, list.length + (actualIn[room]?.length ?? 0), markerR)));
  }

  const arrows = people.flatMap((person) => {
    const belief = beliefs[person.id];
    const heading = belief?.headingTo;
    const from = beliefPos[person.id];
    if (!belief || !heading || heading.prob < 0.5 || heading.etaS > 900 || !from || !layout.plan[belief.room] || !layout.plan[heading.room] || heading.room === belief.room) return [];
    const toBox = roomBox(layout, heading.room, t)!;
    const via = waypoints(layout, edges, [belief.room, heading.room], t);
    const endCenter = center(toBox);
    const last = via[via.length - 1] ?? from;
    const dist = Math.hypot(endCenter.x - last.x, endCenter.y - last.y) || 1;
    const dir = { x: (endCenter.x - last.x) / dist, y: (endCenter.y - last.y) / dist };
    const reach = Math.min(dist, lerp(1.5 * rem, 0.4 * rem, t));
    const end = { x: last.x + dir.x * reach, y: last.y + dir.y * reach };
    const first = via[0] ?? from;
    const lead = via[0] ?? end;
    const fromBox = roomBox(layout, belief.room, t)!;
    const below = { x: from.x, y: from.y + markerR + 1.05 * rem };
    const near = below.y + 0.75 * rem < fromBox.y + fromBox.h - 2 * rem ? below : lead;
    const along = { x: (first.x + last.x) / 2, y: (first.y + last.y) / 2 };
    return [{ person, heading, points: [from, ...via, end], near, along, vertical: Math.abs(dir.y) > Math.abs(dir.x), key: `${belief.room}>${heading.room}` }];
  });
  const arrowLabels = Object.values(
    arrows.reduce<Record<string, { key: string; near: Pt; along: Pt; vertical: boolean; people: Person[]; prob: number; etaS: number }>>((groups, arrow) => {
      const group = (groups[arrow.key] ??= { key: arrow.key, near: arrow.near, along: arrow.along, vertical: arrow.vertical, people: [], prob: arrow.heading.prob, etaS: arrow.heading.etaS });
      group.people.push(arrow.person);
      group.near = { x: group.near.x + (arrow.near.x - group.near.x) / group.people.length, y: arrow.near.y };
      if (arrow.person.id === selectedPerson || group.people.length === 1) {
        group.prob = arrow.heading.prob;
        group.etaS = arrow.heading.etaS;
      }
      return groups;
    }, {}),
  );

  const edgeMarks = edges.map((edge) => {
          const quad = edgeQuad(layout, edge, t);
          if (!quad) return null;
          const adjacent = layout.edgeAdjacent[edge.id];
          const d = `M${quad.map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join("L")}`;
          const label = edge.via === "stairs" ? "stairs" : null;
          const mid = { x: (quad[1].x + quad[2].x) / 2, y: (quad[1].y + quad[2].y) / 2 };
          return (
            <g key={edge.id} data-edge={edge.id}>
              <path
                d={d}
                fill="none"
                stroke={adjacent ? (t < 0.5 ? "var(--ink)" : "var(--ink-2)") : "var(--ink-2)"}
                strokeWidth={adjacent ? lerp(edge.via === "open" ? 3 : 5, 2, t) : 2}
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray={edge.via === "stairs" ? "2 6" : edge.via === "open" && t > 0.5 ? "10 6" : undefined}
                opacity={adjacent ? lerp(edge.via === "open" ? 0.55 : 0.9, 0.8, t) : 0.8}
              />
              {label && (
                <text x={mid.x} y={mid.y - 0.45 * rem} textAnchor="middle" className="text-meta select-none" fill="var(--ink-3)">
                  {label}
                </text>
              )}
            </g>
          );
        });

  return (
    <div ref={wrap} className="relative h-full w-full select-none" data-tour="home-house" data-morph={t.toFixed(2)}>
      <svg ref={svg} width={size.w} height={size.h} viewBox={`0 0 ${size.w} ${size.h}`} className="block" role="img" aria-label="The house: rooms, doors and where each person is believed to be">
        <defs>
          {people.map((person) => (
            <marker key={person.id} id={`head-${person.id}`} viewBox="0 0 10 10" refX="7" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0 10 5 0 10z" fill={personColor(person)} />
            </marker>
          ))}
        </defs>

        {layout.floors.map((floor) => (
          <text key={floor.floor} x={floor.x + 2} y={floor.y} className="text-label select-none" fill="var(--ink-2)" opacity={1 - t}>
            {floor.label}
          </text>
        ))}

        {t >= 0.5 && edgeMarks}

        {rooms.map((room) => {
          const box = roomBox(layout, room.id, t);
          if (!box) return null;
          const prob = selectedBelief ? (selectedBelief.probs[room.id] ?? 0) : null;
          const lights = (outputsByRoom[room.id] ?? []).filter((o) => o.kind === "light");
          const light = lights.reduce((max, o) => Math.max(max, o.on ? (o.level ?? 1) : 0), 0);
          return (
            <RoomShape
              key={room.id}
              room={room}
              box={box}
              rx={rx(room.id)}
              t={t}
              rem={rem}
              light={light}
              tempC={dynamics[room.id]?.tempC}
              iq={intelligence[room.id]?.iq}
              outputs={outputsByRoom[room.id] ?? []}
              selected={selectedRoom === room.id}
              target={dragOver === room.id}
              occupied={(believedIn[room.id]?.length ?? 0) > 0}
              lightTheme={lightTheme}
              tint={selected ? personColor(selected) : null}
              prob={prob}
              onSelect={onSelectRoom}
            />
          );
        })}

        {t < 0.5 && edgeMarks}

        {(["unknown", "away"] as const).map((id) => {
          const box = layout.trays[id];
          const count = (believedIn[id]?.length ?? 0) + (actualIn[id]?.length ?? 0);
          if (id === "unknown" && count === 0) return null;
          const prob = id === "away" && selectedBelief ? (selectedBelief.probs.away ?? 0) : null;
          return (
            <g key={id} data-room-shape={id}>
              <rect
                x={box.x}
                y={box.y}
                width={box.w}
                height={box.h}
                rx={box.h / 2}
                fill={prob !== null && selected ? personColor(selected) : "none"}
                fillOpacity={prob !== null ? prob * 0.7 : 0}
                stroke={dragOver === id ? "var(--ink)" : "var(--line-strong)"}
                strokeWidth={dragOver === id ? 2.5 : 1}
                strokeDasharray="5 5"
              />
              <text x={box.x + 1.1 * rem} y={box.y + box.h / 2} dominantBaseline="central" className="text-label select-none" fill="var(--ink-2)">
                {id === "away" ? "Out of the house" : "Not located"}
              </text>
            </g>
          );
        })}

        {arrows.map(({ person, points }) => (
          <path
            key={`arrow-${person.id}`}
            data-heading={person.id}
            pointerEvents="none"
            d={`M${points.map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join("L")}`}
            fill="none"
            stroke={personColor(person)}
            strokeWidth={2.5}
            strokeDasharray="6 5"
            strokeLinejoin="round"
            markerEnd={`url(#head-${person.id})`}
          />
        ))}
        {arrowLabels.map((group, index) => {
          const dots = group.people.length * 0.8 * rem;
          const text = `${Math.round(group.prob * 100)}% in ${formatEta(group.etaS)}`;
          const width = dots + (text.length * 0.5 + 1.1) * rem;
          const side = width / 2 + 0.7 * rem;
          const inGraph = { x: group.along.x - (group.vertical ? side : 0), y: group.along.y - (group.vertical ? 0 : 1.5 * rem) };
          const stack = arrowLabels.filter((other, j) => j < index && other.key.split(">")[0] === group.key.split(">")[0]).length;
          const at = lerpPt({ x: group.near.x, y: group.near.y + stack * 1.75 * rem }, { x: inGraph.x, y: inGraph.y + stack * 1.75 * rem }, t);
          return (
            <g
              key={group.key}
              transform={`translate(${Math.min(size.w - width / 2 - 4, Math.max(width / 2 + 4, at.x))} ${at.y})`}
              pointerEvents="none"
              data-heading-label={group.key}
            >
              <rect x={-width / 2} y={-0.75 * rem} width={width} height={1.5 * rem} rx={3} fill="var(--raised)" stroke="var(--line-strong)" />
              {group.people.map((person, i) => (
                <circle key={person.id} cx={-width / 2 + (0.75 + i * 0.8) * rem} r={0.3 * rem} fill={personColor(person)} />
              ))}
              <text x={-width / 2 + dots + 0.75 * rem} dominantBaseline="central" className="readout text-meta select-none" fill="var(--ink)">
                {text}
              </text>
            </g>
          );
        })}

        {Object.entries(actualIn).flatMap(([room, list]) => {
          const box = markerBox(room);
          if (!box) return [];
          return list.map((person, i) => {
            const offset = believedIn[room]?.length ?? 0;
            const p = slot(box, i + offset, list.length + offset, markerR);
            return <Marker key={`truth-${person.id}`} person={person} room={room} x={p.x} y={p.y} r={markerR} ghost instant={morphing} route={route} />;
          });
        })}

        {people.map((person) => {
          const p = beliefPos[person.id];
          if (!p) return null;
          const belief = beliefs[person.id];
          const room = belief && known(belief.room) ? belief.room : "unknown";
          return (
            <Marker
              key={`belief-${person.id}`}
              person={person}
              room={room}
              x={p.x}
              y={p.y}
              r={markerR}
              selected={selectedPerson === person.id}
              instant={morphing}
              route={route}
              toLocal={toLocal}
              onPick={onSelectPerson}
              onDragOver={canMove ? handleDragOver : undefined}
              onDrop={canMove ? handleDrop : undefined}
            />
          );
        })}
      </svg>
    </div>
  );
}
