import { Zap } from "lucide-react";
import type { PowerHistoryResponse } from "@hackathon418/shared";
import { useEffect, useMemo } from "react";
import { engine, LIMITS, useApplianceSeries, useEngine, useLatestPowerFrame, useModules, usePowerSeries, useRooms } from "@/data";
import { formatPower, parseTime } from "@/lib/format";
import { Roll } from "@/motion";
import { cn } from "@/lib/utils";
import { TimeSeries, type TimeSeriesLine } from "@/primitives";
import { Lane, Meaning, ModelChip, Stage } from "./Lane";
import { pretty, sensesCursor, useSenses } from "./state";

const SHORT: Record<string, string> = { washing_machine: "Washer" };
const MAX_LISTED = 4;
const WINDOW_MS = 10 * 60 * 1000;
const MIN_WINDOW_MS = 2 * 60 * 1000;

// After a reload or a jump in twin time the stream starts empty: fill the plot from the engine's own history.
function usePowerPreload(): void {
  const sparse = useEngine((s) => s.power.length < 2);
  useEffect(() => {
    if (!sparse || !engine.supports("GET", "/power/history")) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      engine
        .get<PowerHistoryResponse>("/power/history")
        .then(({ frames }) => {
          if (cancelled) return;
          useEngine.setState((state) => {
            const upper = state.power[0] ? parseTime(state.power[0].t) : state.clock ? parseTime(state.clock.t) + 1000 : null;
            if (upper === null) return state;
            const seen = new Set<string>();
            const older = frames
              .filter((f) => {
                const t = parseTime(f.t);
                if (t >= upper || t < upper - WINDOW_MS || seen.has(f.t)) return false;
                seen.add(f.t);
                return true;
              })
              .sort((a, b) => parseTime(a.t) - parseTime(b.t));
            return older.length === 0 ? state : { power: [...older, ...state.power].slice(-LIMITS.power) };
          });
        })
        .catch(() => {});
    }, 600);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [sparse]);
}
const IMPLIES_PERSON = new Set(["kettle", "toaster", "microwave", "hob", "oven", "tv", "console", "laptop", "shower", "hairdryer", "dishwasher", "washing_machine"]);

export function PowerLane() {
  usePowerPreload();
  const frame = useLatestPowerFrame();
  const mains = usePowerSeries();
  const modules = useModules();
  const rooms = useRooms();
  const chosen = useSenses((s) => s.appliance);
  const setAppliance = useSenses((s) => s.setAppliance);

  const appliances = frame?.appliances ?? [];
  const running = appliances.filter((a) => a.on).sort((a, b) => b.estimateW - a.estimateW);
  const selected = appliances.find((a) => a.id === chosen) ?? running[0] ?? appliances[0];
  const listed = useMemo(() => {
    const rank = (a: (typeof appliances)[number]) => (a.id === selected?.id ? 0 : a.on ? 1 : 2);
    const keep = new Set([...appliances].sort((a, b) => rank(a) - rank(b)).slice(0, MAX_LISTED));
    return appliances.filter((a) => keep.has(a));
  }, [appliances, selected?.id]);
  const estimate = useApplianceSeries(selected?.id ?? "", "estimate");
  const truth = useApplianceSeries(selected?.id ?? "", "truth");

  const mainsSeries = useMemo<TimeSeriesLine[]>(() => [{ id: "mains", label: "Mains total", color: "var(--electricity)", points: mains, area: true }], [mains]);
  const splitSeries = useMemo<TimeSeriesLine[]>(() => {
    const lines: TimeSeriesLine[] = [{ id: "estimate", label: "Estimate", color: "var(--electricity)", points: estimate }];
    if (truth.length > 0) lines.push({ id: "truth", label: "Actual", color: "var(--chart-truth)", points: truth, truth: true });
    return lines;
  }, [estimate, truth]);

  const span = mains.length > 1 ? mains[mains.length - 1].t - mains[0].t : 0;
  const windowMs = Math.min(WINDOW_MS, Math.max(MIN_WINDOW_MS, Math.ceil(span / 60_000) * 60_000));
  const windowLabel = `${Math.round(windowMs / 60_000)} min`;

  const module = modules.find((m) => m.id === `nilm.seq2point.${selected?.id}`) ?? modules.find((m) => m.area === "nilm" && m.kind === "model");
  const total = frame ? formatPower(frame.aggregateW) : null;
  const lead = running[0];
  const leadRoom = lead?.room ? (rooms.find((r) => r.id === lead.room)?.name ?? lead.room) : null;

  return (
    <Lane
      domain="electricity"
      icon={Zap}
      name="Power"
      tour="senses-power"
      control={
        total && (
          <p className="readout text-readout-sm text-ink">
            <Roll
              value={frame?.aggregateW ?? 0}
              onMagnitude
              format={(watts) => {
                const shown = formatPower(watts);
                return (
                  <>
                    {shown.value}
                    <span className="font-sans text-meta text-ink-3"> {shown.unit}</span>
                  </>
                );
              }}
            />
          </p>
        )
      }
      raw={
        <Stage tour="senses-mains" caption={`Mains, ${windowLabel}`} source={frame?.source}>
          {frame ? (
            <TimeSeries series={mainsSeries} unit="W" windowMs={windowMs} yTicks={3} label="Mains power" cursor={sensesCursor} />
          ) : (
            <p className="grid h-full place-items-center rounded-[3px] border border-dashed border-line px-3 text-center text-label text-ink-2">Waiting for the first mains reading.</p>
          )}
        </Stage>
      }
      model={
        <Stage caption={selected ? "Per appliance" : undefined}>
          <ModelChip module={module} fallbackName={frame?.model} tour="senses-nilm-model" />
        </Stage>
      }
      inference={
        <Stage tour="senses-appliances" caption={selected ? `${pretty(selected.label)}, filled dot = on` : "Per appliance"} source={selected?.source}>
          {selected ? (
            <div className="grid h-full min-h-0 grid-cols-[6.5rem_minmax(0,1fr)] gap-3">
              <div className="flex min-h-0 flex-col justify-center gap-0.5 overflow-hidden" role="radiogroup" aria-label="Appliance plotted">
                {listed.map((a) => (
                  <button
                    key={a.id}
                    role="radio"
                    aria-checked={a.id === selected.id}
                    onClick={() => setAppliance(a.id)}
                    data-appliance={a.id}
                    title={`${a.label}: ${Math.round(a.estimateW)} W estimated${a.truthW !== undefined ? `, ${Math.round(a.truthW)} W actual` : ""}`}
                    className={cn(
                      "pressable flex h-6 items-center gap-1.5 border-l-2 pr-1 pl-1.5 text-meta hover:bg-hover",
                      a.id === selected.id ? "border-ink text-ink" : "border-transparent text-ink-2",
                      a.on && "font-semibold text-ink",
                    )}
                  >
                    <span className={cn("size-2.5 shrink-0 rounded-full", a.on ? "bg-electricity" : "border border-ink-3")} aria-hidden />
                    <span className="min-w-0 flex-1 truncate text-left">{SHORT[a.id] ?? pretty(a.label)}</span>
                    <span className="sr-only">{a.on ? "on" : "off"}</span>
                  </button>
                ))}
                {appliances.length > listed.length && <span className="pl-2 text-meta text-ink-3">+{appliances.length - listed.length} more, off</span>}
              </div>
              <TimeSeries
                series={splitSeries}
                unit="W"
                windowMs={windowMs}
                yTicks={3}
                label={`${selected.label}: estimate against twin truth`}
                cursor={sensesCursor}
                seriesKey={selected.id}
              />
            </div>
          ) : (
            <p className="text-label text-ink-2">No appliance estimate yet.</p>
          )}
        </Stage>
      }
      meaning={
        <Meaning
          tour="senses-power-meaning"
          detail={frame ? `Unexplained by the models: ${Math.round(frame.residualW)} W` : undefined}
        >
          {!frame ? (
            <span className="text-ink-2">Waiting for a signal.</span>
          ) : lead ? (
            <span>
              {SHORT[lead.id] ?? pretty(lead.label)} on{IMPLIES_PERSON.has(lead.id) && leadRoom ? `, so someone is in the ${leadRoom.toLowerCase()}` : ", nobody needed for that"}
            </span>
          ) : (
            <span>No appliance running</span>
          )}
        </Meaning>
      }
    />
  );
}
