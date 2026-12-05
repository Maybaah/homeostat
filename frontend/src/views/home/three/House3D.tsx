import { Canvas } from "@react-three/fiber";
import { TriangleAlert } from "lucide-react";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import * as THREE from "three";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAllDynamics, useAllIntelligence, useAudioEvents, useBeliefs, useClock, useEdges, useEngine, useInputs, useLatestPowerFrame, useOutputs, usePeople, useRooms, useTruth } from "@/data";
import { useTheme } from "@/design/theme";
import { useChartTokens } from "@/design/tokens";
import { formatPower } from "@/lib/format";
import { cn } from "@/lib/utils";
import { PersonChip } from "@/primitives";
import { floorLabel } from "../geometry";
import { buildHouse } from "./model";
import { Scene, createStage, type FigureSpec, type Layers, type RoomLive, type SoundSpec } from "./Scene";

export type House3DProps = {
  selectedRoom: string;
  selectedPerson: string | null;
  canMove: boolean;
  leaving: boolean;
  onLeft: () => void;
  onSelectRoom: (id: string | null) => void;
  onSelectPerson: (id: string) => void;
  onMove: (person: string, room: string) => void;
  onUnavailable: (reason: string) => void;
};

const LAYERS: { id: keyof Layers; label: string }[] = [
  { id: "people", label: "People" },
  { id: "light", label: "Light" },
  { id: "heat", label: "Heat" },
  { id: "signals", label: "Signals" },
  { id: "labels", label: "Labels" },
];
const MOVING = /walk|mov|run|fall|stand|wave|activ|exercise|cook/i;
const formatEta = (s: number): string => (s >= 90 ? `${Math.round(s / 60)} min` : `${Math.max(1, Math.round(s))} s`);
// @react-three/fiber 9 still builds a THREE.Clock, which three r183+ reports as deprecated on every start.
THREE.setConsoleFunction((level, message, ...rest) => {
  if (typeof message === "string" && message.startsWith("THREE.Clock:")) return;
  console[level](message, ...rest);
});
const reducedMotion = (): boolean => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

function IqRing({ iq }: { iq: number }) {
  const prev = useRef(iq);
  const [bump, setBump] = useState(0);
  useEffect(() => {
    if (iq > prev.current + 0.5) setBump((n) => n + 1);
    prev.current = iq;
  }, [iq]);
  const share = Math.min(1, Math.max(0, iq / 100));
  const c = 2 * Math.PI * 9;
  return (
    <span key={bump} className={cn("relative grid size-5 shrink-0 place-items-center", bump > 0 && "h3d-bump")} title={`Room IQ ${Math.round(iq)} of 100`}>
      <svg viewBox="0 0 24 24" className="absolute inset-0 -rotate-90" aria-hidden>
        <circle cx="12" cy="12" r="9" fill="none" stroke="var(--line-strong)" strokeWidth="2.5" />
        <circle cx="12" cy="12" r="9" fill="none" stroke="var(--ink)" strokeWidth="2.5" strokeDasharray={`${share * c} ${c}`} />
      </svg>
    </span>
  );
}

function Ready({ onReady }: { onReady: () => void }) {
  useEffect(() => {
    onReady();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return null;
}

export default function House3D({ selectedRoom, selectedPerson, canMove, leaving, onLeft, onSelectRoom, onSelectPerson, onMove, onUnavailable }: House3DProps) {
  const rooms = useRooms();
  const edges = useEdges();
  const people = usePeople();
  const beliefs = useBeliefs();
  const truth = useTruth();
  const outputs = useOutputs();
  const inputs = useInputs();
  const dynamics = useAllDynamics();
  const intelligence = useAllIntelligence();
  const clock = useClock();
  const audio = useAudioEvents();
  const frame = useLatestPowerFrame();
  const csi = useEngine((s) => s.csi);
  const bare = useEngine((s) => s.home?.preset === "bare");
  const theme = useTheme((s) => s.theme);
  const tokens = useChartTokens();

  const stage = useMemo(createStage, []);
  const model = useMemo(() => buildHouse(rooms, edges), [rooms, edges]);
  const reduced = useMemo(reducedMotion, []);
  const [layers, setLayers] = useState<Layers>({ people: true, light: true, heat: true, signals: true, labels: true });
  const [exploded, setExploded] = useState(true);
  const [hover, setHover] = useState<string | null>(null);
  const [dropRoom, setDropRoom] = useState<string | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const [sounds, setSounds] = useState<(SoundSpec & { label: string })[]>([]);
  const [ready, setReady] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLDivElement>(null);
  const gone = useRef(false);
  const live = useRef({ canMove, truth, onMove, onSelectPerson });
  live.current = { canMove, truth, onMove, onSelectPerson };

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  useEffect(() => {
    if (!ready) return;
    if (leaving) {
      gone.current = true;
      stage.leave(onLeft);
      return;
    }
    const timer = setTimeout(() => stage.enter(), 320);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, leaving]);

  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!seen.current) {
      seen.current = new Set(audio.map((e) => e.id));
      return;
    }
    const fresh = audio.filter((e) => !seen.current!.has(e.id));
    if (fresh.length === 0) return;
    for (const e of fresh) seen.current.add(e.id);
    const now = performance.now();
    setSounds((list) => [...list.filter((s) => now - s.t0 < 5200), ...fresh.slice(-3).map((e) => ({ id: e.id, room: e.room, t0: now, label: e.homeEvent?.kind === "leak" ? "Water leak" : e.label }))]);
  }, [audio]);
  useEffect(() => {
    if (sounds.length === 0) return;
    const timer = setTimeout(() => setSounds((list) => list.filter((s) => performance.now() - s.t0 < 5200)), 5400);
    return () => clearTimeout(timer);
  }, [sounds]);

  const roomLive = useMemo(() => {
    const out: Record<string, RoomLive> = {};
    const kitchen = rooms.find((r) => r.kind === "kitchen")?.id;
    for (const room of rooms) {
      const mine = outputs.filter((o) => o.room === room.id);
      const lights = mine.filter((o) => o.kind === "light");
      const heating = mine.filter((o) => o.kind === "heating");
      const sensed = inputs.filter((i) => i.room === room.id);
      const water = sensed.reduce((max, i) => (i.kind === "water" && typeof i.value === "number" ? Math.max(max, i.value) : max), 0);
      const windows = csi[room.id];
      const inference = windows?.[windows.length - 1]?.inference;
      const hasCsi = sensed.some((i) => i.kind === "csi" || i.method === "csi");
      out[room.id] = {
        light: lights.reduce((max, o) => Math.max(max, o.on ? (o.level ?? 1) : 0), 0),
        hasLight: lights.length > 0,
        heating: heating.some((o) => o.on),
        hasHeating: heating.length > 0,
        tempC: dynamics[room.id]?.tempC,
        csi: !hasCsi ? "none" : !inference ? "idle" : MOVING.test(inference.activity.label) && inference.presence.occupied ? "moving" : inference.presence.occupied ? "present" : "idle",
        water,
        leak: mine.some((o) => o.kind === "alert" && o.on),
        appliances: (frame?.appliances ?? []).filter((a) => a.on && (a.room ?? kitchen) === room.id).map((a) => ({ id: a.id, label: `${a.label} ${formatPower(a.estimateW).value} ${formatPower(a.estimateW).unit}` })),
      };
    }
    return out;
  }, [rooms, outputs, inputs, dynamics, csi, frame]);

  const figures = useMemo(() => {
    const byRoom: Record<string, number> = {};
    const list: FigureSpec[] = people.map((person) => {
      const belief = beliefs[person.id];
      const room = belief && model.byId[belief.room] ? belief.room : null;
      const away = belief?.room === "away";
      const key = room ?? (away ? "away" : "");
      const index = key ? (byRoom[key] = (byRoom[key] ?? -1) + 1) : 0;
      const actual = truth[person.id]?.room;
      const heading = belief?.headingTo && room && belief.headingTo.room !== room && model.byId[belief.headingTo.room] && belief.headingTo.prob >= 0.3 ? { room: belief.headingTo.room, prob: belief.headingTo.prob } : null;
      return { person, room, index, count: 1, prob: room && belief ? (belief.probs[room] ?? 0) : 0, truth: actual && model.byId[actual] ? actual : null, heading, away };
    });
    return list.map((f) => ({ ...f, count: f.room ? byRoom[f.room] + 1 : f.away ? byRoom.away + 1 : 1 }));
  }, [people, beliefs, truth, model]);

  useEffect(() => {
    for (const room of model.rooms) {
      stage.anchors.set(`room:${room.id}`, { x: room.label.x, y: room.label.y, z: room.label.z, f: room.floor });
      stage.anchors.set(`alert:${room.id}`, { x: room.cx, y: 0.5, z: room.rect.z1 - 0.5, f: room.floor });
      stage.anchors.set(`spot:${room.id}`, { x: room.cx, y: 0.02, z: room.cz, f: room.floor });
      stage.anchors.set(`sound:${room.id}`, { x: room.cx, y: 0.7, z: room.cz + 0.5, f: room.floor });
      stage.anchors.set(`power:${room.id}`, { x: room.appliance.x, y: room.appliance.y + 0.62, z: room.appliance.z, f: room.floor });
    }
    model.floors.forEach((_, i) => stage.anchors.set(`floor:${i}`, { x: model.w / 2, y: 0, z: model.d / 2 + 0.35, f: i }));
    stage.invalidate();
  }, [model, stage]);

  const onHover = useCallback((room: string | null, event?: PointerEvent) => {
    setHover(room);
    const el = tip.current;
    const host = wrap.current;
    if (!el || !host || !event) return;
    const rect = host.getBoundingClientRect();
    const x = Math.min(rect.width - el.offsetWidth - 8, event.clientX - rect.left + 16);
    const y = Math.min(rect.height - el.offsetHeight - 8, event.clientY - rect.top + 18);
    el.style.transform = `translate3d(${Math.max(8, x)}px, ${Math.max(8, y)}px, 0)`;
  }, []);

  const startDrag = useCallback(
    (person: string, e: PointerEvent | ReactPointerEvent) => {
      if (e.button !== 0) return;
      const state = { sx: e.clientX, sy: e.clientY, active: false };
      stage.lock(true);
      const move = (ev: PointerEvent) => {
        if (!state.active) {
          if (!live.current.canMove || Math.hypot(ev.clientX - state.sx, ev.clientY - state.sy) < 5) return;
          state.active = true;
          setDragging(person);
        }
        const hit = stage.pick(ev.clientX, ev.clientY);
        if (hit) stage.drag = { person, x: hit.x, y: hit.y, z: hit.z };
        setDropRoom(hit?.room ?? null);
        stage.invalidate();
      };
      const up = (ev: PointerEvent) => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        window.removeEventListener("pointercancel", up);
        stage.drag = null;
        stage.lock(false);
        setDropRoom(null);
        setDragging(null);
        stage.invalidate();
        if (!state.active) {
          if (ev.type === "pointerup") live.current.onSelectPerson(person);
          return;
        }
        const hit = ev.type === "pointerup" ? stage.pick(ev.clientX, ev.clientY) : null;
        if (hit?.room && live.current.truth[person]?.room !== hit.room) live.current.onMove(person, hit.room);
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
      window.addEventListener("pointercancel", up);
    },
    [stage],
  );

  const toggleExplode = useCallback(() => {
    setExploded((on) => {
      stage.setExplode(!on);
      return !on;
    });
  }, [stage]);

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button, select, input, [role=combobox], [role=radio]")) return;
    const step = { ArrowLeft: [-0.22, 0], ArrowRight: [0.22, 0], ArrowUp: [0, -0.12], ArrowDown: [0, 0.12] }[e.key];
    if (step) stage.orbit(step[0], step[1]);
    else if (e.key === "+" || e.key === "=") stage.zoom(0.85);
    else if (e.key === "-" || e.key === "_") stage.zoom(1.18);
    else if (e.key === "e" || e.key === "E") toggleExplode();
    else if (e.key === "Escape") {
      onSelectRoom(null);
      if (selectedPerson) onSelectPerson(selectedPerson);
    } else return;
    e.preventDefault();
  };

  const hour = useMemo(() => {
    const m = clock?.t.match(/T(\d\d):(\d\d)/);
    return m ? Number(m[1]) + Number(m[2]) / 60 : 12;
  }, [clock?.t]);
  const posterior = selectedPerson ? (beliefs[selectedPerson]?.probs ?? null) : null;
  const hovered = hover ? rooms.find((r) => r.id === hover) : undefined;
  const hoveredLive = hover ? roomLive[hover] : undefined;
  const here = hover ? figures.filter((f) => f.room === hover).map((f) => f.person.name) : [];
  const actuallyHere = hover ? figures.filter((f) => f.truth === hover && f.room !== hover).map((f) => f.person.name) : [];
  const chosen = people.find((p) => p.id === selectedPerson);
  const show = layers.labels && !leaving;
  const chip = "flex items-center gap-1.5 rounded-tag border border-line bg-well px-1.5 py-0.5 text-meta whitespace-nowrap text-ink-2";

  return (
    <div
      ref={wrap}
      tabIndex={0}
      role="application"
      aria-label="3D house. Drag to orbit, scroll to zoom, right-drag to pan. Arrow keys orbit, plus and minus zoom, E explodes the floors, Escape clears the selection."
      onKeyDown={onKey}
      className={cn("relative h-full w-full overflow-hidden rounded-b-none outline-none select-none focus-visible:ring-2 focus-visible:ring-ink focus-visible:ring-inset", dragging && "cursor-grabbing")}
      data-tour="home-house"
      data-ready={ready}
      data-exploded={exploded}
    >
      <style>{"@keyframes h3d-bump{0%{transform:scale(1)}35%{transform:scale(1.5)}100%{transform:scale(1)}}.h3d-bump{animation:h3d-bump 900ms cubic-bezier(0.2,0,0,1)}@media (prefers-reduced-motion: reduce){.h3d-bump{animation:none}}"}</style>
      <Canvas
        frameloop="demand"
        shadows="percentage"
        dpr={[1, 2]}
        camera={{ fov: 30, near: 0.5, far: 240, position: [0, 34, 0.6] }}
        gl={{ antialias: true, powerPreference: "high-performance" }}
        onCreated={({ gl }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping;
          gl.toneMappingExposure = 1.05;
          gl.domElement.addEventListener("webglcontextlost", (event) => {
            event.preventDefault();
            if (!gone.current) onUnavailable("The 3D view lost its graphics context, so the plan is showing instead.");
          });
        }}
        onPointerMissed={() => setHover(null)}
      >
        <Scene
          model={model}
          edges={edges}
          stage={stage}
          tokens={tokens}
          dark={theme === "dark"}
          layers={layers}
          bare={bare}
          hour={hour}
          live={Boolean(clock?.playing) && !reduced && !leaving}
          reduced={reduced}
          rooms={roomLive}
          figures={figures}
          sounds={sounds}
          selectedRoom={selectedRoom}
          selectedPerson={selectedPerson}
          posterior={posterior}
          hoverRoom={hover}
          dropRoom={dropRoom}
          canDrag={canMove}
          onHover={onHover}
          onSelectRoom={onSelectRoom}
          onPersonDown={startDrag}
        />
        <Ready onReady={() => setReady(true)} />
      </Canvas>

      <div
        ref={(el) => {
          stage.labels = el;
        }}
        className={cn("group pointer-events-none absolute inset-0 overflow-hidden", !show && "hidden")}
      >
        {rooms.map((room) => (
          <div key={room.id} data-label={`room:${room.id}`} data-align={model.byId[room.id]?.label.align ?? "left"} data-pri={room.id === selectedRoom ? 60 : 40} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
            <span className={cn(chip, room.id === selectedRoom && "border-ink text-ink")}>
              {!bare && <IqRing iq={intelligence[room.id]?.iq ?? 0} />}
              {room.name}
              {layers.heat && roomLive[room.id]?.tempC !== undefined && <span className="readout text-ink-3">{roomLive[room.id].tempC!.toFixed(1)}°</span>}
            </span>
          </div>
        ))}
        {model.floors.map((floor, i) => (
          <div key={floor} data-label={`floor:${i}`} data-align="right" data-pri={30} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
            <span className="text-meta font-medium whitespace-nowrap text-ink-2">{floorLabel(floor)}</span>
          </div>
        ))}
        {!bare &&
          layers.people &&
          figures.map((f) => (
            <div key={f.person.id} data-label={`person:${f.person.id}`} data-pri={100} data-person-3d={f.person.id} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
              <span
                className={cn("pointer-events-auto block touch-none rounded-full pb-1", canMove ? "cursor-grab" : "cursor-pointer", selectedPerson === f.person.id && "outline-2 outline-offset-2 outline-ink")}
                onPointerDown={(e) => startDrag(f.person.id, e)}
              >
                <PersonChip person={f.person} showName={false} size="sm" />
              </span>
            </div>
          ))}
        {!bare &&
          layers.people &&
          figures
            .filter((f) => f.truth && f.truth !== f.room)
            .map((f) => (
              <div key={f.person.id} data-label={`ghost:${f.person.id}`} data-pri={80} className="absolute top-0 left-0 pb-1" style={{ visibility: "hidden" }}>
                <PersonChip person={f.person} variant="truth" showName={false} size="sm" />
              </div>
            ))}
        {!bare &&
          layers.people &&
          figures
            .filter((f) => f.heading)
            .map((f) => {
              const eta = beliefs[f.person.id]?.headingTo?.etaS ?? 0;
              return (
                <div key={f.person.id} data-label={`heading:${f.person.id}`} data-pri={70} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
                  <span className={cn(chip, "readout text-ink")}>
                    <span className="size-2 rounded-full" style={{ background: tokens.person(f.person.id) }} />
                    {Math.round(f.heading!.prob * 100)}% · {formatEta(eta)}
                  </span>
                </div>
              );
            })}
        {!bare &&
          layers.signals &&
          rooms.map((room) => {
            const data = roomLive[room.id];
            if (!data) return null;
            const sound = sounds.filter((s) => s.room === room.id).at(-1);
            return (
              <Fragment key={room.id}>
                {data.leak && (
                  <div data-label={`alert:${room.id}`} data-pri={95} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
                    <span className={cn(chip, "border-crit font-medium text-ink")}>
                      <TriangleAlert className="size-4 text-crit" />
                      {data.water > 0.05 ? `Leak ${data.water.toFixed(1)} L/min` : "Alert"}
                    </span>
                  </div>
                )}
                {sound && (
                  <div data-label={`sound:${room.id}`} data-pri={90} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
                    <span className={cn(chip, "text-ink")}>
                      <span className="size-2 rounded-full bg-sound" />
                      {sound.label}
                    </span>
                  </div>
                )}
                {data.appliances.length > 0 && (
                  <div data-label={`power:${room.id}`} data-pri={65} className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
                    <span className={cn(chip, "readout text-ink")}>
                      <span className="size-2 rounded-full bg-electricity" />
                      {data.appliances.map((a) => a.label).join(", ")}
                    </span>
                  </div>
                )}
              </Fragment>
            );
          })}
        {rooms.map((room) => (
          <div key={room.id} data-label={`spot:${room.id}`} data-spot="" className="absolute top-0 left-0" style={{ visibility: "hidden" }}>
            <button
              type="button"
              data-room-3d={room.id}
              aria-label={`Select the ${room.name.toLowerCase()}`}
              aria-pressed={room.id === selectedRoom}
              onClick={() => onSelectRoom(room.id)}
              className="block size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-ink opacity-0 focus-visible:opacity-100"
            />
          </div>
        ))}
      </div>

      <div className="absolute top-2 left-3 flex items-center gap-2">
        <ToggleGroup
          type="multiple"
          value={LAYERS.filter((l) => layers[l.id]).map((l) => l.id)}
          onValueChange={(on) => setLayers(Object.fromEntries(LAYERS.map((l) => [l.id, on.includes(l.id)])) as Layers)}
          aria-label="Layers"
          className="h-8 bg-well"
          data-tour="home-3d-layers"
        >
          {LAYERS.map((l) => (
            <ToggleGroupItem key={l.id} value={l.id} className="px-2 text-meta">
              {l.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
      <div className="absolute right-3 bottom-2 flex items-center gap-1.5" data-tour="home-3d-views">
        <Button size="sm" className="bg-well" onClick={() => stage.fly("front")}>
          Front
        </Button>
        <Button size="sm" className="bg-well" onClick={() => stage.fly("top")}>
          Top
        </Button>
        <Button size="sm" className={cn("bg-well", exploded && "border-ink text-ink")} aria-pressed={exploded} onClick={toggleExplode}>
          Explode floors
        </Button>
        <Button
          size="sm"
          className="bg-well"
          onClick={() => {
            setExploded(true);
            stage.fly("home");
          }}
        >
          Reset
        </Button>
      </div>

      {chosen && canMove && !bare && (
        <div className="absolute top-12 left-3 flex items-center gap-2 rounded-control border border-line bg-well py-1 pr-1 pl-3 text-meta text-ink-2">
          Send {chosen.name} to
          <Select value="" onValueChange={(room) => onMove(chosen.id, room)}>
            <SelectTrigger className="h-8 min-w-[9rem] text-meta" aria-label={`Send ${chosen.name} to a room`}>
              <SelectValue placeholder="a room" />
            </SelectTrigger>
            <SelectContent>
              {rooms.map((r) => (
                <SelectItem key={r.id} value={r.id}>
                  {r.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}

      <div ref={tip} role="tooltip" className={cn("pointer-events-none absolute top-0 left-0 z-10 max-w-[18rem] rounded-panel border border-line bg-raised px-3 py-2 shadow-float", (!hovered || dragging) && "invisible")}>
        {hovered && (
          <>
            <p className="text-label font-medium text-ink">{hovered.name}</p>
            <p className="readout text-meta text-ink-2">
              {hoveredLive?.tempC !== undefined ? `${hoveredLive.tempC.toFixed(1)} °C` : "No temperature sensor"}
              {hoveredLive?.hasLight ? `, light ${hoveredLive.light > 0 ? `${Math.round(hoveredLive.light * 100)}%` : "off"}` : ", no light"}
            </p>
            <p className="text-meta text-ink-2">{here.length > 0 ? `Believed here: ${here.join(", ")}` : "Nobody believed here"}</p>
            {actuallyHere.length > 0 && <p className="text-meta text-ink-3">Actually here: {actuallyHere.join(", ")}</p>}
          </>
        )}
      </div>
    </div>
  );
}
