import type { Room } from "@hackathon418/shared";
import { useMemo, useRef, useState, type PointerEvent } from "react";
import { engine, useBeliefs, useInputs, usePeople, useRooms, useTruth } from "@/data";
import { personColor } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { PersonChip } from "@/primitives";
import { REPLAY_REASON, useSenses, useSupports } from "./state";

const PLAN_REM = 10;
const MAX_WIDTH_REM = 12.5;

function Disc({ person, truth }: { person: { id: string; name: string; color?: string }; truth?: boolean }) {
  const color = personColor(person);
  return (
    <span
      aria-label={`${person.name}${truth ? " (actual)" : ""}`}
      className={cn("grid size-5 place-items-center rounded-full text-meta leading-none font-semibold", truth ? "border-2 border-dashed text-ink" : "text-ink-inverse")}
      style={truth ? { borderColor: color } : { background: color }}
    >
      {person.name.slice(0, 1).toUpperCase()}
    </span>
  );
}

type Drag = { person: string; x: number; y: number };

export function MiniPlan({ person, onError }: { person: string | null; onError: (message: string | null) => void }) {
  const rooms = useRooms();
  const people = usePeople();
  const beliefs = useBeliefs();
  const truth = useTruth();
  const inputs = useInputs();
  const setPerson = useSenses((s) => s.setPerson);
  const setCsiRoom = useSenses((s) => s.setCsiRoom);
  const viewMethod = useSenses((s) => s.viewMethod);
  const canMove = useSupports("POST", "/twin/move");
  const [drag, setDrag] = useState<Drag | null>(null);
  const origin = useRef<{ x: number; y: number } | null>(null);

  const floors = useMemo(() => {
    const byFloor = new Map<number, Room[]>();
    for (const room of rooms) byFloor.set(room.floor, [...(byFloor.get(room.floor) ?? []), room]);
    return [...byFloor.entries()].sort((a, b) => a[0] - b[0]);
  }, [rooms]);
  const width = Math.max(1, ...rooms.map((r) => r.plan.x + r.plan.w));
  const height = Math.max(1, ...rooms.map((r) => r.plan.y + r.plan.h));
  const naturalWidth = ((PLAN_REM * width) / height) * floors.length + 0.75 * Math.max(0, floors.length - 1);
  const planHeight = PLAN_REM * Math.min(1, MAX_WIDTH_REM / naturalWidth);
  const selected = people.find((p) => p.id === person);
  const belief = person ? beliefs[person] : undefined;
  const probs = viewMethod ? belief?.perMethod[viewMethod]?.probs : belief?.probs;

  const move = async (who: string, room: string) => {
    if (!canMove) return;
    onError(null);
    try {
      await engine.post("/twin/move", { person: who, room });
      if (inputs.some((input) => input.kind === "csi" && input.room === room)) setCsiRoom(room);
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : "The engine did not accept the move.");
    }
  };

  const handlers = (who: string) => ({
    onPointerDown: (event: PointerEvent<HTMLElement>) => {
      event.stopPropagation();
      setPerson(who);
      if (!canMove) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      origin.current = { x: event.clientX, y: event.clientY };
    },
    onPointerMove: (event: PointerEvent<HTMLElement>) => {
      if (!origin.current) return;
      if (drag || Math.hypot(event.clientX - origin.current.x, event.clientY - origin.current.y) > 5) setDrag({ person: who, x: event.clientX, y: event.clientY });
    },
    onPointerUp: (event: PointerEvent<HTMLElement>) => {
      origin.current = null;
      if (!drag) return;
      setDrag(null);
      const target = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>("[data-drop-room]");
      if (target?.dataset.dropRoom) void move(who, target.dataset.dropRoom);
    },
    onPointerCancel: () => {
      origin.current = null;
      setDrag(null);
    },
    onClick: (event: { stopPropagation: () => void }) => event.stopPropagation(),
  });

  const dragged = drag ? people.find((p) => p.id === drag.person) : undefined;

  return (
    <div className="flex gap-3" data-view-method={viewMethod ?? "fused"} title={canMove ? undefined : REPLAY_REASON}>
      {floors.map(([floor, floorRooms]) => (
        <div key={floor} className="flex flex-col gap-1">
          <div className="relative" style={{ height: `${planHeight}rem`, width: `${(planHeight * width) / height}rem` }}>
            {floorRooms.map((room) => {
              const p = probs?.[room.id] ?? 0;
              const narrow = room.plan.w / room.plan.h < 0.45;
              const believed = people.filter((x) => beliefs[x.id]?.room === room.id);
              const ghosts = people.filter((x) => truth[x.id]?.room === room.id && beliefs[x.id]?.room !== room.id);
              return (
                <button
                  key={room.id}
                  data-drop-room={room.id}
                  disabled={!canMove || !selected}
                  onClick={() => selected && void move(selected.id, room.id)}
                  aria-label={selected ? `Move ${selected.name} to ${room.name}` : room.name}
                  className={cn(
                    "absolute overflow-hidden border border-line-strong text-left transition-colors duration-[480ms] ease-instrument disabled:cursor-default",
                    canMove && "hover:border-ink",
                  )}
                  style={{
                    left: `${(room.plan.x / width) * 100}%`,
                    top: `${(room.plan.y / height) * 100}%`,
                    width: `${(room.plan.w / width) * 100}%`,
                    height: `${(room.plan.h / height) * 100}%`,
                    background: selected ? `color-mix(in srgb, ${personColor(selected)} ${Math.round(p * 55)}%, transparent)` : undefined,
                  }}
                >
                  <span className={cn("absolute top-0.5 left-1 text-meta leading-tight text-ink-2", narrow && "[writing-mode:vertical-rl]")}>{room.name.split(" ")[0]}</span>
                  <span className={cn("absolute right-0.5 bottom-0.5 flex gap-0.5", narrow ? "flex-col" : "flex-wrap justify-end")}>
                    {believed.map((x) => (
                      <span key={x.id} {...handlers(x.id)} className={cn("touch-none rounded-full", canMove && "cursor-grab", x.id === person && "outline-2 outline-offset-1 outline-ink", drag?.person === x.id && "opacity-30")}>
                        <Disc person={x} />
                      </span>
                    ))}
                    {ghosts.map((x) => (
                      <Disc key={x.id} person={x} truth />
                    ))}
                  </span>
                </button>
              );
            })}
          </div>
          <span className="text-meta text-ink-3">{floor === 0 ? "Ground floor" : floor === 1 ? "First floor" : `Floor ${floor}`}</span>
        </div>
      ))}
      {dragged && drag && (
        <span className="pointer-events-none fixed z-50 -translate-x-1/2 -translate-y-1/2" style={{ left: drag.x, top: drag.y }}>
          <PersonChip person={dragged} size="md" showName={false} />
        </span>
      )}
    </div>
  );
}
