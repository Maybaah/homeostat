import type { PresenceCard, SensingMethod } from "@hackathon418/shared";
import { SENSING_METHODS } from "@hackathon418/shared";
import { Eye } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Switch } from "@/components/ui/switch";
import { engine, useBelief, useBeliefs, useConnection, useMethods, useModules, usePeople, useRooms } from "@/data";
import { METHOD_LABEL, personColor } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { Panel, PersonChip, SourceBadge } from "@/primitives";
import { MiniPlan } from "./MiniPlan";
import { REPLAY_REASON, useSenses, useSupports } from "./state";

const SHORT_LABEL: Record<SensingMethod, string> = { ble: "Bluetooth", thermal: "Thermal", motion: "Motion", csi: "Wi-Fi CSI", nilm: "Power", audio: "Sound" };

function Cells({ probs, columns, color, tall, dim }: { probs?: Record<string, number>; columns: { id: string }[]; color: string; tall?: boolean; dim?: boolean }) {
  return (
    <>
      {columns.map((column) => {
        const p = Math.min(1, Math.max(0, probs?.[column.id] ?? 0));
        return (
          <span key={column.id} className={cn("rounded-[2px] border border-line-soft", tall ? "h-6" : "h-5", dim && "opacity-40")}>
            <span className="block size-full rounded-[1px]" style={{ background: color, opacity: probs ? Math.max(p, p > 0.005 ? 0.06 : 0) : 0 }} />
          </span>
        );
      })}
    </>
  );
}

function PosteriorMatrix({ person }: { person: string }) {
  const rooms = useRooms();
  const people = usePeople();
  const belief = useBelief(person);
  const methods = useMethods();
  const canToggle = useSupports("PATCH", "/presence/methods");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<SensingMethod | null>(null);
  const viewMethod = useSenses((s) => s.viewMethod);
  const setViewMethod = useSenses((s) => s.setViewMethod);
  const who = people.find((p) => p.id === person);
  const color = who ? personColor(who) : "var(--chart-neutral)";
  const columns = useMemo(() => [...rooms.map((r) => ({ id: r.id, short: r.name.slice(0, 3), name: r.name })), { id: "away", short: "Out", name: "Away from home" }], [rooms]);
  const template = { gridTemplateColumns: `minmax(0,1fr) repeat(${columns.length}, minmax(0,1.6rem))` };

  const toggle = async (method: SensingMethod, on: boolean) => {
    setPending(method);
    setError(null);
    try {
      await engine.patch("/presence/methods", { methods: { [method]: on } });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The engine did not accept that.");
    } finally {
      setPending(null);
    }
  };

  const describe = (probs?: Record<string, number>) => {
    if (!probs) return "no device reports for this method";
    const top = columns.reduce((best, c) => ((probs[c.id] ?? 0) > (probs[best.id] ?? 0) ? c : best), columns[0]);
    return top ? `${top.name} ${(probs[top.id] ?? 0).toFixed(2)}` : "";
  };

  return (
    <div data-tour="senses-posteriors" className="flex flex-col gap-1">
      <div className="grid items-end gap-x-0.5" style={template}>
        <span className={cn("truncate text-meta", viewMethod ? "font-semibold text-ink" : "text-ink-3")}>
          {viewMethod ? `plan shows ${SHORT_LABEL[viewMethod]}` : "belief by room"}
        </span>
        {columns.map((column) => (
          <span
            key={column.id}
            title={column.id === belief?.truthRoom ? `${column.name}: where ${who?.name ?? "they"} actually is (twin)` : column.name}
            className={cn("flex flex-col items-center gap-0.5 text-meta leading-none", column.id === belief?.room ? "font-semibold text-ink" : "text-ink-3")}
          >
            <span className={cn("size-2.5 rounded-full", column.id === belief?.truthRoom && "border-2 border-[var(--chart-truth)]")} />
            {column.short}
          </span>
        ))}
      </div>
      <div
        className={cn("grid items-center gap-x-0.5 border-b border-line pb-1.5", viewMethod && "cursor-pointer")}
        style={template}
        title={viewMethod ? "Show the fused belief on the plan again" : `Fused: ${describe(belief?.probs)}`}
        onClick={() => setViewMethod(null)}
      >
        <span className="flex min-w-0 items-center gap-1.5 text-label font-semibold text-ink">
          <span className="truncate">Fused</span>
          {!viewMethod && <Eye className="size-3.5 shrink-0 text-ink-3" aria-label="shown on the plan" />}
        </span>
        <Cells probs={belief?.probs} columns={columns} color={color} tall />
      </div>
      {SENSING_METHODS.map((method) => {
        const posterior = belief?.perMethod[method];
        const on = methods?.[method] ?? posterior?.enabled ?? false;
        return (
          <div
            key={method}
            data-method-row={method}
            data-viewing={viewMethod === method || undefined}
            className={cn(
              "pressable -mx-1 grid cursor-pointer items-center gap-x-0.5 rounded-tag px-1 hover:bg-hover active:scale-100",
              viewMethod === method && "bg-hover outline-1 outline-line-strong",
            )}
            style={template}
            title={`${METHOD_LABEL[method]}: ${describe(posterior?.probs)}${posterior ? `, weight ${posterior.weight}` : ""}. Click to ${viewMethod === method ? "return to the fused belief" : "see only this method on the plan"}.`}
            onClick={() => setViewMethod(viewMethod === method ? null : method)}
          >
            <span className="flex min-w-0 items-center gap-2" onClick={(event) => event.stopPropagation()}>
              <Switch
                checked={on}
                disabled={!canToggle || pending === method || !methods}
                onCheckedChange={(next) => void toggle(method, next)}
                aria-label={`${METHOD_LABEL[method]} ${on ? "on" : "off"}`}
                title={canToggle ? undefined : REPLAY_REASON}
                data-tour={`senses-method-${method}`}
                className="scale-90"
              />
              <button
                type="button"
                aria-pressed={viewMethod === method}
                aria-label={`${METHOD_LABEL[method]}: ${viewMethod === method ? "viewing on the plan, press to return to fused" : "show only this method on the plan"}`}
                onClick={() => setViewMethod(viewMethod === method ? null : method)}
                className={cn("flex min-w-0 items-center gap-1 rounded-tag text-label", on ? "text-ink" : "text-ink-3 line-through", viewMethod === method && "font-semibold")}
              >
                <span className="truncate">{SHORT_LABEL[method]}</span>
                {viewMethod === method && <Eye className="size-3.5 shrink-0" aria-hidden />}
              </button>
            </span>
            <Cells probs={posterior?.probs} columns={columns} color={color} dim={!on} />
          </div>
        );
      })}
      <p className="flex flex-wrap items-center gap-x-3 pt-0.5 text-meta text-ink-3">
        <span className="inline-flex items-center gap-1.5">
          <span className="flex overflow-hidden rounded-[2px] border border-line-soft">
            {[0.15, 0.5, 1].map((opacity) => (
              <span key={opacity} className="h-2.5 w-2.5" style={{ background: color, opacity }} />
            ))}
          </span>
          more probable
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-full border-2 border-[var(--chart-truth)]" />
          actual room (twin)
        </span>
      </p>
      {error && <p className="text-meta text-crit">{error}</p>}
    </div>
  );
}

function AccuracyTable() {
  const { kind, status } = useConnection();
  const [card, setCard] = useState<Partial<PresenceCard> | null>(null);

  useEffect(() => {
    if (kind === null || status !== "open" || !engine.supports("GET", "/presence/card")) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () =>
      engine
        .get<Partial<PresenceCard>>("/presence/card")
        .then((next) => {
          if (!alive) return;
          setCard(next);
          if (!next.table?.length) timer = setTimeout(load, 20000);
        })
        .catch(() => {
          if (alive) timer = setTimeout(load, 20000);
        });
    void load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [kind, status]);

  const rows = useMemo(() => {
    const table = card?.table ?? [];
    if (table.length === 0) return [];
    const largest = Math.max(...table.map((r) => r.size));
    const hybrid = table.find((r) => /hybrid|default/i.test(r.methods)) ?? table.filter((r) => r.size === largest).sort((a, b) => b.accuracy - a.accuracy)[0];
    const singles = table.filter((r) => r.size === 1 && r !== hybrid).sort((a, b) => b.accuracy - a.accuracy);
    return [{ ...hybrid, hybrid: true }, ...singles.map((r) => ({ ...r, hybrid: false }))];
  }, [card]);
  const largest = Math.max(0, ...(card?.table ?? []).map((r) => r.size));

  return (
    <div data-tour="senses-accuracy" className="flex flex-col gap-1.5 border-t border-line pt-2">
      <div className="flex items-center gap-2">
        <h3 className="min-w-0 flex-1 truncate text-label font-semibold text-ink">Measured accuracy, room correct</h3>
        {card?.source && <SourceBadge source={{ kind: card.source.kind as "synthetic", name: card.source.name, note: card.source.note }} size="dot" />}
      </div>
      {rows.length === 0 ? (
        <p className="text-meta text-ink-2">
          {kind === "replay" ? "The recording has no evaluation card." : "Not measured yet. The presence evaluation writes this table; it appears here when the card exists."}
        </p>
      ) : (
        <div className="grid grid-cols-[max-content_minmax(0,1fr)_max-content] items-center gap-x-2 gap-y-1">
          {rows.map((row) => (
            <div key={row.methods} className="contents">
              <span className={cn("truncate text-meta", row.hybrid ? "font-semibold text-ink" : "text-ink-2")}>
                {row.hybrid ? (row.size === largest ? `All ${row.size} fused` : `Fused (${row.size} methods)`) : `${SHORT_LABEL[row.methods as SensingMethod] ?? row.methods} alone`}
              </span>
              <span className="h-2 rounded-[2px] bg-line-soft">
                <span className={cn("block h-full rounded-[2px]", row.hybrid ? "bg-ink" : "bg-ink-3")} style={{ width: `${Math.round(row.accuracy * 100)}%` }} />
              </span>
              <span className={cn("readout text-meta", row.hybrid ? "text-ink" : "text-ink-2")}>{row.accuracy.toFixed(2)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function FusionPanel() {
  const people = usePeople();
  const beliefs = useBeliefs();
  const rooms = useRooms();
  const modules = useModules();
  const person = useSenses((s) => s.person);
  const setPerson = useSenses((s) => s.setPerson);
  const viewMethod = useSenses((s) => s.viewMethod);
  const [moveError, setMoveError] = useState<string | null>(null);
  const fusion = modules.find((m) => m.id === "presence.fusion") ?? modules.find((m) => m.area === "presence");

  useEffect(() => {
    if (people.length > 0 && !people.some((p) => p.id === person)) setPerson(people[0].id);
  }, [people, person, setPerson]);

  const roomName = (id?: string) => (id === "away" ? "Away" : id === "unknown" || !id ? "Unknown" : (rooms.find((r) => r.id === id)?.name ?? id));

  return (
    <aside className="scroll-quiet flex min-h-0 flex-col gap-3 overflow-y-auto">
      <section aria-label="Who is where" className="flex h-52 shrink-0 gap-3 rounded-panel border border-line bg-well p-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <h2 className="text-title font-semibold text-ink">Who is where</h2>
          <div data-tour="senses-people" className="flex min-h-0 flex-1 flex-col justify-center gap-0.5" role="radiogroup" aria-label="Person whose belief is shown">
            {people.map((p) => {
              const belief = beliefs[p.id];
              const selected = p.id === person;
              return (
                <button
                  key={p.id}
                  role="radio"
                  aria-checked={selected}
                  onClick={() => setPerson(p.id)}
                  className={cn("flex min-w-0 items-center border-l-2 py-1 pl-2 text-left transition-colors duration-100 hover:bg-hover", selected ? "border-ink" : "border-transparent")}
                >
                  <PersonChip
                    person={p}
                    size="md"
                    detail={
                      <span className="readout">
                        <span className="font-sans">{roomName(belief?.room)}</span> {belief?.probs[belief.room] !== undefined ? belief.probs[belief.room].toFixed(2) : ""}
                      </span>
                    }
                  />
                </button>
              );
            })}
          </div>
          <p data-plan-note className={cn("truncate text-meta", moveError ? "text-crit" : viewMethod ? "text-ink" : "text-ink-3")}>
            {moveError ?? (viewMethod ? `Viewing ${SHORT_LABEL[viewMethod]} alone` : "Drag someone into a room")}
          </p>
        </div>
        <div data-tour="senses-plan" className="min-h-0 shrink-0">
          <MiniPlan person={person} onError={setMoveError} />
        </div>
      </section>
      <Panel title="Fusion" source={fusion?.source} className="min-h-0 flex-1" bodyClassName="flex flex-col gap-3">
        <div data-tour="senses-fusion" className="flex flex-col gap-3">
          {person ? <PosteriorMatrix person={person} /> : <p className="text-label text-ink-2">Waiting for the engine.</p>}
          <AccuracyTable />
        </div>
      </Panel>
    </aside>
  );
}
