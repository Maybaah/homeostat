import type { CsiBreathing, CsiWindow } from "@hackathon418/shared";
import { Wifi } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { engine, useBeliefs, useConnection, useCsiWindow, useInputs, useModules, usePeople, useRooms } from "@/data";
import { cn } from "@/lib/utils";
import { PersonChip, SourceBadge, Sparkline } from "@/primitives";
import { CsiHeatmap } from "./CsiHeatmap";
import { Lane, Meaning, ModelChip, Stage } from "./Lane";
import { Skeleton } from "./Skeleton";
import { pretty, useSenses } from "./state";

function Breathing({ breathing }: { breathing?: CsiBreathing }) {
  if (!breathing) return <p className="truncate text-meta text-ink-3">Breathing: needs a still person</p>;
  return (
    <div data-tour="senses-breathing" className="flex items-center gap-2">
      <span className="shrink-0 text-meta text-ink-2">Breathing</span>
      <Sparkline values={breathing.trace} color="var(--radio)" label="Breathing trace" className="h-6 min-w-0 flex-1" />
      <span className="readout shrink-0 text-label text-ink">
        {breathing.bpm.toFixed(0)}
        <span className="font-sans text-meta text-ink-3"> bpm</span>
      </span>
      <SourceBadge source={breathing.source} size="dot" />
    </div>
  );
}

function Bar({ label, value, strong, title }: { label: string; value: number; strong?: boolean; title?: string }) {
  return (
    <div className="contents" title={title}>
      <span className={cn("truncate text-label", strong ? "font-semibold text-ink" : "text-ink-2")}>{label}</span>
      <span className="h-2.5 rounded-[2px] bg-line-soft">
        <span className="block h-full rounded-r-[3px] rounded-l-[1px] bg-radio transition-[width] duration-200 ease-instrument" style={{ width: `${Math.max(1, value * 100)}%`, opacity: strong ? 1 : 0.55 }} />
      </span>
      <span className={cn("readout text-label", strong ? "text-ink" : "text-ink-3")}>{value.toFixed(2)}</span>
    </div>
  );
}

function Inference({ win }: { win: CsiWindow }) {
  const { activity, presence, pose, breathing, sources } = win.inference;
  const items = useMemo(
    () =>
      Object.entries(activity.probs)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 3)
        .map(([id]) => ({ id, label: pretty(id) })),
    [activity.probs],
  );
  return (
    <div className={cn("grid h-full min-h-0 gap-3", pose ? "grid-cols-[minmax(0,1fr)_5.5rem]" : "grid-cols-1")}>
      <div className="flex min-h-0 min-w-0 flex-col justify-between gap-1.5">
        <div className="grid grid-cols-[max-content_minmax(0,1fr)_max-content] items-center gap-x-2 gap-y-1">
          {items.map((item) => (
            <Bar key={item.id} label={item.label} value={activity.probs[item.id] ?? 0} strong={item.id === activity.label} />
          ))}
          <span className="col-span-3 border-t border-line-soft" />
          <Bar label="Presence" value={presence.prob} strong title={sources?.presence ? `Presence: ${sources.presence.name}` : undefined} />
        </div>
        <Breathing breathing={breathing} />
      </div>
      {pose && (
        <div data-tour="senses-skeleton" className="flex min-h-0 flex-col gap-1">
          <div className="relative min-h-0 flex-1">
            <Skeleton pose={pose} className="h-full" />
            <SourceBadge source={{ ...pose.source, note: pose.source.note ?? pose.label }} size="dot" className="absolute top-1 right-1 bg-well" />
          </div>
          <span className="truncate text-meta text-ink-2">{pose.kind === "prior" ? "Pose prior" : "Pose from CSI"}</span>
        </div>
      )}
    </div>
  );
}

export function WifiLane() {
  const rooms = useRooms();
  const inputs = useInputs();
  const people = usePeople();
  const beliefs = useBeliefs();
  const modules = useModules();
  const { status } = useConnection();
  const csiRoom = useSenses((s) => s.csiRoom);
  const setCsiRoom = useSenses((s) => s.setCsiRoom);
  const person = useSenses((s) => s.person);

  const csiRooms = useMemo(() => rooms.filter((room) => inputs.some((input) => input.kind === "csi" && input.room === room.id)), [rooms, inputs]);
  const active = csiRooms.find((room) => room.id === csiRoom) ?? null;

  const believedRoom = person ? beliefs[person]?.room : undefined;
  const followed = useRef<string | undefined>(undefined);

  useEffect(() => {
    if (csiRooms.length === 0) return;
    const key = `${person}:${believedRoom}`;
    if (believedRoom && followed.current !== key) {
      followed.current = key;
      if (csiRooms.some((room) => room.id === believedRoom)) {
        setCsiRoom(believedRoom);
        return;
      }
    }
    if (active) return;
    const occupied = csiRooms.find((room) => Object.values(beliefs).some((belief) => belief.room === room.id));
    setCsiRoom((occupied ?? csiRooms[0]).id);
  }, [active, csiRooms, person, believedRoom, beliefs, setCsiRoom]);

  useEffect(() => {
    if (active && status === "open") engine.focusRoom(active.id);
  }, [active, status]);

  const win = useCsiWindow(active?.id);
  const module = win ? modules.find((m) => m.id === win.inference.model) : modules.find((m) => m.area === "csi" && m.kind === "model");
  const here = people.filter((p) => beliefs[p.id]?.room === active?.id);
  const truthPerson = win?.truth?.person ? people.find((p) => p.id === win.truth?.person) : undefined;

  return (
    <Lane
      domain="radio"
      icon={Wifi}
      name="Wi-Fi"
      tour="senses-wifi"
      control={
        <div className="flex flex-col items-start gap-1" role="radiogroup" aria-label="Room whose Wi-Fi link is shown">
          {csiRooms.map((room) => (
            <button
              key={room.id}
              role="radio"
              aria-checked={room.id === active?.id}
              onClick={() => setCsiRoom(room.id)}
              className={cn(
                "h-7 max-w-full truncate rounded-control border px-2.5 text-meta transition-colors duration-100",
                room.id === active?.id ? "border-ink font-semibold text-ink" : "border-line-strong text-ink-2 hover:bg-hover hover:text-ink",
              )}
            >
              {room.name.split(" ")[0]}
            </button>
          ))}
        </div>
      }
      raw={
        <Stage tour="senses-csi" caption={win ? `Link ${win.link}` : "Channel state amplitude"} source={win ? (win.inference.sources?.amplitude ?? win.source) : undefined}>
          {csiRooms.length === 0 ? (
            <p className="grid h-full place-items-center rounded-[3px] border border-dashed border-line px-3 text-center text-label text-ink-2">
              No room has a Wi-Fi CSI link. Add one on the Home view.
            </p>
          ) : (
            <CsiHeatmap key={active?.id} window={win} />
          )}
        </Stage>
      }
      model={
        <Stage caption={win ? "Ran on this window" : undefined}>
          <ModelChip module={module} fallbackName={win?.inference.model} latencyMs={win?.inference.latencyMs} tour="senses-csi-model" />
        </Stage>
      }
      inference={
        <Stage caption={win ? "Activity" : undefined} source={win ? (win.inference.sources?.activity ?? module?.source) : undefined}>
          {win ? <Inference win={win} /> : <p className="text-label text-ink-2">Nothing inferred yet.</p>}
        </Stage>
      }
      meaning={
        <Meaning
          tour="senses-wifi-meaning"
          detail={
            win?.truth && (
              <span className="flex flex-wrap items-center gap-1.5">
                Actual (twin):
                {truthPerson && <PersonChip person={truthPerson} variant="truth" size="sm" />}
                <span>{win.truth.activity ? pretty(win.truth.activity).toLowerCase() : "nobody"}</span>
              </span>
            )
          }
        >
          {!win || !active ? (
            <span className="text-ink-2">Waiting for a signal.</span>
          ) : win.inference.presence.occupied ? (
            <span className="flex flex-col gap-1.5">
              <span className="flex flex-wrap gap-x-3 gap-y-1">
                {here.length > 0 ? here.map((p) => <PersonChip key={p.id} person={p} size="sm" />) : <span>Someone</span>}
              </span>
              <span>
                {active.name} · {pretty(win.inference.activity.label).toLowerCase()}
              </span>
            </span>
          ) : (
            <span>{active.name} is empty</span>
          )}
        </Meaning>
      }
    />
  );
}
