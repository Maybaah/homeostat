import type { CurrencyInfo, PlanSavings } from "@hackathon418/shared";
import { Check, Coins, Leaf } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { useCurrency } from "@/data/currency";
import { formatMoney, formatNumber, GBP_TARIFF } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SourceBadge } from "@/primitives";
import type { Planner } from "./usePlanner";

const NEEDS_ENGINE = "This needs the engine. The page is showing a recorded replay.";

function useCountTo(target: number, ms = 480): number {
  const [value, setValue] = useState(target);
  const shown = useRef(target);
  useEffect(() => {
    const from = shown.current;
    if (from === target) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      shown.current = target;
      setValue(target);
      return;
    }
    const start = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - start) / ms);
      const eased = 1 - (1 - k) ** 3;
      shown.current = from + (target - from) * eased;
      setValue(shown.current);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return value;
}

function local(value: number, digits: number, cur: CurrencyInfo): string {
  const s = value.toFixed(digits);
  return cur.code === "PLN" ? s.replace(".", ",") : s;
}

function signed(value: number, digits: number, cur: CurrencyInfo): string {
  const sign = value > 0 ? "−" : value < 0 ? "+" : "";
  return `${sign}${local(Math.abs(value), digits, cur)}`;
}

const planned = (s: PlanSavings) => s.plannedCost ?? s.plannedCostGbp;

function CurrencySwitch() {
  const control = useCurrency();
  return (
    <Tooltip content={control.reason ?? control.error ?? "Display currency. Prices stay the real UK Agile tariff."}>
      <span>
        <ToggleGroup
          type="single"
          aria-label="Display currency"
          className="h-8"
          value={control.currency.code}
          disabled={!control.canSwitch || control.pending}
          onValueChange={(value) => value && control.setCurrency(value as "PLN" | "GBP")}
        >
          <ToggleGroupItem value="PLN" aria-label="Polish złoty" className="text-meta">
            zł
          </ToggleGroupItem>
          <ToggleGroupItem value="GBP" aria-label="British pounds" className="text-meta">
            £
          </ToggleGroupItem>
        </ToggleGroup>
      </span>
    </Tooltip>
  );
}

function solverSeconds(ms: number): string {
  return ms >= 100 ? `${(ms / 1000).toFixed(1)} s` : `${Math.max(1, Math.round(ms))} ms`;
}

export function Headline({ planner }: { planner: Planner }) {
  const { plan, eco, heat, solving, applying, error } = planner;
  const savings = plan?.savings;
  const cur = plan?.currency ?? GBP_TARIFF;
  const cost = useCountTo(savings ? (savings.cost ?? savings.costGbp) : 0);
  const carbon = useCountTo(savings?.carbonKg ?? 0);
  const comfort = useCountTo(savings?.plannedComfort ?? 0);
  const hasComfort = savings?.plannedComfort !== undefined;

  const other = planner.alternative;
  const otherName = heat === "gas-boiler" ? "a heat pump" : "the gas boiler";
  const sameCurrency = (other?.currency?.code ?? "GBP") === cur.code;
  const costDelta = other && savings && sameCurrency ? planned(other.savings) - planned(savings) : null;
  const carbonDelta = other && savings ? other.savings.plannedCarbonKg - savings.plannedCarbonKg : null;
  const delta =
    costDelta === null ? null : (
      <span data-tour="heat-delta" className="readout ml-1.5 text-ink">
        {formatMoney(costDelta, cur, { signed: true })}
      </span>
    );
  const heatHint =
    costDelta === null || carbonDelta === null
      ? "What heats the house in this plan"
      : `The same day with ${otherName}: ${formatMoney(Math.abs(costDelta), cur)} ${costDelta <= 0 ? "cheaper" : "dearer"} and ${local(Math.abs(carbonDelta), 1, cur)} kg CO₂ ${carbonDelta <= 0 ? "less" : "more"} than this plan.`;

  return (
    <section
      data-tour="metabolism-headline"
      className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 rounded-panel border border-line bg-well px-5 py-2.5"
    >
      <div className="min-w-0">
        <p className="flex flex-nowrap items-baseline gap-x-4 whitespace-nowrap text-ink" aria-live="polite">
          <span className="text-title font-semibold">Today</span>
          {savings ? (
            <>
              <span data-tour="savings-cost" className="readout text-readout-lg font-medium">
                {formatMoney(-cost, cur, { signed: true })}
              </span>
              <span data-tour="savings-carbon" className="flex items-baseline gap-1.5">
                <span className="readout text-readout font-medium">{signed(carbon, 2, cur)}</span>
                <span className="text-label text-ink-2">kg CO₂</span>
              </span>
              {hasComfort && (
                <span data-tour="savings-comfort" className="flex items-baseline gap-1.5">
                  <span className="text-label text-ink-2">comfort</span>
                  <span className="readout text-readout font-medium">{Math.round(comfort)}%</span>
                </span>
              )}
            </>
          ) : (
            <span className="text-body text-ink-2">Waiting for the first plan from the optimizer</span>
          )}
        </p>
        {savings && plan && (
          <div data-tour="savings-compare" className="mt-1 flex flex-wrap gap-x-1.5 text-label text-ink-2">
            <span className="whitespace-nowrap">
              Usual day <span className="readout text-ink">{formatMoney(savings.baselineCost ?? savings.baselineCostGbp, cur)}</span> ·{" "}
              <span className="readout text-ink">{local(savings.baselineCarbonKg, 1, cur)} kg</span>
              {savings.baselineComfort !== undefined && (
                <>
                  {" "}
                  · <span className="readout text-ink">{Math.round(savings.baselineComfort)}%</span> comfort
                </>
              )}
              .
            </span>
            <span className="whitespace-nowrap">
              Planned <span className="readout text-ink">{formatMoney(planned(savings), cur)}</span> ·{" "}
              <span className="readout text-ink">{local(savings.plannedCarbonKg, 1, cur)} kg</span>
              {savings.plannedComfort !== undefined && (
                <>
                  {" "}
                  · <span className="readout text-ink">{Math.round(savings.plannedComfort)}%</span>
                </>
              )}
            </span>
          </div>
        )}
      </div>

      <div className="flex items-center gap-4">
        <div data-tour="eco-slider" className="w-[clamp(12.5rem,calc(33vw-15rem),25rem)] min-w-0">
          <div className="flex items-center gap-3">
            <Coins className="size-4 shrink-0 text-ink-3" aria-hidden />
            <Slider
              aria-label="Eco balance, from cheapest to greenest"
              min={0}
              max={1}
              step={0.1}
              value={[eco]}
              disabled={!plan}
              onValueChange={([next]) => planner.setEco(next)}
            />
            <Leaf className="size-4 shrink-0 text-ink-3" aria-hidden />
          </div>
          <div className="flex items-baseline justify-between text-meta text-ink-3">
            <span>Cheapest</span>
            <span className="readout text-ink-2">eco {eco.toFixed(1)}</span>
            <span>Greenest</span>
          </div>
          <p data-tour="solver-line" className={cn("mt-0.5 flex min-h-5 items-center gap-2 text-meta", error ? "text-crit" : "text-ink-2")}>
            {error ? (
              <span className="truncate">{error}</span>
            ) : plan ? (
              <>
                <Tooltip
                  content={`${plan.solver.name}: ${formatNumber(plan.solver.variables)} variables${
                    plan.solver.binaries !== undefined ? `, ${plan.solver.binaries} of them binary` : ""
                  }, ${formatNumber(plan.solver.constraints)} constraints, solved in ${Math.round(plan.solver.timeMs)} ms.`}
                >
                  <span tabIndex={0} className="readout truncate">
                    MILP · <span className="max-[1599px]:hidden">{formatNumber(plan.solver.variables)} variables · </span>
                    {solverSeconds(plan.solver.timeMs)} ·{" "}
                    {solving ? "re-solving" : plan.solver.status}
                  </span>
                </Tooltip>
                <SourceBadge source={plan.source} size="dot" />
              </>
            ) : (
              <span>{solving ? "Solving the first plan" : ""}</span>
            )}
          </p>
        </div>
        <div className="flex flex-col items-stretch gap-1.5">
          <div className="flex items-center gap-1.5">
          <Tooltip content={planner.canSwitchHeat ? heatHint : NEEDS_ENGINE}>
            <span className="flex-1">
              <ToggleGroup
                type="single"
                aria-label="Heat source"
                className="h-8"
                value={heat}
                disabled={!planner.canSwitchHeat}
                onValueChange={(value) => value && planner.setHeat(value as typeof heat)}
              >
                <ToggleGroupItem value="gas-boiler" className="text-meta">
                  Gas boiler{heat !== "gas-boiler" && delta}
                </ToggleGroupItem>
                <ToggleGroupItem value="heat-pump" className="text-meta">
                  Heat pump{heat !== "heat-pump" && delta}
                </ToggleGroupItem>
              </ToggleGroup>
            </span>
          </Tooltip>
          <CurrencySwitch />
          </div>
          <Tooltip
            content={
              planner.canApply
                ? "Hand this schedule to the twin: its heating and flexible loads follow the plan from now on."
                : NEEDS_ENGINE
            }
          >
            <span>
              <Button
                data-tour="apply-plan"
                variant={plan?.applied ? "outline" : "primary"}
                className="w-full"
                disabled={!planner.canApply || !plan || applying || solving || plan.applied}
                onClick={planner.apply}
              >
                {plan?.applied && <Check />}
                {plan?.applied ? "Plan applied" : applying ? "Applying" : "Apply plan"}
              </Button>
            </span>
          </Tooltip>
        </div>
      </div>

    </section>
  );
}
