import type { CreateRoomRequest, DataSource, Room, RoomKind } from "@hackathon418/shared";
import { Plus } from "lucide-react";
import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from "react";
import { ViewFrame } from "@/app/ViewFrame";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { engine, useBeliefs, useEngine, useInputs, useModules, usePeople, useRooms, useTruth } from "@/data";
import { personColor } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { EmptyState, PersonChip, SourceBadge } from "@/primitives";
import { REPLAY_REASON, useEngineAction, useSupports } from "./engineAction";
import { Home3DBoundary, initialHomeMode, rememberHomeMode, webglAvailable, type HomeMode } from "./homeMode";
import { HouseCanvas } from "./HouseCanvas";
import { RoomAnatomy } from "./RoomAnatomy";
import { WhyPanel } from "./WhyPanel";

const FALLBACK_SOURCE: DataSource = { kind: "synthetic", name: "digital twin", note: "Sensor readings are simulated from the twin's ground truth" };
const KINDS: { id: RoomKind; label: string }[] = [
  { id: "other", label: "Spare room" },
  { id: "bedroom", label: "Bedroom" },
  { id: "study", label: "Study" },
  { id: "bathroom", label: "Bathroom" },
  { id: "living", label: "Living room" },
  { id: "kitchen", label: "Kitchen" },
];
const House3D = lazy(() => import("./three/House3D"));
const FIELD = "h-10 w-full rounded-control border border-line-strong bg-transparent px-4 text-label text-ink placeholder:text-ink-3";

function placeBeside(rooms: Room[], neighbour: Room): CreateRoomRequest["plan"] {
  const floor = rooms.filter((r) => r.floor === neighbour.floor);
  const x = Math.max(...floor.map((r) => r.plan.x + r.plan.w));
  const w = 2.6;
  const h = Math.min(3, Math.max(2, neighbour.plan.h));
  let y = neighbour.plan.y;
  for (let guard = 0; guard < 8; guard += 1) {
    const clash = floor.find((r) => r.plan.x < x + w && r.plan.x + r.plan.w > x && r.plan.y < y + h && r.plan.y + r.plan.h > y);
    if (!clash) break;
    y = clash.plan.y + clash.plan.h;
  }
  return { x, y, w, h };
}

function AddRoom({ rooms, disabled, onAdded }: { rooms: Room[]; disabled: boolean; onAdded: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("Conservatory");
  const [kind, setKind] = useState<RoomKind>("other");
  const [neighbour, setNeighbour] = useState("");
  const { run, busy, error } = useEngineAction();
  const next = rooms.find((r) => r.id === neighbour) ?? rooms.find((r) => r.kind === "kitchen") ?? rooms[0];
  const trigger = (
    <Button disabled={disabled} data-tour="home-add-room">
      <Plus />
      Add room
    </Button>
  );
  if (disabled) {
    return (
      <Tooltip content={REPLAY_REASON}>
        <span tabIndex={0}>{trigger}</span>
      </Tooltip>
    );
  }
  const submit = () => {
    if (!next || !name.trim()) return;
    void run(async () => {
      const room = await engine.post<Room>("/home/rooms", {
        name: name.trim(),
        kind,
        floor: next.floor,
        plan: placeBeside(rooms, next),
        connectTo: [next.id],
      } satisfies CreateRoomRequest);
      onAdded(room.id);
      setOpen(false);
    });
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent align="end" className="w-[22rem]">
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label className="flex flex-col gap-1 text-meta text-ink-2">
            Name
            <input className={FIELD} value={name} onChange={(e) => setName(e.target.value)} maxLength={24} data-tour="home-add-room-name" />
          </label>
          <label className="flex flex-col gap-1 text-meta text-ink-2">
            Kind
            <Select value={kind} onValueChange={(v) => setKind(v as RoomKind)}>
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {KINDS.map((k) => (
                  <SelectItem key={k.id} value={k.id}>
                    {k.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-meta text-ink-2">
            Door to
            <Select value={next?.id ?? ""} onValueChange={setNeighbour}>
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {rooms.map((r) => (
                  <SelectItem key={r.id} value={r.id}>
                    {r.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>
          <p className="text-meta text-ink-3">It starts bare: no inputs, no outputs, IQ 0.</p>
          {error && (
            <p role="alert" className="text-meta text-crit">
              The engine refused: {error}
            </p>
          )}
          <Button type="submit" variant="primary" disabled={busy || !name.trim()} data-tour="home-add-room-submit">
            Add {name.trim() || "room"}
          </Button>
        </form>
      </PopoverContent>
    </Popover>
  );
}

function LegendMark({ kind }: { kind: "belief" | "truth" | "heading" }) {
  return (
    <svg viewBox="0 0 28 16" className="h-4 w-7 shrink-0" aria-hidden>
      {kind === "belief" && <circle cx="14" cy="8" r="6.5" fill="var(--ink-2)" />}
      {kind === "truth" && <circle cx="14" cy="8" r="5.5" fill="none" stroke="var(--ink-2)" strokeWidth="2" strokeDasharray="3 2.5" />}
      {kind === "heading" && <path d="M2 8H20M16 4l5 4-5 4" fill="none" stroke="var(--ink-2)" strokeWidth="2" strokeDasharray="5 3" />}
    </svg>
  );
}

export function HomeView() {
  const rooms = useRooms();
  const people = usePeople();
  const beliefs = useBeliefs();
  const truth = useTruth();
  const inputs = useInputs();
  const modules = useModules();
  const preset = useEngine((s) => s.home?.preset ?? null);
  const canMove = useSupports("POST", "/twin/move");
  const canEdit = useSupports("POST", "/home/reset");
  const { run, error } = useEngineAction();
  const [mode, setMode] = useState<HomeMode>(initialHomeMode);
  const [shown, setShown] = useState<HomeMode>(mode);
  const [roomId, setRoomId] = useState<string | null>(null);
  const [personId, setPersonId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const room = rooms.find((r) => r.id === roomId) ?? rooms.find((r) => r.kind === "living") ?? rooms[0];
  const roomName = useCallback((id: string) => (id === "away" ? "out of the house" : (rooms.find((r) => r.id === id)?.name ?? id)), [rooms]);
  const source = useMemo(() => modules.find((m) => m.id === "presence.fusion")?.source ?? modules.find((m) => m.area === "presence")?.source ?? FALLBACK_SOURCE, [modules]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 9000);
    return () => clearTimeout(timer);
  }, [notice]);

  const move = useCallback(
    (person: string, target: string) => {
      const who = people.find((p) => p.id === person)?.name ?? person;
      void run(() => engine.post("/twin/move", { person, room: target })).then((ok) => {
        if (ok) setNotice(`${who} is now ${target === "away" ? "out of the house" : `in the ${roomName(target).toLowerCase()}`} in the twin. Watch the belief catch up.`);
      });
    },
    [people, roomName, run],
  );

  const chooseMode = useCallback((next: HomeMode) => {
    rememberHomeMode(next);
    setMode(next);
    setShown((current) => (current === "3d" && next !== "3d" ? current : next));
  }, []);
  const fallBack = useCallback((reason: string) => {
    setMode("plan");
    setShown("plan");
    setNotice(reason);
  }, []);
  useEffect(() => {
    if (shown !== "3d" || mode === "3d") return;
    const timer = setTimeout(() => setShown(mode), 1400);
    return () => clearTimeout(timer);
  }, [mode, shown]);

  const selectPerson = useCallback((id: string) => setPersonId((current) => (current === id ? null : id)), []);
  const sensing = inputs.some((i) => i.method === "ble" || i.method === "thermal" || i.method === "motion" || i.method === "csi");
  const selected = people.find((p) => p.id === personId);
  const mistaken = people.find((p) => truth[p.id] && beliefs[p.id] && beliefs[p.id].room !== "unknown" && truth[p.id].room !== beliefs[p.id].room);
  const hint = error
    ? `The engine refused: ${error}`
    : (notice ??
      (!sensing
        ? "No sensors: nobody is located and nothing reacts. Add a sensing method to a room."
        : mistaken
          ? `The home has ${mistaken.name} ${beliefs[mistaken.id].room === "away" ? "out of the house" : `in the ${roomName(beliefs[mistaken.id].room).toLowerCase()}`}, the twin says ${truth[mistaken.id].room === "away" ? "out of the house" : `the ${roomName(truth[mistaken.id].room).toLowerCase()}`}.`
          : canMove
            ? shown === "3d"
              ? "Drag a person into a room. Drag the house to turn it, double-click a room to fly to it."
              : "Drag a person into a room. Pick a person to see where the home thinks they are."
            : "A recording is playing. Start the engine to drag people between rooms."));

  if (rooms.length === 0 || !room) {
    return (
      <ViewFrame view="home">
        <EmptyState title="Waiting for the house" body="The floor plan appears as soon as the engine or the bundled recording sends its first snapshot." />
      </ViewFrame>
    );
  }

  return (
    <ViewFrame
      view="home"
      className={cn("grid gap-3", shown === "3d" ? "grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)] 2xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]" : "grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]")}
      actions={
        <>
          <ToggleGroup type="single" value={mode} onValueChange={(v) => v && chooseMode(v as HomeMode)} aria-label="Show the house as" data-tour="home-morph">
            <ToggleGroupItem value="plan">Plan</ToggleGroupItem>
            <ToggleGroupItem value="graph">Graph</ToggleGroupItem>
            <ToggleGroupItem value="3d" disabled={!webglAvailable()} title={webglAvailable() ? undefined : "This browser has no WebGL, so the 3D house is unavailable"} data-tour="home-mode-3d">
              3D
            </ToggleGroupItem>
          </ToggleGroup>
          <Tooltip content={canEdit ? "Bare: rooms and doors only. Equipped: every sensor and output." : REPLAY_REASON}>
            <span>
              <ToggleGroup
                type="single"
                value={preset === "bare" ? "bare" : preset === "uk-terrace" ? "uk-terrace" : ""}
                onValueChange={(v) => v && void run(() => engine.post("/home/reset", { preset: v }))}
                disabled={!canEdit}
                aria-label="Preset"
                data-tour="home-presets"
              >
                <ToggleGroupItem value="bare">Bare</ToggleGroupItem>
                <ToggleGroupItem value="uk-terrace">Equipped</ToggleGroupItem>
              </ToggleGroup>
            </span>
          </Tooltip>
          <AddRoom rooms={rooms} disabled={!canEdit} onAdded={setRoomId} />
        </>
      }
    >
      <section className="flex min-h-0 min-w-0 flex-col rounded-panel border border-line bg-well">
        <header className="flex min-h-8 items-center gap-3 px-4 pt-3 pb-1">
          <h2 className="shrink-0 text-title font-semibold text-ink">Who is where</h2>
          <span className="flex-1" />
          <span className="flex min-w-0 items-center gap-x-2.5 overflow-hidden text-meta whitespace-nowrap text-ink-2">
            <span className="flex items-center gap-1">
              <LegendMark kind="belief" />
              believed
            </span>
            <span className="flex items-center gap-1">
              <LegendMark kind="truth" />
              actual
            </span>
            <span className="flex items-center gap-1">
              <LegendMark kind="heading" />
              heading
            </span>
            <span className="flex items-center gap-1.5">
              <span className="size-3 rounded-[2px] border border-line-strong" style={{ background: selected ? personColor(selected) : shown === "3d" ? "#ffe8c6" : "var(--ink)", opacity: selected ? 0.7 : shown === "3d" ? 1 : 0.35 }} />
              {selected ? `chance of ${selected.name}` : "light"}
            </span>
          </span>
          <SourceBadge source={source} size="tag" className="max-2xl:hidden" />
          <SourceBadge source={source} size="dot" className="2xl:hidden" />
        </header>
        <div className="min-h-0 flex-1" data-tour={shown === "3d" ? "home-3d" : undefined}>
          {shown === "3d" ? (
            <Home3DBoundary onError={fallBack}>
              <Suspense fallback={<p className="grid h-full place-items-center text-label text-ink-3">Building the 3D house</p>}>
                <House3D
                  selectedRoom={room.id}
                  selectedPerson={personId}
                  canMove={canMove}
                  leaving={mode !== "3d"}
                  onLeft={() => setShown(mode)}
                  onSelectRoom={setRoomId}
                  onSelectPerson={selectPerson}
                  onMove={move}
                  onUnavailable={fallBack}
                />
              </Suspense>
            </Home3DBoundary>
          ) : (
            <HouseCanvas graph={shown === "graph"} selectedRoom={room.id} selectedPerson={personId} canMove={canMove} onSelectRoom={setRoomId} onSelectPerson={selectPerson} onMove={move} />
          )}
        </div>
        <footer className="flex items-center gap-x-2 border-t border-line-soft px-3 py-2" data-tour="home-people">
          {people.map((person) => {
            const belief = beliefs[person.id];
            const actual = truth[person.id]?.room;
            const located = belief && belief.room !== "unknown";
            const prob = located ? (belief.probs[belief.room] ?? 0) : 0;
            const wrong = actual !== undefined && (!located || actual !== belief.room);
            const on = personId === person.id;
            return (
              <button
                key={person.id}
                type="button"
                aria-pressed={on}
                onClick={() => selectPerson(person.id)}
                data-person-button={person.id}
                title={wrong ? `${person.name} is actually ${actual === "away" ? "out of the house" : `in the ${roomName(actual).toLowerCase()}`}` : undefined}
                className={cn("flex min-w-0 flex-1 items-center gap-2 rounded-control border py-1 pr-3 pl-1 text-left hover:bg-hover", on ? "border-ink bg-raised" : "border-line-strong")}
              >
                <PersonChip person={person} showName={false} />
                <span className="min-w-0 flex-1 leading-tight">
                  <span className="block text-label font-medium text-ink">{person.name}</span>
                  <span className="readout block text-meta whitespace-nowrap text-ink-2">{located ? `${roomName(belief.room)} ${Math.round(prob * 100)}%` : "not located"}</span>
                </span>
                {wrong && <LegendMark kind="truth" />}
              </button>
            );
          })}
        </footer>
        <p className={cn("truncate border-t border-line-soft px-4 py-1.5 text-label", error ? "text-crit" : notice ? "text-ink" : "text-ink-2")} role="status" data-tour="home-hint">
          {hint}
        </p>
      </section>

      <div className="grid min-h-0 min-w-0 grid-rows-[minmax(0,1fr)_auto] gap-3">
        <RoomAnatomy room={room} onRemoved={() => setRoomId(null)} />
        <WhyPanel room={room} />
      </div>
    </ViewFrame>
  );
}
