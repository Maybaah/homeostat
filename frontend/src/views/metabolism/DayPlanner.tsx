import type { DataSource, DayPlan, MarketResponse, ScheduledLoad } from "@hackathon418/shared";
import { useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Tooltip } from "@/components/ui/tooltip";
import { useClock, useRooms } from "@/data";
import { cn } from "@/lib/utils";
import { SourceBadge } from "@/primitives";

const SLOT_MS = 1_800_000;
const GUTTER = "8.5rem";
const GLIDE: CSSProperties = { transitionDuration: "480ms", transitionTimingFunction: "var(--ease-instrument)" };

function slotOf(iso: string, base: string): number {
  return (Date.parse(iso) - Date.parse(base)) / SLOT_MS;
}

function slotLabel(slot: number): string {
  const minutes = Math.round(slot * 30);
  const h = Math.floor((((minutes / 60) % 24) + 24) % 24);
  const m = ((minutes % 60) + 60) % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function clockFraction(t: string | undefined): number | null {
  const match = t ? /T(\d\d):(\d\d)(?::(\d\d))?/.exec(t) : null;
  if (!match) return null;
  return (Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3] ?? 0)) / 86_400;
}

function stepPath(values: number[], y: (v: number) => number): string {
  let d = "";
  values.forEach((v, i) => {
    d += `${i === 0 ? "M" : "L"}${i},${y(v).toFixed(2)}H${i + 1}`;
  });
  return d;
}

function bandPath(low: number[], high: number[], y: (v: number) => number): string {
  let d = "";
  high.forEach((v, i) => {
    d += `${i === 0 ? "M" : "L"}${i},${y(v).toFixed(2)}H${i + 1}`;
  });
  for (let i = low.length - 1; i >= 0; i -= 1) d += `L${i + 1},${y(low[i]).toFixed(2)}H${i}`;
  return `${d}Z`;
}

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const pow = 10 ** Math.floor(Math.log10(value));
  const unit = value / pow;
  const step = unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 2.5 ? 2.5 : unit <= 5 ? 5 : 10;
  return step * pow;
}

type RowProps = {
  label: ReactNode;
  unit?: string;
  readout?: ReactNode;
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
  tour?: string;
};

function Row({ label, unit, readout, className, style, children, tour }: RowProps) {
  return (
    <div data-tour={tour} className={cn("flex min-h-0 items-stretch", className)} style={style}>
      <div className="flex shrink-0 flex-col justify-center pr-3 leading-tight" style={{ width: GUTTER }}>
        <span className="truncate text-label font-medium text-ink-2">{label}</span>
        {(readout !== undefined || unit) && (
          <span className="flex items-baseline gap-1 truncate">
            {readout !== undefined && <span className="readout text-label font-medium text-ink">{readout}</span>}
            {unit && <span className="text-meta text-ink-3">{unit}</span>}
          </span>
        )}
      </div>
      <div className="relative min-w-0 flex-1">{children}</div>
    </div>
  );
}

function Plot({ max, min = 0, children, n }: { max: number; min?: number; n: number; children: ReactNode }) {
  return (
    <>
      <svg viewBox={`0 0 ${n} 100`} preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible" aria-hidden>
        {[0, 50, 100].map((y) => (
          <line key={y} x1={0} x2={n} y1={y} y2={y} stroke="var(--chart-grid)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        ))}
        {children}
      </svg>
      <span className="readout pointer-events-none absolute top-0 right-1 text-meta leading-4 text-ink-3">{trim(max)}</span>
      <span className="readout pointer-events-none absolute right-1 bottom-0 text-meta leading-4 text-ink-3">{trim(min)}</span>
    </>
  );
}

function trim(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

function LegendKey({ children, swatch }: { children: ReactNode; swatch: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      {swatch}
      {children}
    </span>
  );
}

function LoadBar({ load, base, n }: { load: ScheduledLoad; base: string; n: number }) {
  const width = (load.durationMin / 30 / n) * 100;
  const at = (iso: string) => (Math.max(0, Math.min(n, slotOf(iso, base))) / n) * 100;
  const moved = load.plannedStart !== load.baselineStart;
  const windowFrom = load.windowStart ? at(load.windowStart) : null;
  const windowTo = load.deadline ? at(load.deadline) : null;
  const saved = load.baselineCostP !== undefined && load.plannedCostP !== undefined ? load.baselineCostP - load.plannedCostP : null;
  return (
    <>
      {windowFrom !== null && windowTo !== null && (
        <span
          aria-hidden
          className="absolute top-1/2 h-px bg-line-strong"
          style={{ left: `${windowFrom}%`, width: `${Math.max(0, windowTo - windowFrom)}%` }}
        />
      )}
      <span
        aria-hidden
        className="absolute inset-y-1 rounded-tag border border-dashed border-ink-3"
        style={{ left: `${at(load.baselineStart)}%`, width: `${width}%` }}
      />
      <Tooltip
        content={
          <span className="block max-w-72">
            <span className="block font-semibold">
              {load.label}: {slotLabel(slotOf(load.baselineStart, base))} to {slotLabel(slotOf(load.plannedStart, base))}
            </span>
            <span className="block text-ink-2">{load.reason ?? (moved ? "Moved by the optimizer." : "Left where it usually runs.")}</span>
            {saved !== null && (
              <span className="readout mt-1 block text-ink-2">
                {load.kwh.toFixed(2)} kWh · {load.baselineCostP!.toFixed(0)}p to {load.plannedCostP!.toFixed(0)}p
              </span>
            )}
          </span>
        }
      >
        <button
          type="button"
          data-load={load.appliance}
          data-slot-start={slotOf(load.plannedStart, base)}
          aria-label={`${load.label}, planned ${slotLabel(slotOf(load.plannedStart, base))}, usually ${slotLabel(slotOf(load.baselineStart, base))}. ${load.reason ?? ""}`}
          className={cn(
            "absolute inset-y-1.5 rounded-tag transition-[left]",
            load.flexible ? "bg-electricity" : "bg-[var(--chart-neutral)]",
          )}
          style={{ left: `${at(load.plannedStart)}%`, width: `${width}%`, ...GLIDE }}
        />
      </Tooltip>
    </>
  );
}

function HeatStrip({
  planned,
  baseline,
  occupied,
  max,
}: {
  planned: number[];
  baseline?: number[];
  occupied?: boolean[];
  max: number;
}) {
  return (
    <div className="absolute inset-0 grid gap-px" style={{ gridTemplateColumns: `repeat(${planned.length}, minmax(0, 1fr))` }}>
      {planned.map((kw, i) => (
        <span key={i} className="relative flex flex-col justify-between bg-[var(--chart-grid)]">
          <span
            className="absolute inset-0 bg-heat transition-opacity"
            style={{ opacity: kw > 0.01 ? 0.18 + 0.82 * Math.min(1, kw / max) : 0, ...GLIDE }}
          />
          <span className={cn("relative h-[2px]", occupied?.[i] ? "bg-ink" : "bg-transparent")} />
          <span className={cn("relative h-[2px]", baseline && baseline[i] > 0.01 ? "bg-[var(--chart-neutral)]" : "bg-transparent")} />
        </span>
      ))}
    </div>
  );
}

function SourceLine({ label, source, detail }: { label: string; source: DataSource; detail?: string }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <span className="shrink-0 text-meta text-ink-3">{label}</span>
      <SourceBadge source={source} size="tag" />
      <span className="min-w-0 truncate text-meta text-ink-2" title={source.name}>
        {detail ?? source.name}
      </span>
    </span>
  );
}

export function DayPlanner({ plan, market }: { plan: DayPlan; market: MarketResponse | null }) {
  const clock = useClock();
  const rooms = useRooms();
  const [hover, setHover] = useState<number | null>(null);
  const overlay = useRef<HTMLDivElement | null>(null);

  const n = plan.slots.length;
  const base = plan.slots[0]?.start ?? plan.date;
  const nowFraction = clockFraction(clock?.t);
  const nowSlot = nowFraction === null ? null : Math.min(n - 1, Math.floor(nowFraction * n));
  const focus = hover ?? nowSlot ?? 0;
  const slot = plan.slots[focus];

  const series = useMemo(() => {
    const price = plan.slots.map((s) => s.priceP);
    const carbon = plan.slots.map((s) => s.carbonG);
    const planned = plan.slots.map((s) => s.plannedKw);
    const baseline = plan.slots.map((s) => s.baselineKw);
    const hasBand = plan.slots.every((s) => s.plannedP10Kw !== undefined && s.plannedP90Kw !== undefined);
    const p10 = hasBand ? plan.slots.map((s) => s.plannedP10Kw!) : null;
    const p90 = hasBand ? plan.slots.map((s) => s.plannedP90Kw!) : null;
    const priceMin = Math.min(0, ...price);
    const priceMax = niceMax(Math.max(...price));
    const carbonMax = niceMax(Math.max(...carbon));
    const demandMax = niceMax(Math.max(...planned, ...baseline, ...(p90 ?? [])));
    const heatMax = Math.max(0.1, ...plan.heating.flatMap((h) => h.plannedKw ?? []), ...plan.heating.flatMap((h) => h.baselineKw ?? []));
    const tankMax = Math.max(0.1, ...(plan.hotWater?.plannedKw ?? []), ...(plan.hotWater?.baselineKw ?? []));
    return { price, carbon, planned, baseline, p10, p90, priceMin, priceMax, carbonMax, demandMax, heatMax, tankMax };
  }, [plan]);

  const scale = (min: number, max: number) => (v: number) => 100 - ((v - min) / (max - min || 1)) * 100;
  const roomName = (id: string) => rooms.find((room) => room.id === id)?.name ?? id;
  const demandForecast = market?.forecasts?.find((f) => f.unit === "kW");

  const onMove = (event: React.MouseEvent) => {
    const rect = overlay.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return;
    const f = (event.clientX - rect.left) / rect.width;
    setHover(f >= 0 && f < 1 ? Math.floor(f * n) : null);
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div
        data-tour="day-planner"
        className="scroll-quiet relative flex min-h-0 flex-1 flex-col gap-1.5 overflow-y-auto"
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        <Row label="Half-hour" readout={slotLabel(focus)} className="h-9 shrink-0">
          {Array.from({ length: 9 }, (_, i) => i * 3).map((hour) => (
            <span
              key={hour}
              className={cn(
                "readout absolute bottom-0 text-meta leading-4 text-ink-3",
                hour === 0 ? "" : hour === 24 ? "-translate-x-full" : "-translate-x-1/2",
              )}
              style={{ left: `${(hour / 24) * 100}%` }}
            >
              {String(hour).padStart(2, "0")}:00
            </span>
          ))}
        </Row>

        <Row
          tour="price-curve"
          label="Price"
          unit="p/kWh"
          readout={slot?.priceP.toFixed(1)}
          className="min-h-14 shrink"
          style={{ flex: "4 1 4rem" }}
        >
          <Plot n={n} min={series.priceMin} max={series.priceMax}>
            <path
              d={stepPath(series.price, scale(series.priceMin, series.priceMax))}
              fill="none"
              stroke="var(--electricity)"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
            />
          </Plot>
        </Row>

        <Row
          tour="carbon-curve"
          label="Grid carbon"
          unit="g/kWh"
          readout={slot ? Math.round(slot.carbonG) : undefined}
          className="min-h-12 shrink"
          style={{ flex: "3 1 3.25rem" }}
        >
          <Plot n={n} max={series.carbonMax}>
            <path
              d={stepPath(series.carbon, scale(0, series.carbonMax))}
              fill="none"
              stroke="var(--ink-2)"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
            />
          </Plot>
        </Row>

        <Row
          tour="demand-curve"
          label="Electricity"
          unit="kW planned"
          readout={slot?.plannedKw.toFixed(2)}
          className="min-h-16 shrink"
          style={{ flex: "5 1 4.75rem" }}
        >
          <Plot n={n} max={series.demandMax}>
            {series.p10 && series.p90 && (
              <path d={bandPath(series.p10, series.p90, scale(0, series.demandMax))} fill="var(--electricity)" opacity={0.2} />
            )}
            <path
              d={stepPath(series.baseline, scale(0, series.demandMax))}
              fill="none"
              stroke="var(--chart-truth)"
              strokeOpacity={0.75}
              strokeWidth={1.5}
              strokeDasharray="4 3"
              vectorEffect="non-scaling-stroke"
            />
            <path
              d={stepPath(series.planned, scale(0, series.demandMax))}
              fill="none"
              stroke="var(--electricity)"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
              style={{ transition: "d 480ms var(--ease-instrument)" }}
            />
          </Plot>
        </Row>

        <div data-tour="load-gantt" className="flex shrink-0 flex-col gap-1 border-t border-line-soft pt-1.5">
          {plan.loads.map((load) => (
            <Row
              key={load.appliance}
              label={load.label}
              readout={
                load.plannedStart === load.baselineStart
                  ? slotLabel(slotOf(load.plannedStart, base))
                  : `${slotLabel(slotOf(load.baselineStart, base))} → ${slotLabel(slotOf(load.plannedStart, base))}`
              }
              className="h-10"
            >
              <span className="absolute inset-0 rounded-tag bg-[var(--chart-grid)] opacity-50" aria-hidden />
              <LoadBar load={load} base={base} n={n} />
            </Row>
          ))}
          {plan.loads.length === 0 && (
            <Row label="Flexible loads" className="h-8">
              <span className="absolute inset-0 flex items-center text-meta text-ink-3">No flexible load is scheduled today.</span>
            </Row>
          )}
        </div>

        <div data-tour="heating-strips" className="flex shrink-0 flex-col gap-1 border-t border-line-soft pt-1.5">
          {plan.hotWater && (
            <Row label="Hot water" readout={`${(plan.hotWater.plannedKw[focus] ?? 0).toFixed(1)}`} unit="kW" className="h-6 [&>div:first-child]:flex-row [&>div:first-child]:items-baseline [&>div:first-child]:justify-between [&>div:first-child]:gap-2">
              <HeatStrip planned={plan.hotWater.plannedKw} baseline={plan.hotWater.baselineKw} max={series.tankMax} />
            </Row>
          )}
          {plan.heating.map((heating) => (
            <Tooltip key={heating.room} side="left" content={heating.reason ?? "Heating for this room"}>
              <div tabIndex={0} className="rounded-tag">
                <Row
                  label={roomName(heating.room)}
                  readout={`${(heating.plannedC[focus] ?? 0).toFixed(1)}°`}
                  className="h-6 [&>div:first-child]:flex-row [&>div:first-child]:items-baseline [&>div:first-child]:justify-between [&>div:first-child]:gap-2"
                >
                  <HeatStrip
                    planned={heating.plannedKw ?? heating.plannedC.map(() => 0)}
                    baseline={heating.baselineKw}
                    occupied={heating.occupied}
                    max={series.heatMax}
                  />
                </Row>
              </div>
            </Tooltip>
          ))}
        </div>

        <div ref={overlay} className="pointer-events-none absolute inset-y-0 right-0" style={{ left: GUTTER }} aria-hidden>
          {nowFraction !== null && (
            <span data-tour="now-cursor" className="absolute inset-y-0 w-px bg-ink" style={{ left: `${nowFraction * 100}%` }}>
              <span className="readout absolute top-0 left-1/2 -translate-x-1/2 rounded-tag bg-ink px-1 text-meta leading-4 font-medium whitespace-nowrap text-ink-inverse">
                now
              </span>
            </span>
          )}
          {hover !== null && (
            <span
              className="absolute inset-y-0 bg-ink opacity-10"
              style={{ left: `${(hover / n) * 100}%`, width: `${100 / n}%` }}
            />
          )}
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-soft pt-2 text-meta text-ink-2">
        <LegendKey swatch={<span className="h-0.5 w-5 bg-electricity" />}>planned</LegendKey>
        <LegendKey swatch={<span className="h-0 w-5 border-t-2 border-dashed border-ink-2" />}>usual routine</LegendKey>
        <LegendKey swatch={<span className="h-3 w-5 bg-electricity opacity-25" />}>forecast P10 to P90</LegendKey>
        <LegendKey swatch={<span className="h-3 w-5 rounded-tag border border-dashed border-ink-3" />}>usual slot</LegendKey>
        <LegendKey swatch={<span className="h-3 w-5 bg-heat" />}>heating</LegendKey>
        <LegendKey swatch={<span className="h-0.5 w-5 bg-ink" />}>room in use</LegendKey>
        <LegendKey swatch={<span className="h-0.5 w-5 bg-[var(--chart-neutral)]" />}>usual timer</LegendKey>
      </div>

      <div data-tour="plan-sources" className="grid shrink-0 grid-cols-3 gap-x-4 gap-y-1">
        {market ? (
          <>
            <SourceLine
              label="Prices"
              source={market.priceSource}
              detail={`Octopus ${market.product ?? "Agile"}, region ${market.region}`}
            />
            <SourceLine label="Carbon" source={market.carbonSource} detail="Carbon Intensity API" />
            {demandForecast ? (
              <SourceLine label="Forecast" source={demandForecast.source} detail={demandForecast.model} />
            ) : (
              <SourceLine label="Plan" source={plan.source} />
            )}
          </>
        ) : (
          <SourceLine label="Plan" source={plan.source} />
        )}
      </div>
    </div>
  );
}
