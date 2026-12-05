import type { CurrencyInfo, DataSource, DayPlan, MarketResponse, ScheduledLoad } from "@hackathon418/shared";
import { useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Tooltip } from "@/components/ui/tooltip";
import { useClock, useRooms } from "@/data";
import { cn } from "@/lib/utils";
import { SourceBadge } from "@/primitives";
import { currencySourceLine, formatMoney, formatUnitPrice, GBP_TARIFF, parseTime, unitPriceParts } from "@/lib/format";

const SLOT_MS = 1_800_000;
const GUTTER = "10.5rem";
const TICKS = "2.25rem";
const GLIDE: CSSProperties = { transitionDuration: "480ms", transitionTimingFunction: "var(--ease-instrument)" };
const MORPH: CSSProperties = { transition: "d 480ms var(--ease-instrument)" };

function slotOf(iso: string, base: string): number {
  return (parseTime(iso) - parseTime(base)) / SLOT_MS;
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

function niceRange(low: number, high: number): [number, number] {
  const span = Math.max(1e-6, high - low);
  const pow = 10 ** Math.floor(Math.log10(span));
  const unit = span / pow;
  const step = (unit <= 2 ? 0.5 : unit <= 5 ? 1 : 2) * pow;
  return [Math.floor(low / step) * step, Math.ceil(high / step) * step];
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
  inline?: boolean;
};

function Row({ label, unit, readout, className, style, children, tour, inline = false }: RowProps) {
  return (
    <div data-tour={tour} className={cn("flex min-h-0 items-stretch", className)} style={style}>
      <div
        className={cn("flex shrink-0 pr-3 leading-tight", inline ? "items-center justify-between gap-2" : "flex-col justify-center")}
        style={{ width: GUTTER }}
      >
        <span className={cn("truncate font-medium text-ink-2", inline ? "text-meta" : "text-label")}>{label}</span>
        {(readout !== undefined || unit) && (
          <span className="flex shrink-0 items-baseline gap-1">
            {readout !== undefined && (
              <span className={cn("readout font-medium text-ink", inline ? "text-meta" : "text-label")}>{readout}</span>
            )}
            {unit && <span className="text-meta text-ink-3">{unit}</span>}
          </span>
        )}
      </div>
      <div className="relative min-w-0 flex-1" style={{ marginRight: TICKS }}>
        {children}
      </div>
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
      </svg>
      <svg viewBox={`0 0 ${n} 100`} preserveAspectRatio="none" className="wipe-enter absolute inset-0 size-full overflow-visible" aria-hidden>
        {children}
      </svg>
      <span className="readout pointer-events-none absolute top-0 left-full pl-1.5 text-meta leading-4 text-ink-3">{trim(max)}</span>
      <span className="readout pointer-events-none absolute bottom-0 left-full pl-1.5 text-meta leading-4 text-ink-3">{trim(min)}</span>
    </>
  );
}

function LoadWindows({ loads, base, n, fill }: { loads: ScheduledLoad[]; base: string; n: number; fill: string }) {
  return (
    <>
      {loads.map((load) => {
        const width = load.durationMin / 30;
        const clamp = (iso: string) => Math.max(0, Math.min(n - width, slotOf(iso, base)));
        const moved = load.plannedStart !== load.baselineStart;
        return (
          <g key={load.appliance}>
            {moved && (
              <rect
                x={clamp(load.baselineStart)}
                y={0}
                width={width}
                height={100}
                fill="none"
                stroke="var(--ink-3)"
                strokeWidth={1}
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
              />
            )}
            <rect
              x={0}
              y={0}
              width={width}
              height={100}
              fill={fill}
              opacity={0.26}
              style={{ transform: `translateX(${clamp(load.plannedStart)}px)`, transition: "transform 480ms var(--ease-instrument)" }}
            />
          </g>
        );
      })}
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

function LoadBar({ load, base, n, cur }: { load: ScheduledLoad; base: string; n: number; cur: CurrencyInfo }) {
  const slots = load.durationMin / 30;
  const width = (slots / n) * 100;
  const at = (iso: string) => (Math.max(0, Math.min(n - slots, slotOf(iso, base))) / n) * 100;
  const moved = load.plannedStart !== load.baselineStart;
  const windowFrom = load.windowStart ? at(load.windowStart) : null;
  const windowTo = load.deadline ? at(load.deadline) : null;
  const from = load.baselineCost ?? (load.baselineCostP === undefined ? undefined : load.baselineCostP / 100);
  const to = load.plannedCost ?? (load.plannedCostP === undefined ? undefined : load.plannedCostP / 100);
  const saved = from !== undefined && to !== undefined ? from - to : null;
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
        className="absolute inset-y-0.5 rounded-tag border border-dashed border-ink-3"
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
                {load.kwh.toFixed(2)} kWh · {formatMoney(from!, cur)} to {formatMoney(to!, cur)}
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
            "absolute inset-y-1 rounded-tag transition-[left]",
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

function SourceLine({ source, detail }: { source: DataSource; detail?: string }) {
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <SourceBadge source={source} size="dot" />
      <span className="min-w-0 truncate text-meta text-ink-2">{source.kind === "synthetic" ? source.name : (detail ?? source.name)}</span>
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
  const cur = plan.currency ?? GBP_TARIFF;
  const priceOf = (s: { price?: number; priceP: number }) => s.price ?? s.priceP / 100;

  const series = useMemo(() => {
    const price = plan.slots.map((s) => s.price ?? s.priceP / 100);
    const carbon = plan.slots.map((s) => s.carbonG);
    const planned = plan.slots.map((s) => s.plannedKw);
    const baseline = plan.slots.map((s) => s.baselineKw);
    const hasBand = plan.slots.every((s) => s.plannedP10Kw !== undefined && s.plannedP90Kw !== undefined);
    const p10 = hasBand ? plan.slots.map((s) => s.plannedP10Kw!) : null;
    const p90 = hasBand ? plan.slots.map((s) => s.plannedP90Kw!) : null;
    const [priceMin, priceMax] = niceRange(Math.min(...price), Math.max(...price));
    const [carbonMin, carbonMax] = niceRange(Math.min(...carbon), Math.max(...carbon));
    const demandMax = niceMax(Math.max(...planned, ...baseline, ...(p90 ?? [])));
    const heatMax = Math.max(0.1, ...plan.heating.flatMap((h) => h.plannedKw ?? []), ...plan.heating.flatMap((h) => h.baselineKw ?? []));
    const tankMax = Math.max(0.1, ...(plan.hotWater?.plannedKw ?? []), ...(plan.hotWater?.baselineKw ?? []));
    return { price, carbon, planned, baseline, p10, p90, priceMin, priceMax, carbonMin, carbonMax, demandMax, heatMax, tankMax };
  }, [plan]);

  const scale = (min: number, max: number) => (v: number) => 100 - ((v - min) / (max - min || 1)) * 100;
  const roomName = (id: string) => rooms.find((room) => room.id === id)?.name ?? id;
  const demandForecast = market?.forecasts?.find((f) => f.unit === "kW");
  const flexible = useMemo(() => plan.loads.filter((load) => load.flexible), [plan.loads]);

  const at = hover === null ? null : plan.slots[hover];
  const running =
    hover === null
      ? []
      : plan.loads.filter((load) => {
          const start = slotOf(load.plannedStart, base);
          return hover + 1 > start && hover < start + load.durationMin / 30;
        });
  const heated = hover === null ? [] : plan.heating.filter((h) => (h.plannedKw?.[hover] ?? 0) > 0.01);
  const tankKw = hover === null ? 0 : (plan.hotWater?.plannedKw[hover] ?? 0);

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
        className="scroll-quiet relative flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto"
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        <Row inline label={hover === null ? "Now" : "At cursor"} readout={slotLabel(focus)} className="h-8 shrink-0">
          {Array.from({ length: 9 }, (_, i) => i * 3).map((hour) => (
            <span
              key={hour}
              className={cn(
                "readout absolute bottom-0 text-meta leading-4 text-ink-3",
                hour === 0 ? "" : hour === 24 ? "-translate-x-full" : "-translate-x-1/2",
              )}
              style={{ left: `${(hour / 24) * 100}%` }}
            >
              {String(hour).padStart(2, "0")}
            </span>
          ))}
        </Row>

        <Row
          tour="price-curve"
          label="Price"
          unit={cur.unitPrice}
          readout={slot ? unitPriceParts(priceOf(slot), cur).value : undefined}
          className="min-h-12 shrink"
          style={{ flex: "5 1 4rem" }}
        >
          <Plot n={n} min={series.priceMin} max={series.priceMax}>
            <LoadWindows loads={flexible} base={base} n={n} fill="var(--electricity)" />
            <path
              d={stepPath(series.price, scale(series.priceMin, series.priceMax))}
              fill="none"
              stroke="var(--electricity)"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
              style={MORPH}
            />
          </Plot>
        </Row>

        <Row
          tour="carbon-curve"
          label="Grid carbon"
          unit="g/kWh"
          readout={slot ? Math.round(slot.carbonG) : undefined}
          className="min-h-10 shrink"
          style={{ flex: "4 1 3rem" }}
        >
          <Plot n={n} min={series.carbonMin} max={series.carbonMax}>
            <LoadWindows loads={flexible} base={base} n={n} fill="var(--ink-2)" />
            <path
              d={stepPath(series.carbon, scale(series.carbonMin, series.carbonMax))}
              fill="none"
              stroke="var(--ink-2)"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
              style={MORPH}
            />
          </Plot>
        </Row>

        <Row
          tour="demand-curve"
          label="Electricity"
          unit="kW planned"
          readout={slot?.plannedKw.toFixed(2)}
          className="min-h-12 shrink"
          style={{ flex: "5 1 4rem" }}
        >
          <Plot n={n} max={series.demandMax}>
            {series.p10 && series.p90 && (
              <path d={bandPath(series.p10, series.p90, scale(0, series.demandMax))} fill="var(--electricity)" opacity={0.2} style={MORPH} />
            )}
            <path
              d={stepPath(series.baseline, scale(0, series.demandMax))}
              fill="none"
              stroke="var(--chart-neutral)"
              strokeWidth={1.5}
              strokeDasharray="4 3"
              vectorEffect="non-scaling-stroke"
              style={MORPH}
            />
            <path
              d={stepPath(series.planned, scale(0, series.demandMax))}
              fill="none"
              stroke="var(--electricity)"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
              style={MORPH}
            />
          </Plot>
        </Row>

        <div data-tour="load-gantt" className="flex shrink-0 flex-col gap-1 border-t border-line-soft pt-1.5">
          {plan.loads.map((load) => (
            <Row
              key={load.appliance}
              label={load.label}
              inline
              readout={slotLabel(slotOf(load.plannedStart, base))}
              className="h-7"
            >
              <span className="absolute inset-0 rounded-tag bg-[var(--chart-grid)] opacity-50" aria-hidden />
              <LoadBar load={load} base={base} n={n} cur={cur} />
            </Row>
          ))}
          {plan.loads.length === 0 && (
            <Row label="Flexible loads" className="h-8">
              <span className="absolute inset-0 flex items-center text-meta text-ink-3">No flexible load is scheduled today.</span>
            </Row>
          )}
        </div>

        <div data-tour="heating-strips" className="flex shrink-0 flex-col gap-0.5 border-t border-line-soft pt-1.5">
          {plan.hotWater && (
            <Row inline label="Hot water" readout={`${(plan.hotWater.plannedKw[focus] ?? 0).toFixed(1)} kW`} className="h-4">
              <HeatStrip planned={plan.hotWater.plannedKw} baseline={plan.hotWater.baselineKw} max={series.tankMax} />
            </Row>
          )}
          {plan.heating.map((heating) => (
            <Tooltip key={heating.room} side="left" content={heating.reason ?? "Heating for this room"}>
              <div tabIndex={0} className="rounded-tag">
                <Row
                  inline
                  label={roomName(heating.room)}
                  readout={`${(heating.plannedC[focus] ?? 0).toFixed(1)}°`}
                  className="h-4"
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

        <div ref={overlay} className="pointer-events-none absolute inset-y-0" style={{ left: GUTTER, right: TICKS }} aria-hidden>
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
          {hover !== null && (
            <span data-planner-crosshair className="absolute inset-y-0 w-px bg-ink-2" style={{ left: `${((hover + 0.5) / n) * 100}%` }} />
          )}
          {hover !== null && at && (
            <div
              data-planner-readout
              className="absolute top-9 z-10 w-60 rounded-panel border border-line-strong bg-raised px-3 py-2 text-meta text-ink shadow-float"
              style={hover / n > 0.55 ? { right: `calc(${100 - (hover / n) * 100}% + 0.5rem)` } : { left: `calc(${((hover + 1) / n) * 100}% + 0.5rem)` }}
            >
              <div className="readout font-semibold">
                {slotLabel(hover)} to {slotLabel(hover + 1)}
              </div>
              <dl className="mt-1 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
                <dt className="text-ink-2">Price</dt>
                <dd className="readout text-right">{formatUnitPrice(priceOf(at), cur)}</dd>
                <dt className="text-ink-2">Grid carbon</dt>
                <dd className="readout text-right">{Math.round(at.carbonG)} g/kWh</dd>
                <dt className="text-ink-2">Planned</dt>
                <dd className="readout text-right">{at.plannedKw.toFixed(2)} kW</dd>
                <dt className="text-ink-2">Usual</dt>
                <dd className="readout text-right">{at.baselineKw.toFixed(2)} kW</dd>
              </dl>
              <div className="mt-1.5 border-t border-line-soft pt-1.5 text-ink-2">
                {running.length === 0 && heated.length === 0 && tankKw <= 0.01 ? (
                  "Nothing scheduled in this half-hour."
                ) : (
                  <>
                    {running.length > 0 && (
                      <div>
                        <span className="text-ink-3">Running </span>
                        <span className="text-ink">{running.map((load) => load.label).join(", ")}</span>
                      </div>
                    )}
                    {(heated.length > 0 || tankKw > 0.01) && (
                      <div>
                        <span className="text-ink-3">Heating </span>
                        <span className="text-ink">
                          {[...heated.map((h) => roomName(h.room)), ...(tankKw > 0.01 ? ["hot water"] : [])].join(", ")}
                        </span>
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="grid shrink-0 grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1 border-t border-line-soft pt-2 text-label text-ink-2">
        <span className="text-ink-3">Curves</span>
        <span className="flex flex-wrap items-center gap-x-5">
          <LegendKey swatch={<span className="h-0.5 w-6 bg-electricity" />}>planned</LegendKey>
          <LegendKey swatch={<span className="h-0 w-6 border-t-2 border-dashed border-[var(--chart-neutral)]" />}>usual routine</LegendKey>
          <LegendKey swatch={<span className="h-3.5 w-6 bg-electricity opacity-30" />}>forecast P10–P90, and where a load runs</LegendKey>
        </span>
        <span className="text-ink-3">Strips</span>
        <span className="flex flex-wrap items-center gap-x-5">
          <LegendKey swatch={<span className="h-3.5 w-6 rounded-tag border border-dashed border-ink-3" />}>usual slot</LegendKey>
          <LegendKey swatch={<span className="h-3.5 w-6 bg-heat" />}>heating</LegendKey>
          <LegendKey swatch={<span className="h-0.5 w-6 bg-ink" />}>room in use</LegendKey>
          <LegendKey swatch={<span className="h-0.5 w-6 bg-[var(--chart-neutral)]" />}>usual timer</LegendKey>
        </span>
      </div>

      <div data-tour="plan-sources" className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1">
        <span data-tour="currency-source" className="flex min-w-0 items-center gap-1.5">
          <SourceBadge source={cur.source} size="dot" />
          <span className="min-w-0 truncate text-meta text-ink-2">{currencySourceLine(cur)}</span>
        </span>
        {market ? (
          <>
            <SourceLine source={market.priceSource} detail={`Octopus ${market.product ?? "Agile"} · ${market.region}`} />
            <SourceLine source={market.carbonSource} detail="Carbon Intensity API" />
            {demandForecast ? (
              <SourceLine source={demandForecast.source} detail={`Demand forecast ${demandForecast.model.split("/").pop()}`} />
            ) : (
              <SourceLine source={plan.source} />
            )}
          </>
        ) : (
          <SourceLine source={plan.source} />
        )}
      </div>
    </div>
  );
}
