import type { DayPlan, HeatSource, MarketResponse, PlanResponse } from "@hackathon418/shared";
import { useCallback, useEffect, useRef, useState } from "react";
import { engine, useConnection, usePlan } from "@/data";
import { useCurrencyStore, useCurrencySync } from "@/data/currency";

const DEBOUNCE_MS = 220;
const ALTERNATIVE_MS = 900;

export type Planner = {
  plan: DayPlan | null;
  alternative: DayPlan | null;
  market: MarketResponse | null;
  eco: number;
  heat: HeatSource;
  solving: boolean;
  applying: boolean;
  error: string | null;
  canApply: boolean;
  canSwitchHeat: boolean;
  setEco: (eco: number) => void;
  setHeat: (heat: HeatSource) => void;
  apply: () => void;
};

export function ecoKey(eco: number): string {
  return String(Math.round(eco * 10) / 10);
}

export function usePlanner(): Planner {
  const pushed = usePlan();
  const { kind, status } = useConnection();
  const ready = kind !== null && status === "open";
  const live = kind === "live";

  const [plan, setPlan] = useState<DayPlan | null>(null);
  const [market, setMarket] = useState<MarketResponse | null>(null);
  const [eco, setEcoState] = useState(0.5);
  const [heat, setHeatState] = useState<HeatSource>("gas-boiler");
  const [solving, setSolving] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const touched = useRef(false);
  const alternatives = useRef(new Map<string, DayPlan>());
  const [alternative, setAlternative] = useState<DayPlan | null>(null);
  useCurrencySync();
  const currencyCode = useCurrencyStore((s) => s.currency?.code);
  const shownCode = useRef(currencyCode);

  useEffect(() => {
    if (!pushed || !plan) return;
    if (pushed.id === plan.id && pushed.applied !== plan.applied) setPlan(pushed);
  }, [pushed, plan]);

  const planId = plan?.id;
  const planMatches = plan !== null && ecoKey(plan.eco) === ecoKey(eco) && (plan.heatSource ?? "gas-boiler") === heat;
  useEffect(() => {
    if (!live || !ready || !planMatches || solving) return;
    const other: HeatSource = heat === "gas-boiler" ? "heat-pump" : "gas-boiler";
    const key = `${ecoKey(eco)}|${other}`;
    const cached = alternatives.current.get(key);
    if (cached) {
      setAlternative(cached);
      return;
    }
    setAlternative(null);
    const id = seq.current;
    const wait = setTimeout(() => {
      engine
        .get<PlanResponse>(`/energy/plan?eco=${ecoKey(eco)}&heat=${other}`)
        .then((response) => {
          alternatives.current.set(key, response.plan);
          if (id !== seq.current) return;
          setAlternative(response.plan);
          void engine.get<PlanResponse>(`/energy/plan?eco=${ecoKey(eco)}&heat=${heat}`).catch(() => {});
        })
        .catch(() => {});
    }, ALTERNATIVE_MS);
    return () => clearTimeout(wait);
  }, [live, ready, planMatches, planId, solving, eco, heat]);

  const solve = useCallback(
    (nextEco: number, nextHeat: HeatSource, delay: number) => {
      clearTimeout(timer.current);
      const id = ++seq.current;
      setSolving(true);
      timer.current = setTimeout(() => {
        const path = live ? `/energy/plan?eco=${ecoKey(nextEco)}&heat=${nextHeat}` : `/energy/plan?eco=${ecoKey(nextEco)}`;
        engine
          .get<PlanResponse>(path)
          .then((response) => {
            if (id !== seq.current) return;
            setPlan(response.plan);
            setError(null);
          })
          .catch((cause: unknown) => {
            if (id !== seq.current) return;
            setError(cause instanceof Error ? cause.message : "The plan request failed");
          })
          .finally(() => {
            if (id === seq.current) setSolving(false);
          });
      }, delay);
    },
    [live],
  );

  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    engine
      .get<MarketResponse>("/energy/market")
      .then((response) => !cancelled && setMarket(response))
      .catch(() => {});
    if (!touched.current) solve(0.5, "gas-boiler", 0);
    return () => {
      cancelled = true;
    };
  }, [ready, kind, solve]);

  useEffect(() => () => clearTimeout(timer.current), []);

  const ecoNow = useRef(eco);
  const heatNow = useRef(heat);
  ecoNow.current = eco;
  heatNow.current = heat;
  useEffect(() => {
    if (!ready || currencyCode === undefined) return;
    if (shownCode.current === undefined || shownCode.current === currencyCode) {
      shownCode.current = currencyCode;
      return;
    }
    shownCode.current = currencyCode;
    alternatives.current.clear();
    setAlternative(null);
    let cancelled = false;
    engine
      .get<MarketResponse>("/energy/market")
      .then((response) => !cancelled && setMarket(response))
      .catch(() => {});
    solve(ecoNow.current, heatNow.current, 0);
    return () => {
      cancelled = true;
    };
  }, [ready, currencyCode, solve]);

  const setEco = useCallback(
    (next: number) => {
      const snapped = Math.round(next * 10) / 10;
      touched.current = true;
      setEcoState(snapped);
      solve(snapped, heat, DEBOUNCE_MS);
    },
    [heat, solve],
  );

  const setHeat = useCallback(
    (next: HeatSource) => {
      touched.current = true;
      setHeatState(next);
      solve(eco, next, 0);
    },
    [eco, solve],
  );

  const apply = useCallback(() => {
    touched.current = true;
    clearTimeout(timer.current);
    const id = ++seq.current;
    setApplying(true);
    engine
      .post<PlanResponse>("/energy/plan/apply", { eco, heatSource: heat })
      .then((response) => {
        if (id !== seq.current) return;
        setPlan(response.plan);
        setError(null);
      })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "The plan could not be applied"))
      .finally(() => {
        setApplying(false);
        if (id === seq.current) setSolving(false);
      });
  }, [eco, heat]);

  return {
    plan,
    alternative: planMatches ? alternative : null,
    market,
    eco,
    heat,
    solving,
    applying,
    error,
    canApply: live && ready,
    canSwitchHeat: live && ready,
    setEco,
    setHeat,
    apply,
  };
}
