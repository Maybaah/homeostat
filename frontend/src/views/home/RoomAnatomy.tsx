import type { Edge, InputKind, OutputKind, Room, RoomInput, RoomOutput, SensingMethod, Skill, SkillDefinition } from "@hackathon418/shared";
import {
  Activity,
  Bluetooth,
  Camera,
  Check,
  DoorOpen,
  Droplets,
  Flame,
  Gauge,
  Lock,
  Mic,
  Plus,
  Sun,
  Thermometer,
  Trash2,
  Wifi,
  X,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { engine, useEdges, useMethods, usePeople, useRoomInputs, useRoomIntelligence, useRoomOutputs, useRooms } from "@/data";
import { cn } from "@/lib/utils";
import { SourceBadge } from "@/primitives";
import { REPLAY_REASON, useEngineAction, useSkillCatalog, useSupports } from "./engineAction";
import { floorLabel } from "./geometry";
import { OUTPUT_ICON } from "./HouseCanvas";

const INPUT_ICON: Record<InputKind, LucideIcon> = {
  ble: Bluetooth,
  thermal: Flame,
  motion: Activity,
  csi: Wifi,
  power: Zap,
  microphone: Mic,
  temperature: Thermometer,
  humidity: Droplets,
  illuminance: Sun,
  door: DoorOpen,
  water: Droplets,
  camera: Camera,
};

type Candidate = { kind: string; label: string; tokens: string[] };

const SENSING: (Candidate & { kind: InputKind })[] = [
  { kind: "ble", label: "Bluetooth scanner", tokens: ["in:ble", "method:ble"] },
  { kind: "motion", label: "Motion sensor (PIR)", tokens: ["in:motion", "method:motion"] },
  { kind: "thermal", label: "Thermal array", tokens: ["in:thermal", "method:thermal"] },
  { kind: "csi", label: "Wi-Fi CSI link", tokens: ["in:csi", "method:csi"] },
  { kind: "power", label: "Mains power meter", tokens: ["in:power", "method:nilm"] },
  { kind: "microphone", label: "Microphone", tokens: ["in:microphone", "method:audio"] },
];

const PLAIN_INPUTS: (Candidate & { kind: InputKind })[] = [
  { kind: "temperature", label: "Temperature sensor", tokens: ["in:temperature"] },
  { kind: "illuminance", label: "Light level sensor", tokens: ["in:illuminance"] },
  { kind: "humidity", label: "Humidity sensor", tokens: ["in:humidity"] },
  { kind: "door", label: "Door contact", tokens: ["in:door"] },
  { kind: "water", label: "Water flow meter", tokens: ["in:water"] },
  { kind: "camera", label: "Camera", tokens: ["in:camera"] },
];

const OUTPUTS: (Candidate & { kind: OutputKind })[] = [
  { kind: "light", label: "Ceiling light", tokens: ["out:light"] },
  { kind: "heating", label: "Radiator valve", tokens: ["out:heating"] },
  { kind: "speaker", label: "Speaker", tokens: ["out:speaker"] },
  { kind: "tv", label: "TV", tokens: ["out:tv"] },
  { kind: "blind", label: "Blind", tokens: ["out:blind"] },
  { kind: "alert", label: "Alert", tokens: ["out:alert"] },
  { kind: "plug", label: "Smart plug", tokens: ["out:plug"] },
  { kind: "fan", label: "Fan", tokens: ["out:fan"] },
];


function inputTokens(input: RoomInput, methods: Record<SensingMethod, boolean> | null): string[] {
  const tokens = [`in:${input.kind}`];
  if (input.method && methods?.[input.method] !== false) tokens.push(`method:${input.method}`);
  return tokens;
}

function formatValue(input: RoomInput): string {
  const v = input.value;
  if (v === null || v === undefined) return "no reading yet";
  if (typeof v === "boolean") return input.kind === "motion" ? (v ? "motion" : "still") : v ? "yes" : "no";
  if (typeof v === "number") return `${Number.isInteger(v) ? v : v.toFixed(1)}${input.unit ? ` ${input.unit}` : ""}`;
  return String(v);
}

function formatOutput(output: RoomOutput): string {
  if (!output.on) return output.kind === "heating" && output.target !== undefined ? `off, holds ${output.target.toFixed(0)}°C` : "off";
  if (output.kind === "heating" && output.target !== undefined) return `on, to ${output.target.toFixed(1)}°C`;
  if (output.level !== undefined && output.kind !== "alert") return `on at ${Math.round(output.level * 100)}%`;
  return "on";
}

const shortNeed = (need: string): string => need.replace(/\s*\(.*?\)/g, "").replace(/^a light, radiator, speaker or TV$/, "an output").replace(/^presence sensing$/, "presence");

function unlockedWith(skill: SkillDefinition, tokens: Set<string>): boolean {
  return skill.requires.every((req) => req.anyOf.some((token) => tokens.has(token)));
}

function describeCandidate(candidate: Candidate, catalog: SkillDefinition[] | null, present: Set<string>): string {
  if (!catalog) return "";
  const after = new Set([...present, ...candidate.tokens]);
  const unlocks = catalog.filter((skill) => !unlockedWith(skill, present) && unlockedWith(skill, after));
  if (unlocks.length > 0) return `Unlocks ${unlocks.map((s) => s.label.toLowerCase()).join(" and ")}`;
  const partial = catalog.find((skill) => !unlockedWith(skill, after) && skill.requires.some((req) => req.anyOf.some((token) => candidate.tokens.includes(token)) && !req.anyOf.some((token) => present.has(token))));
  if (partial) {
    const still = partial.requires.filter((req) => !req.anyOf.some((token) => after.has(token))).map((req) => req.label);
    return `A step towards ${partial.label.toLowerCase()}, which still needs ${still.join(" and ")}`;
  }
  if (candidate.tokens.some((token) => token.startsWith("method:"))) return "More evidence for who is where";
  return "No skill uses this yet";
}

function AddMenu({
  label,
  tour,
  candidates,
  catalog,
  present,
  disabled,
  next = false,
  onAdd,
}: {
  label: string;
  tour: string;
  candidates: Candidate[];
  catalog: SkillDefinition[] | null;
  present: Set<string>;
  disabled: string | null;
  next?: boolean;
  onAdd: (kind: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const trigger = (
    <Button size="sm" variant={next ? "primary" : "outline"} disabled={disabled !== null || candidates.length === 0} data-tour={tour} data-next={next || undefined}>
      <Plus className="size-4" />
      {label}
    </Button>
  );
  if (disabled !== null) {
    return (
      <Tooltip content={disabled}>
        <span tabIndex={0}>{trigger}</span>
      </Tooltip>
    );
  }
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent className="w-[26rem] p-1" data-tour={`${tour}-menu`}>
        {candidates.map((candidate) => {
          const note = describeCandidate(candidate, catalog, present);
          return (
            <button
              key={candidate.kind}
              type="button"
              data-add={candidate.kind}
              onClick={() => {
                setOpen(false);
                onAdd(candidate.kind);
              }}
              className="flex w-full flex-col items-start rounded-tag px-3 py-2 text-left hover:bg-hover"
            >
              <span className="text-label font-medium text-ink">{candidate.label}</span>
              {note && <span className={cn("text-meta", note.startsWith("Unlocks") ? "text-ink" : "text-ink-3")}>{note}</span>}
            </button>
          );
        })}
      </PopoverContent>
    </Popover>
  );
}

type LinkSpec = { from: number; to: number; live: boolean; hot: boolean };

function Links({ from, to, height, links, active }: { from: number[]; to: number[]; height: number; links: LinkSpec[]; active: boolean }) {
  return (
    <div className="relative" aria-hidden>
      <svg viewBox={`0 0 10 ${Math.max(1, height)}`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
        {[...links]
          .sort((a, b) => Number(a.hot) - Number(b.hot))
          .map((link) => {
            const y0 = from[link.from];
            const y1 = to[link.to];
            if (y0 === undefined || y1 === undefined) return null;
            return (
              <path
                key={`${link.from}-${link.to}`}
                d={`M0 ${y0}C5 ${y0} 5 ${y1} 10 ${y1}`}
                fill="none"
                vectorEffect="non-scaling-stroke"
                stroke={link.hot ? "var(--ink)" : "var(--ink-3)"}
                strokeWidth={link.hot ? 2 : 1}
                strokeDasharray={link.live ? undefined : "2 4"}
                opacity={link.hot ? 1 : active ? 0.12 : 0.26}
              />
            );
          })}
      </svg>
    </div>
  );
}

function Row({ children, hot, fresh, onHover }: { children: ReactNode; hot?: boolean; fresh?: boolean; onHover: (on: boolean) => void }) {
  return (
    <li
      data-row
      tabIndex={0}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      onFocus={() => onHover(true)}
      onBlur={() => onHover(false)}
      className={cn(
        "group flex min-h-[1.95rem] min-w-0 items-center gap-2 border-l-2 px-2 py-[0.15rem] outline-none transition-colors duration-500 ease-instrument",
        fresh ? "border-ink bg-raised" : hot ? "border-ink-2 bg-hover" : "border-transparent",
      )}
    >
      {children}
    </li>
  );
}

function IqDial({ iq, delta }: { iq: number; delta: number | null }) {
  const r = 22;
  const c = 2 * Math.PI * r;
  return (
    <div className="flex items-center gap-3" data-tour="home-iq">
      <svg viewBox="-28 -28 56 56" className="size-14 shrink-0" role="img" aria-label={`Room IQ ${Math.round(iq)} of 100`}>
        <circle r={r} fill="none" stroke="var(--line-strong)" strokeWidth={5} />
        <circle
          r={r}
          fill="none"
          stroke="var(--ink)"
          strokeWidth={5}
          strokeDasharray={`${(c * Math.min(100, Math.max(0, iq))) / 100} ${c}`}
          transform="rotate(-90)"
          style={{ transition: "stroke-dasharray 480ms cubic-bezier(0.2,0,0,1)" }}
        />
      </svg>
      <div className="leading-none">
        <div className="flex items-baseline gap-2">
          <span className="readout text-readout text-ink" data-iq={iq.toFixed(1)}>
            {Math.round(iq)}
          </span>
          {delta !== null && Math.abs(delta) >= 0.5 && (
            <span className="readout rounded-tag border border-ink px-1.5 py-0.5 text-meta font-semibold text-ink" data-iq-delta>
              {delta > 0 ? "+" : "−"}
              {Math.abs(Math.round(delta))}
            </span>
          )}
        </div>
        <span className="text-meta text-ink-2">Room IQ, of 100</span>
      </div>
    </div>
  );
}

export function RoomAnatomy({ room, onRemoved }: { room: Room; onRemoved: () => void }) {
  const inputs = useRoomInputs(room.id);
  const outputs = useRoomOutputs(room.id);
  const intelligence = useRoomIntelligence(room.id);
  const methods = useMethods();
  const edges = useEdges();
  const rooms = useRooms();
  const peopleCount = usePeople().length;
  const catalog = useSkillCatalog();
  const canEdit = useSupports("POST", "/home/inputs");
  const { run, error } = useEngineAction();
  const [hover, setHover] = useState<{ col: "in" | "skill" | "out"; id: string } | null>(null);
  const [fresh, setFresh] = useState<Set<string>>(new Set());
  const [delta, setDelta] = useState<number | null>(null);
  const burstBase = useRef<{ iq: number; at: number } | null>(null);
  const burstTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(burstTimer.current), []);
  const baseline = useRef<{ room: string; unlocked: Set<string>; iq: number; loaded: boolean } | null>(null);

  const grid = useRef<HTMLDivElement>(null);
  const [ys, setYs] = useState<{ in: number[]; skill: number[]; out: number[]; h: number }>({ in: [], skill: [], out: [], h: 0 });

  const skills: Skill[] = intelligence?.skills ?? [];
  const iq = intelligence?.iq ?? 0;
  const unlockedKey = skills.filter((s) => s.unlocked).map((s) => s.id).join(",");

  useEffect(() => {
    if (!intelligence) return;
    const now = new Set(unlockedKey ? unlockedKey.split(",") : []);
    const prev = baseline.current;
    baseline.current = { room: room.id, unlocked: now, iq, loaded: true };
    if (!prev || prev.room !== room.id || !prev.loaded) {
      clearTimeout(burstTimer.current);
      burstBase.current = null;
      setFresh(new Set());
      setDelta(null);
      return;
    }
    const gained = [...now].filter((id) => !prev.unlocked.has(id));
    const lost = [...prev.unlocked].some((id) => !now.has(id));
    if (gained.length === 0 && !lost) return;
    const at = performance.now();
    if (!burstBase.current || at - burstBase.current.at > 1500) burstBase.current = { iq: prev.iq, at };
    burstBase.current.at = at;
    setFresh((current) => new Set([...current].filter((id) => now.has(id)).concat(gained)));
    setDelta(iq - burstBase.current.iq);
    clearTimeout(burstTimer.current);
    burstTimer.current = setTimeout(() => {
      burstBase.current = null;
      setFresh(new Set());
      setDelta(null);
    }, 6000);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room.id, unlockedKey, intelligence === undefined]);

  const layoutKey = `${inputs.map((i) => i.id).join()}|${outputs.map((o) => `${o.id}${o.on}`).join()}|${skills.map((k) => `${k.id}${k.unlocked}${k.active}${k.missing.length}`).join()}|${[...fresh].join()}`;
  useLayoutEffect(() => {
    const el = grid.current;
    if (!el) return;
    const measure = () => {
      const box = el.getBoundingClientRect();
      const read = (col: string): number[] =>
        [...el.querySelectorAll<HTMLElement>(`[data-col="${col}"] > li[data-row]`)].map((li) => {
          const r = li.getBoundingClientRect();
          return Math.round(r.top - box.top + r.height / 2);
        });
      const next = { in: read("in"), skill: read("skill"), out: read("out"), h: Math.round(box.height) };
      setYs((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [layoutKey]);

  const present = useMemo(() => {
    const tokens = new Set<string>();
    for (const input of inputs) for (const token of inputTokens(input, methods)) tokens.add(token);
    for (const output of outputs) tokens.add(`out:${output.kind}`);
    if (edges.some((e) => e.a === room.id || e.b === room.id)) tokens.add("edge");
    if (peopleCount >= 2) tokens.add("people:2");
    return tokens;
  }, [inputs, outputs, methods, edges, room.id, peopleCount]);

  const needs = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const def of catalog ?? []) map.set(def.id, def.requires.flatMap((req) => req.anyOf));
    return map;
  }, [catalog]);

  const isHot = (kind: "in" | "skill" | "out", inputIndex: number, skillIndex: number, outputIndex: number): boolean => {
    if (!hover) return fresh.size <= 3 && fresh.has(skills[skillIndex]?.id ?? "");
    if (hover.col === "skill") return skills[skillIndex]?.id === hover.id;
    if (hover.col === "in") return kind !== "out" && inputs[inputIndex]?.id === hover.id;
    return kind !== "in" && outputs[outputIndex]?.id === hover.id;
  };

  const inLinks = inputs.flatMap((input, i) =>
    skills.flatMap((skill, j) => {
      const tokens = needs.get(skill.id) ?? [];
      if (!inputTokens(input, methods).some((token) => tokens.includes(token))) return [];
      return [{ from: i, to: j, live: skill.unlocked, hot: isHot("in", i, j, -1) }];
    }),
  );
  const outLinks = skills.flatMap((skill, j) =>
    outputs.flatMap((output, k) => {
      if (!(needs.get(skill.id) ?? []).includes(`out:${output.kind}`)) return [];
      return [{ from: j, to: k, live: skill.unlocked, hot: isHot("out", -1, j, k) }];
    }),
  );
  const hotInputs = new Set(inLinks.filter((l) => l.hot).map((l) => inputs[l.from].id));
  const hotSkills = new Set([...inLinks.filter((l) => l.hot).map((l) => skills[l.to].id), ...outLinks.filter((l) => l.hot).map((l) => skills[l.from].id)]);
  const hotOutputs = new Set(outLinks.filter((l) => l.hot).map((l) => outputs[l.to].id));

  const hasPresence = ["method:ble", "method:thermal", "method:motion", "method:csi"].some((token) => present.has(token));
  const have = (kind: string, list: { kind: string }[]): boolean => list.some((item) => item.kind === kind);
  const blocked = canEdit ? null : REPLAY_REASON;
  const myEdges: { edge: Edge; other: Room | undefined }[] = edges
    .filter((e) => e.a === room.id || e.b === room.id)
    .map((edge) => ({ edge, other: rooms.find((r) => r.id === (edge.a === room.id ? edge.b : edge.a)) }));
  const unconnected = rooms.filter((r) => r.id !== room.id && !myEdges.some((m) => m.other?.id === r.id));
  const unlockedCount = skills.filter((s) => s.unlocked).length;
  const sharedSource = inputs.length > 0 && inputs.every((i) => i.source.kind === inputs[0].source.kind && i.source.name === inputs[0].source.name) ? inputs[0].source : null;

  const addInput = (kind: string) => void run(() => engine.post("/home/inputs", { room: room.id, kind }));
  const addOutput = (kind: string) => void run(() => engine.post("/home/outputs", { room: room.id, kind }));

  return (
    <section className="flex min-h-0 min-w-0 flex-col rounded-panel border border-line bg-well" data-tour="home-anatomy" data-room={room.id}>
      <header className="flex items-center gap-5 px-4 pt-3 pb-3">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-title font-semibold text-ink">{room.name}</h2>
          <p className="truncate text-label text-ink-2">
            {floorLabel(room.floor)}, {unlockedCount} of {skills.length} skills
          </p>
        </div>
        <div className="w-[11rem] shrink-0" data-tour="home-calibration">
          <div className="flex items-baseline justify-between text-meta text-ink-2">
            <span>Calibration</span>
            <span className="readout text-ink">{Math.round((intelligence?.calibration ?? 0) * 100)}%</span>
          </div>
          <div className="mt-1 h-2 rounded-control bg-line" role="meter" aria-label="Calibration" aria-valuemin={0} aria-valuemax={1} aria-valuenow={intelligence?.calibration ?? 0}>
            <div className="h-full rounded-control bg-ink transition-[width] duration-500 ease-instrument" style={{ width: `${Math.min(1, intelligence?.calibration ?? 0) * 100}%` }} />
          </div>
          <p className="readout mt-1 text-meta text-ink-3">{intelligence?.observations ?? 0} observations</p>
        </div>
        <IqDial iq={iq} delta={delta} />
      </header>

      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 border-t border-line-soft px-4 py-2" data-tour="home-doors">
        <span className="text-meta text-ink-2">Connects to</span>
        {myEdges.length === 0 && <span className="text-meta text-ink-3">nothing yet</span>}
        {myEdges.map(({ edge, other }) => (
          <span key={edge.id} className="inline-flex h-6 items-center gap-1 rounded-tag border border-line-strong pr-0.5 pl-1.5 text-meta text-ink">
            {other?.name ?? edge.id}
            <span className="text-ink-3">{edge.via}</span>
            <button
              type="button"
              disabled={!canEdit}
              aria-label={`Remove the ${edge.via} to ${other?.name ?? "that room"}`}
              onClick={() => void run(() => engine.del(`/home/edges/${encodeURIComponent(edge.id)}`))}
              className="grid size-5 place-items-center rounded-control text-ink-3 hover:bg-hover hover:text-ink disabled:opacity-40"
            >
              <X className="size-3.5" />
            </button>
          </span>
        ))}
        <Popover>
          <PopoverTrigger asChild>
            <button type="button" disabled={!canEdit || unconnected.length === 0} className="inline-flex h-6 items-center gap-1 rounded-control border border-line-strong px-2 text-meta text-ink hover:bg-hover disabled:opacity-40" data-tour="home-connect">
              <Plus className="size-3.5" />
              Door
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-56 p-1">
            {unconnected.map((other) => (
              <button
                key={other.id}
                type="button"
                data-connect={other.id}
                onClick={() => void run(() => engine.post("/home/edges", { a: room.id, b: other.id, via: other.floor === room.floor ? "door" : "stairs" }))}
                className="flex h-9 w-full items-center justify-between rounded-tag px-3 text-label text-ink hover:bg-hover"
              >
                {other.name}
                <span className="text-meta text-ink-3">{other.floor === room.floor ? "door" : "stairs"}</span>
              </button>
            ))}
          </PopoverContent>
        </Popover>
        <span className="flex-1" />
        {sharedSource && (
          <SourceBadge source={sharedSource} size="tag" />
        )}
        <Popover>
          <PopoverTrigger asChild>
            <button type="button" disabled={!canEdit} className="inline-flex h-6 items-center gap-1 rounded-control px-2 text-meta text-ink-2 hover:bg-hover hover:text-ink disabled:opacity-40" data-tour="home-remove-room">
              <Trash2 className="size-3.5" />
              Remove
            </button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-72">
            <p className="text-label text-ink">Remove {room.name} with its doors, inputs and outputs?</p>
            <Button
              size="sm"
              variant="primary"
              className="mt-3"
              data-confirm-remove
              onClick={() =>
                void run(() => engine.del(`/home/rooms/${encodeURIComponent(room.id)}`)).then((ok) => {
                  if (ok) onRemoved();
                })
              }
            >
              Remove it
            </Button>
          </PopoverContent>
        </Popover>
      </div>

      <div className="grid grid-cols-[minmax(0,1.05fr)_1.75rem_minmax(0,1.45fr)_1.75rem_minmax(0,1fr)] items-center gap-y-2 border-t border-line-soft px-3 pt-2.5 pb-1.5">
        <div className="flex items-center gap-1.5 pl-2">
          <AddMenu label="Sensing" tour="home-add-sensing" candidates={SENSING.filter((c) => !have(c.kind, inputs))} catalog={catalog} present={present} disabled={blocked} next={!hasPresence} onAdd={addInput} />
          <AddMenu label="Input" tour="home-add-input" candidates={PLAIN_INPUTS.filter((c) => !have(c.kind, inputs))} catalog={catalog} present={present} disabled={blocked} onAdd={addInput} />
        </div>
        <span />
        <p className="flex items-baseline justify-between gap-2 pr-2 pl-2 text-label font-semibold text-ink">
          Skills this unlocks
          <span className="flex items-center gap-1.5 text-meta font-normal text-ink-2">
            <span className="size-2 rounded-[1px] bg-ink" aria-hidden />
            running now
          </span>
        </p>
        <span />
        <div className="pl-2">
          <AddMenu label="Output" tour="home-add-output" candidates={OUTPUTS.filter((c) => !have(c.kind, outputs))} catalog={catalog} present={present} disabled={blocked} next={hasPresence && outputs.length === 0} onAdd={addOutput} />
        </div>
      </div>

      <div className="scroll-quiet min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        <div ref={grid} className="grid grid-cols-[minmax(0,1.05fr)_1.75rem_minmax(0,1.45fr)_1.75rem_minmax(0,1fr)]">
          <ul data-tour="home-inputs" data-col="in">
            {inputs.length === 0 && (
              <li className="px-2 py-2 text-label text-ink-2">
                <span className="font-semibold text-ink">Start here.</span> This room senses nothing, so nothing in it reacts. Add a sensing method and watch which skills unlock.
              </li>
            )}
            {inputs.map((input) => {
              const Icon = INPUT_ICON[input.kind] ?? Gauge;
              const off = input.method !== undefined && methods?.[input.method] === false;
              return (
                <Row key={input.id} hot={hotInputs.has(input.id)} onHover={(on) => setHover(on ? { col: "in", id: input.id } : null)}>
                  <Icon className={cn("size-4 shrink-0", off ? "text-ink-3" : "text-ink")} aria-hidden />
                  <span className="min-w-0 flex-1 leading-tight">
                    <span className={cn("block text-label leading-tight", off ? "text-ink-3 line-through" : "text-ink")}>{input.label}</span>
                    <span className="readout block text-meta leading-tight text-ink-2">{off ? "method switched off" : formatValue(input)}</span>
                  </span>
                  {!sharedSource && <SourceBadge source={input.source} size="dot" />}
                  <button
                    type="button"
                    disabled={!canEdit}
                    aria-label={`Remove ${input.label}`}
                    data-remove-input={input.kind}
                    onClick={() => void run(() => engine.del(`/home/inputs/${encodeURIComponent(input.id)}`))}
                    className="grid size-6 shrink-0 place-items-center rounded-control text-ink-3 hover:bg-raised hover:text-ink disabled:opacity-30"
                  >
                    <X className="size-3.5" />
                  </button>
                </Row>
              );
            })}
          </ul>
          <Links from={ys.in} to={ys.skill} height={ys.h} links={inLinks} active={hover !== null || (fresh.size > 0 && fresh.size <= 3)} />
          <ul data-tour="home-skills" data-col="skill">
            {skills.map((skill) => (
              <Row key={skill.id} hot={hotSkills.has(skill.id)} fresh={fresh.has(skill.id)} onHover={(on) => setHover(on ? { col: "skill", id: skill.id } : null)}>
                <span
                  className={cn("grid size-6 shrink-0 place-items-center rounded-tag border", skill.unlocked ? "border-ink bg-ink text-ink-inverse" : "border-dashed border-line-strong text-ink-3")}
                  aria-hidden
                >
                  {skill.unlocked ? <Check className="size-4" strokeWidth={3} /> : <Lock className="size-3.5" />}
                </span>
                <span className="min-w-0 flex-1 leading-tight" data-skill={skill.id} data-unlocked={skill.unlocked} title={skill.description}>
                  <span className={cn("block text-label leading-tight", skill.unlocked ? "font-medium text-ink" : "text-ink-2")}>{skill.label}</span>
                  {(!skill.unlocked || fresh.has(skill.id)) && (
                    <span className={cn("block text-meta leading-tight", skill.unlocked ? "text-ink" : "text-ink-3")} title={skill.missing.join(", ")}>
                      {skill.unlocked ? "Just unlocked" : `Needs ${skill.missing.map(shortNeed).join(" + ")}`}
                    </span>
                  )}
                </span>
                {skill.active && skill.unlocked && <span className="size-2 shrink-0 rounded-[1px] bg-ink" role="img" aria-label="running now" />}
              </Row>
            ))}
          </ul>
          <Links from={ys.skill} to={ys.out} height={ys.h} links={outLinks} active={hover !== null || (fresh.size > 0 && fresh.size <= 3)} />
          <ul data-tour="home-outputs" data-col="out">
            {outputs.length === 0 && (
              <li className="px-2 py-2 text-label text-ink-2">
                {hasPresence ? <span className="font-semibold text-ink">Next: </span> : null}
                Nothing here for the home to switch. Add an output, such as a light.
              </li>
            )}
            {outputs.map((output) => {
              const Icon = OUTPUT_ICON[output.kind] ?? Zap;
              return (
                <Row key={output.id} hot={hotOutputs.has(output.id)} onHover={(on) => setHover(on ? { col: "out", id: output.id } : null)}>
                  <Icon className={cn("size-4 shrink-0", output.on ? "text-ink" : "text-ink-3")} strokeWidth={output.on ? 2.4 : 1.6} aria-hidden />
                  <span className="min-w-0 flex-1 leading-tight">
                    <span className="block text-label leading-tight text-ink">{output.label}</span>
                    <span className={cn("readout block text-meta leading-tight", output.on ? "text-ink" : "text-ink-3")}>
                      {formatOutput(output)}
                      {output.mode === "manual" ? ", manual" : ""}
                    </span>
                  </span>
                  <button
                    type="button"
                    disabled={!canEdit}
                    aria-label={`Remove ${output.label}`}
                    data-remove-output={output.kind}
                    onClick={() => void run(() => engine.del(`/home/outputs/${encodeURIComponent(output.id)}`))}
                    className="grid size-6 shrink-0 place-items-center rounded-control text-ink-3 hover:bg-raised hover:text-ink disabled:opacity-30"
                  >
                    <X className="size-3.5" />
                  </button>
                </Row>
              );
            })}
          </ul>
        </div>
      </div>
      {error && (
        <p role="alert" className="border-t border-line-soft px-4 py-2 text-meta text-crit">
          The engine refused: {error}
        </p>
      )}
    </section>
  );
}
