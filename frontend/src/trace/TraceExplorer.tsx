import type { TraceEvent, TraceStage } from "@hackathon418/shared";
import { ArrowUpToLine, Pause, Play, Search, Waypoints, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { usePeople, useRooms } from "@/data";
import { STAGE_LABEL, STAGES } from "@/design/tokens";
import { formatClock, formatCount, formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { PersonChip, SourceBadge, StageMark } from "@/primitives";
import { getTraceEvent, useTraceBuffer } from "./buffer";
import { prefersReducedMotion } from "@/app/settings";
import { CausalChain } from "./CausalChain";
import { dataFacts } from "./chain";

export type TraceExplorerProps = {
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onOpenModule?: (moduleId: string) => void;
  className?: string;
};

type Filters = { stages: Set<TraceStage>; module: string; room: string; person: string; text: string };

const EMPTY: Filters = { stages: new Set(), module: "", room: "", person: "", text: "" };
const ROW_REM = 2.625;
const OVERSCAN = 6;

function matches(event: TraceEvent, filters: Filters, needle: string): boolean {
  if (filters.stages.size > 0 && !filters.stages.has(event.stage)) return false;
  if (filters.module && event.module !== filters.module) return false;
  if (filters.room && event.room !== filters.room) return false;
  if (filters.person && event.person !== filters.person) return false;
  if (needle) {
    const hay = `${event.title} ${event.detail ?? ""} ${event.module} ${event.room ?? ""} ${event.person ?? ""} ${event.id}`.toLowerCase();
    if (!hay.includes(needle)) return false;
  }
  return true;
}

function Pick({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={cn(
        "h-8 min-w-0 flex-1 rounded-control border border-line-strong bg-well px-3 text-meta hover:bg-hover",
        value ? "text-ink" : "text-ink-2",
      )}
    >
      <option value="">{label}</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

function Inspector({
  event,
  isRoot,
  onRoot,
  onOpenModule,
}: {
  event: TraceEvent;
  isRoot: boolean;
  onRoot: () => void;
  onOpenModule?: (moduleId: string) => void;
}) {
  const facts = useMemo(() => dataFacts(event.data, 18), [event.data]);
  return (
    <section data-tour="trace-inspector" className="scroll-quiet flex min-h-0 min-w-0 flex-col gap-2 overflow-y-auto rounded-panel border border-line bg-well px-4 py-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-meta text-ink-3">
            <StageMark stage={event.stage} />
            <span className="readout">{formatClock(event.t)}</span>
            <span className="readout text-ink-2">{event.module}</span>
            {event.room && <span>{event.room}</span>}
            {event.person && <span>{event.person}</span>}
            {event.latencyMs !== undefined && <span className="readout text-ink-2">{formatLatency(event.latencyMs)}</span>}
            <span className="readout">{event.id}</span>
          </p>
          <p className="mt-1 text-body font-medium text-ink">{event.title}</p>
          {event.detail && <p className="text-label text-ink-2">{event.detail}</p>}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <SourceBadge source={event.source} size="full" className="max-w-64" />
          <div className="flex gap-1.5">
            {!isRoot && (
              <Button size="sm" onClick={onRoot}>
                Trace this step
              </Button>
            )}
            {onOpenModule && (
              <Button size="sm" onClick={() => onOpenModule(event.module)}>
                <Waypoints />
                Module
              </Button>
            )}
          </div>
        </div>
      </div>
      {facts.length > 0 && (
        <dl className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-x-4 gap-y-1">
          {facts.map((fact) => (
            <div key={fact.key} className="flex min-w-0 items-baseline justify-between gap-2 border-t border-line-soft py-0.5">
              <dt className="min-w-0 truncate text-meta text-ink-3">{fact.key}</dt>
              <dd className="readout shrink-0 text-meta text-ink">{fact.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

export function TraceExplorer({ selectedId, onSelect, onOpenModule, className }: TraceExplorerProps) {
  const live = useTraceBuffer();
  const rooms = useRooms();
  const people = usePeople();
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [frozen, setFrozen] = useState<{ events: TraceEvent[]; by: "pause" | "scroll" } | null>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewport, setViewport] = useState({ h: 0, row: 44 });
  const [fallbackId, setFallbackId] = useState<string | null>(null);
  const [inspectId, setInspectId] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const source = frozen?.events ?? live;
  const needle = filters.text.trim().toLowerCase();
  const rows = useMemo(() => {
    const out: TraceEvent[] = [];
    for (let i = source.length - 1; i >= 0; i -= 1) if (matches(source[i], filters, needle)) out.push(source[i]);
    return out;
  }, [source, filters, needle]);

  const options = useMemo(() => {
    const modules = new Set<string>();
    const roomIds = new Set<string>();
    const personIds = new Set<string>();
    for (const event of live) {
      modules.add(event.module);
      if (event.room) roomIds.add(event.room);
      if (event.person) personIds.add(event.person);
    }
    return { modules: [...modules].sort(), rooms: [...roomIds].sort(), people: [...personIds].sort() };
  }, [live]);
  const roomName = useCallback((id: string) => rooms.find((r) => r.id === id)?.name ?? id, [rooms]);
  const personOf = useCallback((id: string) => people.find((p) => p.id === id), [people]);

  useEffect(() => {
    if (selectedId || fallbackId || live.length === 0) return;
    for (let i = live.length - 1; i >= 0; i -= 1) {
      if (live[i].stage === "act" && (live[i].causes?.length ?? 0) > 0) {
        setFallbackId(live[i].id);
        return;
      }
    }
    setFallbackId(live[live.length - 1].id);
  }, [selectedId, fallbackId, live]);

  const rootId = selectedId ?? fallbackId;
  useEffect(() => setInspectId(null), [rootId]);
  const inspected = getTraceEvent(inspectId ?? rootId ?? "") ?? (rootId ? live.find((e) => e.id === rootId) : undefined);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const measure = (): void => {
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      setViewport({ h: el.clientHeight, row: Math.round(rem * ROW_REM) });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const liveRef = useRef(live);
  liveRef.current = live;
  const onScroll = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    setScrollTop(el.scrollTop);
    setFrozen((current) => {
      if (el.scrollTop > 4) return current ?? { events: liveRef.current, by: "scroll" };
      return current?.by === "scroll" ? null : current;
    });
  }, []);

  const pendingScroll = useRef<string | null>(selectedId);
  useEffect(() => {
    pendingScroll.current = selectedId;
  }, [selectedId]);
  useEffect(() => {
    const el = scroller.current;
    const id = pendingScroll.current;
    if (!el || !id) return;
    const index = rows.findIndex((event) => event.id === id);
    if (index < 0) return;
    pendingScroll.current = null;
    const top = index * viewport.row;
    if (top < el.scrollTop || top + viewport.row > el.scrollTop + el.clientHeight) {
      el.scrollTo({ top: Math.max(0, top - viewport.row), behavior: prefersReducedMotion() ? "auto" : "smooth" });
    }
  }, [selectedId, rows, viewport.row]);

  const pending = useMemo(() => {
    if (!frozen) return 0;
    const last = frozen.events[frozen.events.length - 1];
    if (!last) return live.length;
    const at = live.lastIndexOf(last);
    return at < 0 ? live.length : live.length - 1 - at;
  }, [frozen, live]);

  const resume = (): void => {
    setFrozen(null);
    if (scroller.current) scroller.current.scrollTop = 0;
  };

  const move = (delta: number): void => {
    if (rows.length === 0) return;
    const at = rows.findIndex((event) => event.id === rootId);
    const next = rows[Math.min(rows.length - 1, Math.max(0, (at < 0 ? 0 : at) + delta))];
    onSelect(next.id);
  };

  const first = Math.max(0, Math.floor(scrollTop / viewport.row) - OVERSCAN);
  const last = Math.min(rows.length, Math.ceil((scrollTop + viewport.h) / viewport.row) + OVERSCAN);
  const active = filters.stages.size > 0 || filters.module || filters.room || filters.person || needle;
  const toggleStage = (stage: TraceStage): void =>
    setFilters((f) => {
      const stages = new Set(f.stages);
      if (stages.has(stage)) stages.delete(stage);
      else stages.add(stage);
      return { ...f, stages };
    });

  return (
    <div data-tour="trace-explorer" className={cn("flex min-h-0 flex-col gap-3", className)}>
      <section className="flex min-h-0 min-w-0 flex-[1.3] flex-col rounded-panel border border-line bg-well">
        <header className="flex shrink-0 items-baseline gap-3 px-4 pt-3 pb-2">
          <h2 className="shrink-0 text-title font-semibold text-ink">Why it happened</h2>
          <p className="min-w-0 flex-1 truncate text-label text-ink-2">
            {rootId
              ? selectedId
                ? "Every step from the raw signal to this event, and what it led to."
                : "Showing the latest action. Select any event below."
              : "Select an event below."}
          </p>
        </header>
        <CausalChain
          fit
          traceId={rootId}
          selectedId={inspectId ?? rootId}
          onSelect={(event) => setInspectId(event.id)}
          className="min-h-0 flex-1 px-4 pb-3"
        />
      </section>

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] gap-3">
      <section className="flex min-h-0 min-w-0 flex-col rounded-panel border border-line bg-well">
        <div data-tour="trace-filters" className="flex shrink-0 flex-col gap-2 border-b border-line px-3 py-2">
          <div className="flex items-center gap-1.5" role="group" aria-label="Filter by stage">
            <h2 className="mr-1.5 text-title font-semibold text-ink">Trace</h2>
            {STAGES.map((stage) => {
              const on = filters.stages.has(stage);
              return (
                <button
                  key={stage}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggleStage(stage)}
                  className={cn(
                    "h-8 rounded-control border px-2.5 text-meta font-medium transition-colors duration-100",
                    on ? "border-ink bg-ink text-ink-inverse" : "border-line-strong text-ink-2 hover:bg-hover hover:text-ink",
                  )}
                >
                  {STAGE_LABEL[stage]}
                </button>
              );
            })}
            <span className="flex-1" />
            {frozen ? (
              <Button data-tour="trace-pause" size="sm" variant="primary" onClick={resume}>
                {frozen.by === "scroll" ? <ArrowUpToLine /> : <Play />}
                {pending > 0 ? `Resume, ${formatCount(pending)} new` : "Resume"}
              </Button>
            ) : (
              <Button data-tour="trace-pause" size="sm" onClick={() => setFrozen({ events: live, by: "pause" })}>
                <Pause />
                Pause
              </Button>
            )}
          </div>
          <div className="flex items-center gap-1.5">
            <Pick label="Any module" value={filters.module} onChange={(module) => setFilters((f) => ({ ...f, module }))} options={options.modules.map((m) => ({ value: m, label: m }))} />
            <Pick label="Any room" value={filters.room} onChange={(room) => setFilters((f) => ({ ...f, room }))} options={options.rooms.map((r) => ({ value: r, label: roomName(r) }))} />
            <Pick label="Anyone" value={filters.person} onChange={(person) => setFilters((f) => ({ ...f, person }))} options={options.people.map((p) => ({ value: p, label: personOf(p)?.name ?? p }))} />
            <label className="flex h-8 min-w-0 flex-[1.2] items-center gap-2 rounded-control border border-line-strong px-3 focus-within:border-ink">
              <Search className="size-3.5 shrink-0 text-ink-3" aria-hidden />
              <input
                type="search"
                aria-label="Search the trace"
                placeholder="Search"
                value={filters.text}
                onChange={(e) => setFilters((f) => ({ ...f, text: e.target.value }))}
                className="min-w-0 flex-1 bg-transparent text-meta text-ink outline-none placeholder:text-ink-3"
              />
            </label>
            {active && (
              <Button size="icon-sm" variant="quiet" aria-label="Clear filters" onClick={() => setFilters(EMPTY)}>
                <X />
              </Button>
            )}
            <p data-tour="trace-count" className="readout shrink-0 pl-1 text-meta whitespace-nowrap text-ink-3">
              {formatCount(rows.length)}
              <span className="font-sans"> of {formatCount(source.length)}{frozen ? ", held" : ", live"}</span>
            </p>
          </div>
        </div>

        <div
          ref={scroller}
          data-tour="trace-list"
          role="listbox"
          aria-label="Trace events, newest first"
          tabIndex={0}
          onScroll={onScroll}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              move(1);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              move(-1);
            }
          }}
          className="scroll-quiet relative min-h-0 flex-1 overflow-y-auto"
        >
          {rows.length === 0 ? (
            <p className="px-4 py-4 text-label text-ink-3">
              {source.length === 0 ? "Waiting for the first event from the home." : "No event matches these filters."}
            </p>
          ) : (
            <div style={{ height: rows.length * viewport.row }}>
              {rows.slice(first, last).map((event, i) => {
                const selected = event.id === rootId;
                const person = event.person ? personOf(event.person) : undefined;
                return (
                  <button
                    key={event.id}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    data-trace-id={event.id}
                    onClick={() => onSelect(event.id)}
                    className={cn(
                      "absolute inset-x-0 flex items-center gap-2.5 border-b border-l-2 border-b-line-soft px-3 text-left hover:bg-hover",
                      selected ? "border-l-ink bg-raised" : "border-l-transparent",
                    )}
                    style={{ top: (first + i) * viewport.row, height: viewport.row }}
                  >
                    <StageMark stage={event.stage} align />
                    <span className="readout shrink-0 text-meta text-ink-3">{formatClock(event.t)}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-label leading-tight text-ink">{event.title}</span>
                      <span className="readout block truncate text-meta leading-tight text-ink-3">
                        {event.module}
                        {event.room && <span className="font-sans"> · {roomName(event.room)}</span>}
                      </span>
                    </span>
                    {person && <PersonChip person={person} size="sm" showName={false} />}
                    {event.latencyMs !== undefined && <span className="readout shrink-0 text-meta text-ink-3">{formatLatency(event.latencyMs)}</span>}
                    <SourceBadge source={event.source} size="dot" />
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </section>

        {inspected && rootId ? (
          <Inspector event={inspected} isRoot={inspected.id === rootId} onRoot={() => onSelect(inspected.id)} onOpenModule={onOpenModule} />
        ) : (
          <section className="rounded-panel border border-dashed border-line px-4 py-3 text-label text-ink-3">
            Select a step in the chain to read everything it reported.
          </section>
        )}
      </div>
    </div>
  );
}
