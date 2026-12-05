import type { ComfortDecisionDetail, ComfortDimension, Person, PersonComfort, Room } from "@hackathon418/shared";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { personColor, personDash } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { PersonChip, SourceBadge } from "@/primitives";
import { DIMENSIONS, formatDelta, formatTarget, useTweenMap } from "./comfortData";

export type Stage = { room: string; dimension: ComfortDimension };
export type Ghost = { person: string; room: string; dimension: ComfortDimension; idealBefore: number; idealAfter: number } | null;

const RANGE: Record<ComfortDimension, [number, number]> = { temperature: [14, 28], light: [0, 100], volume: [0, 100] };

function niceStep(span: number, count: number): number {
  const raw = span / count;
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const unit = raw / pow;
  return (unit < 1.5 ? 1 : unit < 3.5 ? 2 : unit < 7.5 ? 5 : 10) * pow;
}

function Chart({ decision, people, ghost }: { decision: ComfortDecisionDetail; people: Person[]; ghost: Ghost }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0, rem: 16 });
  const [hover, setHover] = useState<number | null>(null);
  const [whatIf, setWhatIf] = useState<number | null>(null);
  const dragging = useRef(false);
  useEffect(() => setWhatIf(null), [decision.room, decision.dimension]);
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const measure = () => {
      const r = el.getBoundingClientRect();
      setSize({ w: r.width, h: r.height, rem: parseFloat(getComputedStyle(document.documentElement).fontSize) || 16 });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const stakes = decision.perPerson;
  const unit = decision.unit;
  const targets = useMemo(() => {
    const map: Record<string, number> = { __target: decision.target };
    for (const s of stakes) map[s.person] = s.ideal;
    return map;
  }, [decision.target, stakes]);
  const shown = useTweenMap(targets);

  const [lo, hi] = useMemo(() => {
    const [min, max] = RANGE[decision.dimension];
    const grid = decision.curves?.grid;
    let a = grid && grid.length > 1 ? grid[0] : Math.min(...stakes.map((s) => s.ideal - 2.5 * s.tolerance));
    let b = grid && grid.length > 1 ? grid[grid.length - 1] : Math.max(...stakes.map((s) => s.ideal + 2.5 * s.tolerance));
    const reach = [decision.target, ...(decision.measured != null ? [decision.measured] : []), ...stakes.map((s) => s.ideal - (s.contextShift?.delta ?? 0))];
    a = Math.max(min, Math.min(a, ...reach.map((v) => v - (max - min) * 0.04)));
    b = Math.min(max, Math.max(b, ...reach.map((v) => v + (max - min) * 0.04)));
    return b - a < 1e-6 ? [a, a + 1] : [a, b];
  }, [decision.dimension, decision.curves, decision.target, decision.measured, stakes]);

  const { w, h, rem } = size;
  const m = { l: 3 * rem, r: 1.25 * rem, t: 2.6 * rem, b: 5.2 * rem };
  const pw = Math.max(10, w - m.l - m.r);
  const ph = Math.max(10, h - m.t - m.b);
  const cost = (s: PersonComfort, x: number, ideal = shown[s.person] ?? s.ideal): number => (s.weight * Math.abs(x - ideal)) / Math.max(1e-6, s.tolerance);
  const edgeMax = Math.max(1, ...stakes.flatMap((s) => [cost(s, lo, s.ideal), cost(s, hi, s.ideal)]));
  const yMax = Math.min(4, Math.max(1.5, Math.ceil(Math.min(edgeMax, 4) * 2) / 2));
  const X = (v: number): number => m.l + ((v - lo) / (hi - lo)) * pw;
  const Y = (v: number): number => m.t + ph - (Math.min(v, yMax * 1.5) / yMax) * ph;
  const target = shown.__target ?? decision.target;
  const worst = Math.max(0, ...stakes.map((s) => cost(s, target)));
  const xStep = niceStep(hi - lo, 5);
  const xTicks: number[] = [];
  for (let v = Math.ceil(lo / xStep) * xStep; v <= hi + 1e-9; v += xStep) xTicks.push(Number(v.toFixed(6)));
  const yTicks = yMax <= 2 ? [0, 0.5, 1, 1.5, 2].filter((v) => v <= yMax) : [0, 1, 2, 3, 4].filter((v) => v <= yMax);
  const byId = (id: string): Person => people.find((p) => p.id === id) ?? { id, name: id, color: "", carries: [], clothing: { label: "", clo: 0 }, prefs: { latent: [], summary: { tempC: 0, light: 0, volume: 0 }, confidence: 0, updates: [] } };
  const ghostStake = ghost && ghost.room === decision.room && ghost.dimension === decision.dimension ? stakes.find((s) => s.person === ghost.person) : undefined;
  const path = (s: PersonComfort, ideal: number): string => `M${X(lo)} ${Y(cost(s, lo, ideal))}L${X(ideal)} ${Y(0)}L${X(hi)} ${Y(cost(s, hi, ideal))}`;
  const chipR = 0.72 * rem;
  const targetLeft = X(target) > m.l + pw * 0.62;
  const valueAt = (e: { clientX: number; currentTarget: Element }): number | null => {
    const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
    return x >= m.l && x <= m.l + pw ? lo + ((x - m.l) / pw) * (hi - lo) : null;
  };
  const probe = hover ?? whatIf;

  return (
    <div
      ref={wrap}
      className="relative h-full min-h-0 w-full select-none"
      data-tour="people-curves"
      onPointerMove={(e) => {
        const value = valueAt(e);
        if (dragging.current) setWhatIf(Math.min(hi, Math.max(lo, value ?? (e.clientX < e.currentTarget.getBoundingClientRect().left + m.l ? lo : hi))));
        setHover(dragging.current ? null : value);
      }}
      onPointerDown={(e) => {
        const value = valueAt(e);
        if (value === null || e.button !== 0 || (e.target as Element).closest("button")) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        dragging.current = true;
        setHover(null);
        setWhatIf(value);
      }}
      onPointerUp={(e) => {
        dragging.current = false;
        if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
      }}
      onPointerLeave={() => !dragging.current && setHover(null)}
      style={{ cursor: "ew-resize", touchAction: "none" }}
    >
      {w > 20 && h > 20 && (
        <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="block" role="img" aria-label={`Dissatisfaction of each person against the ${decision.dimension} target`}>
          <defs>
            <clipPath id="conflict-plot">
              <rect x={m.l} y={m.t - 2} width={pw} height={ph + 4} />
            </clipPath>
          </defs>
          {yTicks.map((v) => (
            <g key={v}>
              <line x1={m.l} x2={m.l + pw} y1={Y(v)} y2={Y(v)} stroke={v === 0 ? "var(--line-strong)" : "var(--chart-grid)"} strokeWidth={1} />
              <text x={m.l - 0.5 * rem} y={Y(v)} textAnchor="end" dominantBaseline="central" className="readout text-meta" fill="var(--chart-axis)">
                {v}
              </text>
            </g>
          ))}
          <text x={m.l} y={m.t - 1.5 * rem} className="text-meta" fill="var(--chart-axis)">
            dissatisfaction, in tolerances
          </text>
          {xTicks.map((v) => (
            <text key={v} x={X(v)} y={m.t + ph + 1.15 * rem} textAnchor="middle" className="readout text-meta" fill="var(--chart-axis)">
              {unit === "%" ? `${v}%` : `${v}°`}
            </text>
          ))}

          <g clipPath="url(#conflict-plot)">
            {ghostStake && ghost && <path d={path(ghostStake, ghost.idealBefore)} fill="none" stroke="var(--ink-3)" strokeWidth={1.5} strokeDasharray="3 4" data-ghost-curve />}
            {stakes.map((s) => (
              <path
                key={s.person}
                data-curve={s.person}
                d={path(s, shown[s.person] ?? s.ideal)}
                fill="none"
                stroke={personColor(byId(s.person))}
                strokeWidth={2.5}
                strokeLinejoin="round"
                strokeDasharray={personDash(s.person).join(" ") || undefined}
              />
            ))}
            {stakes.length > 1 && <line x1={m.l} x2={X(target)} y1={Y(worst)} y2={Y(worst)} stroke="var(--ink-2)" strokeWidth={1} strokeDasharray="2 4" />}
          </g>

          <line x1={X(target)} x2={X(target)} y1={m.t - 0.4 * rem} y2={m.t + ph} stroke="var(--ink)" strokeWidth={2} data-target-line />
          <text
            x={X(target) + (targetLeft ? -0.5 : 0.5) * rem}
            y={m.t - 0.1 * rem}
            textAnchor={targetLeft ? "end" : "start"}
            dominantBaseline="hanging"
            className="readout text-label font-semibold"
            fill="var(--ink)"
            stroke="var(--well)"
            strokeWidth={5}
            paintOrder="stroke"
          >
            {`target ${formatTarget(target, unit)}`}
          </text>
          {stakes.map((s) => (
            <circle key={s.person} cx={X(target)} cy={Y(Math.min(cost(s, target), yMax))} r={5} fill={personColor(byId(s.person))} stroke="var(--well)" strokeWidth={2} />
          ))}

          {decision.measured != null && decision.measured >= lo && decision.measured <= hi && (
            <g transform={`translate(${X(decision.measured)} ${Y(0)})`} data-measured>
              <path d="M0 -7L7 0L0 7L-7 0Z" fill="var(--well)" stroke="var(--chart-truth)" strokeWidth={2} />
              <text y={-0.95 * rem} textAnchor="middle" className="readout text-meta" fill="var(--ink)" stroke="var(--well)" strokeWidth={5} paintOrder="stroke">
                {`now ${formatTarget(decision.measured, unit)}`}
              </text>
            </g>
          )}

          {stakes.map((s) => {
            const person = byId(s.person);
            const ideal = shown[s.person] ?? s.ideal;
            const base = s.contextShift && Math.abs(s.contextShift.delta) >= 0.05 ? s.ideal - s.contextShift.delta : null;
            const cy = m.t + ph + 2.75 * rem;
            return (
              <g key={s.person} data-ideal={s.person}>
                {ghost && ghostStake?.person === s.person && Math.abs(ghost.idealAfter - ghost.idealBefore) > 1e-3 && ghost.idealBefore >= lo && ghost.idealBefore <= hi && (
                  <g data-ghost-ideal>
                    <line x1={X(ghost.idealBefore)} x2={X(ideal)} y1={cy} y2={cy} stroke="var(--ink-3)" strokeWidth={1.5} strokeDasharray="3 4" />
                    <circle cx={X(ghost.idealBefore)} cy={cy} r={chipR} fill="var(--well)" stroke="var(--ink-3)" strokeWidth={1.5} strokeDasharray="3 4" />
                  </g>
                )}
                {base !== null && base >= lo && base <= hi && (
                  <>
                    <line x1={X(base)} x2={X(ideal)} y1={cy} y2={cy} stroke={personColor(person)} strokeWidth={2} />
                    <circle cx={X(base)} cy={cy} r={chipR * 0.55} fill="var(--well)" stroke={personColor(person)} strokeWidth={2} />
                  </>
                )}
                <line x1={X(ideal)} x2={X(ideal)} y1={Y(0)} y2={cy - chipR} stroke={personColor(person)} strokeWidth={1.5} />
                <circle cx={X(ideal)} cy={cy} r={chipR} fill={personColor(person)} stroke="var(--well)" strokeWidth={2} />
                <text x={X(ideal)} y={cy} textAnchor="middle" dominantBaseline="central" className="text-meta font-semibold" fill="var(--ink-inverse)">
                  {person.name.slice(0, 1).toUpperCase()}
                </text>
              </g>
            );
          })}
          {stakes.some((st) => st.contextShift && Math.abs(st.contextShift.delta) >= 0.05) && (
            <text x={m.l + pw} y={h - 0.35 * rem} textAnchor="end" className="text-meta" fill="var(--chart-axis)">
              ring = usual ideal, disc = ideal in today's context
            </text>
          )}
          {hover !== null && <line x1={X(hover)} x2={X(hover)} y1={m.t} y2={m.t + ph} stroke="var(--ink-3)" strokeWidth={1} />}
          {whatIf !== null && (
            <g data-what-if>
              <line x1={X(whatIf)} x2={X(whatIf)} y1={m.t - 0.5 * rem} y2={m.t + ph} stroke="var(--ink)" strokeWidth={1.5} strokeDasharray="5 4" />
              <path d={`M${X(whatIf)} ${m.t - 1.3 * rem}l${0.42 * rem} ${0.5 * rem}l${-0.42 * rem} ${0.5 * rem}l${-0.42 * rem} ${-0.5 * rem}z`} fill="var(--well)" stroke="var(--ink)" strokeWidth={1.5} />
              {stakes.map((st) => (
                <circle key={st.person} cx={X(whatIf)} cy={Y(cost(st, whatIf, st.ideal))} r={0.26 * rem} fill="var(--well)" stroke={personColor(byId(st.person))} strokeWidth={2} />
              ))}
            </g>
          )}
        </svg>
      )}
      {probe !== null && (
        <div
          className="pointer-events-none absolute z-10 rounded-panel border border-line-strong bg-raised px-3 py-2 text-meta text-ink shadow-float"
          style={{ top: m.t + (hover === null ? 2.4 : 0.4) * rem, left: X(probe) > w * 0.6 ? undefined : X(probe) + 12, right: X(probe) > w * 0.6 ? w - X(probe) + 12 : undefined }}
          data-what-if-readout
        >
          <p className="readout font-semibold">{hover === null ? "what if" : "at"} {formatTarget(probe, unit)}</p>
          {stakes.map((s) => {
            const delta = cost(s, probe, s.ideal) - cost(s, decision.target, s.ideal);
            return (
              <p key={s.person} className="flex items-center gap-2">
                <span className="size-2 rounded-full" style={{ background: personColor(byId(s.person)) }} />
                {byId(s.person).name}
                <span className="readout ml-auto pl-3">{cost(s, probe, s.ideal).toFixed(2)}</span>
                {hover === null && <span className="readout w-12 text-right text-ink-3">{delta >= 0 ? "+" : "−"}{Math.abs(delta).toFixed(2)}</span>}
              </p>
            );
          })}
          {hover === null && <p className="mt-1 text-ink-3">A preview. Nothing in the home changes.</p>}
        </div>
      )}
      {whatIf !== null ? (
        <button
          type="button"
          onClick={() => setWhatIf(null)}
          className="absolute top-0 right-0 inline-flex h-8 items-center gap-1.5 rounded-control border border-line-strong bg-well px-3 text-meta font-medium text-ink hover:bg-hover"
          style={{ cursor: "pointer" }}
        >
          Clear the what-if
        </button>
      ) : (
        w > 20 && stakes.length > 0 && <p className="pointer-events-none absolute top-0 right-0 flex h-8 items-center text-meta text-ink-3">Drag across the chart to try another target</p>
      )}
    </div>
  );
}

function Ledger({ decision, people }: { decision: ComfortDecisionDetail; people: Person[] }) {
  const rows = people
    .map((person) => ({ person, entry: decision.ledger?.[person.id], stake: decision.perPerson.find((s) => s.person === person.id) }))
    .filter((row) => row.entry || row.stake);
  const scale = Math.max(0.2, ...rows.map((row) => Math.abs(row.entry?.balance ?? 0)));
  return (
    <div data-tour="people-ledger">
      <div className="flex items-baseline justify-between">
        <h3 className="text-label font-semibold text-ink">Fairness ledger</h3>
        <p className="text-meta text-ink-3">got their way | gave way</p>
      </div>
      <ul className="mt-1">
        {rows.map(({ person, entry, stake }) => {
          const balance = entry?.balance ?? 0;
          const share = Math.min(1, Math.abs(balance) / scale) * 50;
          const weight = stake?.weight ?? entry?.weight;
          return (
            <li key={person.id} className={cn("flex h-8 items-center gap-2 border-t border-line-soft", !stake && "opacity-60")} title={stake ? undefined : `${person.name} is not in this room`}>
              <PersonChip person={person} size="sm" className="w-[4.6rem] shrink-0" />
              <div className="relative h-2.5 min-w-0 flex-1 rounded-[2px] bg-line-soft">
                <div className="absolute inset-y-0 rounded-[2px]" style={{ background: personColor(person), left: balance >= 0 ? "50%" : `${50 - share}%`, width: `${Math.max(1, share)}%` }} />
                <div className="absolute -inset-y-1 left-1/2 w-px bg-ink-3" />
              </div>
              <span className="readout shrink-0 text-right text-meta whitespace-nowrap text-ink">{weight !== undefined ? `weight ${weight.toFixed(2)}` : ""}</span>
            </li>
          );
        })}
      </ul>
      {!decision.ledger && <p className="mt-1 text-meta text-ink-3">The ledger appears when the live engine reports it.</p>}
    </div>
  );
}

export function ConflictStage({
  decision,
  people,
  rooms,
  stage,
  ghost,
  scenarioBlocked,
  onStage,
  onScenario,
}: {
  decision: ComfortDecisionDetail | undefined;
  people: Person[];
  rooms: Room[];
  stage: Stage;
  ghost: Ghost;
  scenarioBlocked: string | null;
  onStage: (stage: Stage) => void;
  onScenario: (scenario: "hoodie-day" | "light-conflict") => void;
}) {
  const room = rooms.find((r) => r.id === stage.room);
  const noun = DIMENSIONS.find((d) => d.id === stage.dimension)?.noun ?? stage.dimension;
  const stakes = decision?.perPerson ?? [];
  const name = (id: string): string => people.find((p) => p.id === id)?.name ?? id;
  const explanation = decision ? people.reduce((text, p) => text.replace(new RegExp(`\\b${p.id}\\b`, "g"), p.name), decision.explanation) : "";
  const shifts = stakes.filter((s) => s.contextShift && Math.abs(s.contextShift.delta) >= 0.05);

  return (
    <section className="flex min-h-0 min-w-0 flex-col rounded-panel border border-line bg-well" data-tour="people-conflict" data-room={stage.room} data-dimension={stage.dimension} data-method={decision?.method ?? "none"}>
      <header className="flex flex-wrap items-center gap-x-2.5 gap-y-2 px-4 pt-3 pb-2">
        <h2 className="shrink-0 text-title font-semibold text-ink">The compromise</h2>
        <Select value={stage.room} onValueChange={(value) => onStage({ ...stage, room: value })}>
          <SelectTrigger className="h-9 min-w-[9rem]" aria-label="Room" data-tour="people-room">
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
        <ToggleGroup type="single" value={stage.dimension} onValueChange={(value) => value && onStage({ ...stage, dimension: value as ComfortDimension })} aria-label="Dimension" className="h-9" data-tour="people-dimension">
          {DIMENSIONS.map((d) => (
            <ToggleGroupItem key={d.id} value={d.id}>
              {d.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <span className="flex-1" />
        <span className="flex items-center gap-2" data-tour="people-scenarios" title={scenarioBlocked ?? "Sets the twin to a scripted evening"}>
          <span className="hidden text-meta text-ink-2 2xl:inline">Set the scene</span>
          <Button size="sm" disabled={scenarioBlocked !== null} onClick={() => onScenario("hoodie-day")} data-scenario="hoodie-day">
            Hoodie day
          </Button>
          <Button size="sm" disabled={scenarioBlocked !== null} onClick={() => onScenario("light-conflict")} data-scenario="light-conflict">
            Light conflict
          </Button>
        </span>
      </header>

      {!decision || stakes.length === 0 ? (
        <div className="flex min-h-0 flex-1 flex-col items-start justify-center gap-2 px-6 pb-6">
          <p className="text-title font-semibold text-ink">Nobody is believed to be in the {room?.name.toLowerCase() ?? "room"}</p>
          <p className="max-w-[60ch] text-body text-ink-2">
            {decision ? `With the room empty the ${noun} goes to its setback, ${formatTarget(decision.target, decision.unit)}. ` : ""}
            Pick a room with people in it, drag someone there on the Home view, or set the scene with one of the two buttons above.
          </p>
          {decision?.source && <SourceBadge source={decision.source} size="full" />}
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-4 px-4 pb-3">
          <Chart decision={decision} people={people} ghost={ghost} />
          <div className="scroll-quiet flex min-h-0 flex-col gap-3 overflow-y-auto pr-1">
            <div className="flex items-end justify-between gap-3">
              <div>
                <p className="text-meta text-ink-2">
                  {decision.method === "compromise" ? "Fair target" : "Target"} for the {room?.name.toLowerCase() ?? stage.room}
                </p>
                <p className="readout text-readout-lg text-ink" data-target={decision.target}>
                  {formatTarget(decision.target, decision.unit)}
                </p>
              </div>
              {decision.source && <SourceBadge source={decision.source} size="tag" className="mb-1.5" />}
            </div>
            <p className="text-label text-ink" data-tour="people-explanation">
              {explanation}
            </p>
            <Ledger decision={decision} people={people} />
            {shifts.length > 0 && (
              <div data-tour="people-context-shift">
                <h3 className="text-label font-semibold text-ink">Context shift today</h3>
                <ul className="mt-1">
                  {shifts.map((s) => (
                    <li key={s.person} className="flex items-baseline gap-2 border-t border-line-soft py-1" data-shift={s.person}>
                      <span className="size-2.5 shrink-0 translate-y-px rounded-full" style={{ background: personColor(people.find((p) => p.id === s.person) ?? s.person) }} />
                      <span className="min-w-0 flex-1 text-meta text-ink-2">
                        <span className="readout font-semibold text-ink">
                          {name(s.person)} {formatDelta(s.contextShift!.delta, decision.unit)}
                        </span>{" "}
                        {s.contextShift!.reason.replace(/, through the comfort model$/, "")}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
