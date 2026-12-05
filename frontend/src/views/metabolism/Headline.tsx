import { Check, Leaf, PoundSterling } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { formatNumber } from "@/lib/format";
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

function signed(value: number, digits: number, prefix = ""): string {
  const sign = value > 0 ? "−" : value < 0 ? "+" : "";
  return `${sign}${prefix}${formatNumber(Math.abs(value), digits)}`;
}

function solverSeconds(ms: number): string {
  return ms >= 100 ? `${(ms / 1000).toFixed(1)} s` : `${Math.max(1, Math.round(ms))} ms`;
}

export function Headline({ planner }: { planner: Planner }) {
  const { plan, eco, heat, solving, applying, error } = planner;
  const savings = plan?.savings;
  const cost = useCountTo(savings?.costGbp ?? 0);
  const carbon = useCountTo(savings?.carbonKg ?? 0);
  const comfort = useCountTo(savings?.plannedComfort ?? 0);
  const hasComfort = savings?.plannedComfort !== undefined;

  return (
    <section
      data-tour="metabolism-headline"
      className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-8 gap-y-2 rounded-panel border border-line bg-well px-5 py-3"
    >
      <div className="min-w-0">
        <p className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-ink" aria-live="polite">
          <span className="text-title font-semibold">Today</span>
          {savings ? (
            <>
              <span data-tour="savings-cost" className="readout text-readout-lg font-medium">
                {signed(cost, 2, "£")}
              </span>
              <span className="text-ink-3">·</span>
              <span data-tour="savings-carbon" className="flex items-baseline gap-1.5">
                <span className="readout text-readout font-medium">{signed(carbon, 2)}</span>
                <span className="text-label text-ink-2">kg CO₂</span>
              </span>
              {hasComfort && (
                <>
                  <span className="text-ink-3">·</span>
                  <span data-tour="savings-comfort" className="flex items-baseline gap-1.5">
                    <span className="text-label text-ink-2">comfort</span>
                    <span className="readout text-readout font-medium">{Math.round(comfort)}%</span>
                  </span>
                </>
              )}
            </>
          ) : (
            <span className="text-body text-ink-2">Waiting for the first plan from the optimizer</span>
          )}
        </p>
        {savings && plan && (
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-label text-ink-2">
            <span>
              The usual routine costs <span className="readout text-ink">£{savings.baselineCostGbp.toFixed(2)}</span> and emits{" "}
              <span className="readout text-ink">{savings.baselineCarbonKg.toFixed(1)} kg</span>
              {savings.baselineComfort !== undefined && (
                <>
                  {" "}
                  at <span className="readout text-ink">{Math.round(savings.baselineComfort)}%</span> comfort
                </>
              )}
              . This plan: <span className="readout text-ink">£{savings.plannedCostGbp.toFixed(2)}</span>,{" "}
              <span className="readout text-ink">{savings.plannedCarbonKg.toFixed(1)} kg</span>.
            </span>
            <SourceBadge source={plan.source} size="tag" />
          </div>
        )}
      </div>

      <div className="flex items-center gap-5">
        <div data-tour="eco-slider" className="w-[21rem] min-w-0">
          <div className="flex items-center gap-3">
            <PoundSterling className="size-4 shrink-0 text-ink-3" aria-hidden />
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
        </div>
        <div className="flex flex-col items-stretch gap-1.5">
          <Tooltip content={planner.canSwitchHeat ? "What heats the house in this plan" : NEEDS_ENGINE}>
            <span>
              <ToggleGroup
                type="single"
                aria-label="Heat source"
                className="h-8"
                value={heat}
                disabled={!planner.canSwitchHeat}
                onValueChange={(value) => value && planner.setHeat(value as typeof heat)}
              >
                <ToggleGroupItem value="gas-boiler" className="text-meta">
                  Gas boiler
                </ToggleGroupItem>
                <ToggleGroupItem value="heat-pump" className="text-meta">
                  Heat pump
                </ToggleGroupItem>
              </ToggleGroup>
            </span>
          </Tooltip>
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

      <p
        data-tour="solver-line"
        className={cn("col-span-2 flex min-h-5 flex-wrap items-center gap-x-2 text-meta", error ? "text-crit" : "text-ink-3")}
      >
        {error ? (
          <span>{error}</span>
        ) : plan ? (
          <>
            <span className="readout text-ink-2">
              MILP · {formatNumber(plan.solver.variables)} variables
              {plan.solver.binaries !== undefined && ` (${plan.solver.binaries} binary)`} ·{" "}
              {formatNumber(plan.solver.constraints)} constraints · {solverSeconds(plan.solver.timeMs)} · {plan.solver.status}
            </span>
            <span>{plan.solver.name}</span>
            {solving && <span className="text-ink-2">re-solving</span>}
          </>
        ) : (
          <span>{solving ? "Solving the first plan" : ""}</span>
        )}
      </p>
    </section>
  );
}
