import { Activity, CalendarClock } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ViewFrame } from "@/app/ViewFrame";
import { useFlows, usePeople } from "@/data";
import { DOMAINS } from "@/design/tokens";
import { formatMoneyRate, GBP_TARIFF, moneyParts } from "@/lib/format";
import { cn } from "@/lib/utils";
import { EmptyState, Panel, PersonChip } from "@/primitives";
import { DayPlanner } from "./DayPlanner";
import { Headline } from "./Headline";
import { Sankey } from "./Sankey";
import { WATER_KW_PER_LPM, type CarrierGroup } from "./sankeyLayout";
import { usePlanner } from "./usePlanner";

const CARRIERS: { id: CarrierGroup; label: string }[] = [
  { id: "electricity", label: "Electricity" },
  { id: "heat", label: "Gas and heat" },
  { id: "water", label: "Water" },
];

function Rate({ label, value, unit, domain }: { label: string; value: string; unit: string; domain?: CarrierGroup }) {
  return (
    <div className="flex min-w-0 flex-col px-3 first:pl-0 last:pr-0">
      <span className="flex items-center gap-1.5 text-meta text-ink-2">
        {domain && <span aria-hidden className="size-2.5 shrink-0 rounded-[2px]" style={{ background: `var(${DOMAINS[domain].cssVar})` }} />}
        <span className="truncate">{label}</span>
      </span>
      <span className="flex items-baseline gap-1">
        <span className="readout text-readout-sm font-medium text-ink">{value}</span>
        <span className="text-meta text-ink-3">{unit}</span>
      </span>
    </div>
  );
}

function FlowPanel() {
  const flows = useFlows();
  const [enabled, setEnabled] = useState<Record<CarrierGroup, boolean>>({ electricity: true, heat: true, water: true });
  const [pxPerKw, setPxPerKw] = useState(0);
  const [fresh, setFresh] = useState<string[]>([]);
  const [pin, setPin] = useState<{ id: string; label: string } | null>(null);
  const clear = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const onScale = useCallback((value: number) => setPxPerKw((prev) => (Math.abs(prev - value) > 0.5 ? value : prev)), []);
  const onNewNodes = useCallback((ids: string[]) => {
    setFresh(ids);
    clearTimeout(clear.current);
    clear.current = setTimeout(() => setFresh([]), 8000);
  }, []);
  useEffect(() => () => clearTimeout(clear.current), []);

  const rates = flows?.rates;
  const cur = flows?.currency ?? GBP_TARIFF;
  const costRate = rates ? moneyParts(rates.costPerH ?? rates.costGbpPerH, cur) : null;
  const people = usePeople();
  const shares = (flows?.attribution ?? []).filter((share) => people.some((person) => person.id === share.person));
  const key = (value: number) => `${Math.max(2, Math.min(22, Math.round(value)))}px`;

  return (
    <Panel
      title="Right now"
      note="what flows where, this second"
      source={flows?.source}
      className="min-h-0"
      bodyClassName="flex min-h-0 flex-col gap-2"
    >
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {CARRIERS.map((carrier) => (
          <button
            key={carrier.id}
            type="button"
            data-tour={`carrier-${carrier.id}`}
            aria-pressed={enabled[carrier.id]}
            onClick={() => setEnabled((prev) => ({ ...prev, [carrier.id]: !prev[carrier.id] }))}
            className={cn(
              "inline-flex h-8 items-center gap-2 rounded-control border px-3 text-meta font-medium transition-colors duration-100 hover:bg-hover",
              enabled[carrier.id] ? "border-line-strong text-ink" : "border-line text-ink-3",
            )}
          >
            <span
              aria-hidden
              className="size-2.5 rounded-[2px] border"
              style={{
                borderColor: `var(${DOMAINS[carrier.id].cssVar})`,
                background: enabled[carrier.id] ? `var(${DOMAINS[carrier.id].cssVar})` : "transparent",
              }}
            />
            {carrier.label}
          </button>
        ))}
        {pin && (
          <button
            type="button"
            data-tour="sankey-pin"
            onClick={() => setPin(null)}
            className="pressable fade-enter ml-auto inline-flex h-8 min-w-0 items-center gap-2 rounded-control border border-line-strong px-2.5 text-meta text-ink hover:bg-hover"
          >
            <span className="truncate">Tracing {pin.label}</span>
            <span className="kbd">Esc</span>
          </button>
        )}
        {pxPerKw > 0 && !pin && (
          <span className="ml-auto flex items-center gap-3 text-meta text-ink-3">
            <span className="flex items-center gap-1.5">
              <span aria-hidden className="w-3 bg-ink-3" style={{ height: key(pxPerKw) }} />1 kW
            </span>
            <span className="flex items-center gap-1.5">
              <span aria-hidden className="w-3 bg-ink-3" style={{ height: key(pxPerKw * WATER_KW_PER_LPM * 5) }} />5 L/min
            </span>
          </span>
        )}
      </div>

      <div data-tour="sankey" data-new-nodes={fresh.join(" ")} className="min-h-0 flex-1">
        {flows ? (
          <Sankey graph={flows} enabled={enabled} onScale={onScale} onNewNodes={onNewNodes} pinned={pin?.id ?? null} onPin={setPin} />
        ) : (
          <EmptyState
            icon={Activity}
            title="Waiting for the first flow"
            body="The engine sends the flow graph once a second. Grid, gas and mains water will appear on the left, people on the right."
          />
        )}
      </div>

      {shares.length > 0 && (
        <div data-tour="flow-people" className="flex shrink-0 items-center gap-x-4 border-t border-line-soft pt-2">
          <span className="text-meta text-ink-3">Used by</span>
          {shares.map((share) => {
            const person = people.find((p) => p.id === share.person)!;
            const kw = share.electricityKw + share.heatKw;
            return (
              <span
                key={share.person}
                className="min-w-0 flex-1"
                title={`${person.name}: ${share.electricityKw.toFixed(2)} kW electricity, ${share.heatKw.toFixed(2)} kW heat, ${share.waterLpm.toFixed(1)} L/min water, ${formatMoneyRate(share.costPerH ?? share.costGbpPerH, cur)} and ${share.co2KgPerH.toFixed(2)} kg CO₂ per hour`}
              >
                <PersonChip person={person} size="sm" detail={<span className="readout">{kw.toFixed(2)} kW</span>} />
              </span>
            );
          })}
        </div>
      )}

      {rates && (
        <div data-tour="flow-rates" className="grid shrink-0 grid-cols-5 divide-x divide-line-soft border-t border-line-soft pt-2">
          <Rate label="Electricity" value={rates.electricityKw.toFixed(2)} unit="kW" domain="electricity" />
          <Rate label="Gas" value={rates.gasKw.toFixed(2)} unit="kW" domain="heat" />
          <Rate label="Water" value={rates.waterLpm.toFixed(1)} unit="L/min" domain="water" />
          <Rate label="Cost" value={costRate!.value} unit={`${costRate!.unit}/h`} />
          <Rate label="CO₂" value={rates.co2KgPerH.toFixed(2)} unit="kg/h" />
        </div>
      )}
    </Panel>
  );
}

export function MetabolismView() {
  const planner = usePlanner();
  const { plan, market } = planner;
  return (
    <ViewFrame view="metabolism" className="grid grid-rows-[auto_minmax(0,1fr)] gap-3">
      <Headline planner={planner} />
      <div className="grid min-h-0 grid-cols-[minmax(0,5fr)_minmax(0,6fr)] gap-3">
        <FlowPanel />
        <Panel
          title="Today's plan"
          note={plan ? `48 half-hours, ${plan.heatSource === "heat-pump" ? "heat pump" : "gas boiler"}` : undefined}
          source={plan?.source}
          className="min-h-0"
          bodyClassName="min-h-0"
        >
          {plan ? (
            <DayPlanner plan={plan} market={market} />
          ) : (
            <EmptyState
              icon={CalendarClock}
              title="Waiting for the day plan"
              body={planner.error ?? "The optimizer solves the day against half-hourly prices and grid carbon. The schedule appears here when it answers."}
            />
          )}
        </Panel>
      </div>
    </ViewFrame>
  );
}
