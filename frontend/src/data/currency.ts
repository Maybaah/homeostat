import type { CurrencyCode, CurrencyInfo, EnergySettings } from "@hackathon418/shared";
import { useEffect } from "react";
import { create } from "zustand";
import { GBP_TARIFF } from "@/lib/format";
import { useConnection, usePlan } from "./hooks";
import { engine } from "./runtime";

type CurrencyState = {
  currency: CurrencyInfo | null;
  available: CurrencyCode[];
  pending: boolean;
  error: string | null;
};

export const useCurrencyStore = create<CurrencyState>(() => ({
  currency: null,
  available: ["PLN", "GBP"],
  pending: false,
  error: null,
}));

const SETTINGS = "/energy/settings";

export const REPLAY_CURRENCY_REASON = "The recorded replay keeps the currency it was exported in. Switching needs the engine.";

export function noteCurrency(currency: CurrencyInfo | undefined): void {
  if (!currency) return;
  const now = useCurrencyStore.getState().currency;
  if (!now || now.code !== currency.code || now.rate !== currency.rate) useCurrencyStore.setState({ currency });
}

export async function setDisplayCurrency(code: CurrencyCode): Promise<void> {
  useCurrencyStore.setState({ pending: true, error: null });
  try {
    const settings = await engine.post<EnergySettings>(SETTINGS, { currency: code });
    useCurrencyStore.setState({ currency: settings.currency, available: settings.available, pending: false });
  } catch (cause) {
    useCurrencyStore.setState({ pending: false, error: cause instanceof Error ? cause.message : "Could not change the currency" });
  }
}

/** Keeps the store in step with the engine: settings on connect, then whatever currency pushed plans carry. */
export function useCurrencySync(): void {
  const { kind, status } = useConnection();
  const pushed = usePlan();
  useEffect(() => {
    if (kind === null || status !== "open" || !engine.supports("GET", SETTINGS)) return;
    let cancelled = false;
    engine
      .get<EnergySettings>(SETTINGS)
      .then((s) => {
        if (!cancelled) useCurrencyStore.setState({ currency: s.currency, available: s.available });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [kind, status]);
  useEffect(() => noteCurrency(pushed?.currency), [pushed]);
}

export type CurrencyControl = {
  currency: CurrencyInfo;
  available: CurrencyCode[];
  pending: boolean;
  error: string | null;
  canSwitch: boolean;
  reason: string | null;
  setCurrency: (code: CurrencyCode) => void;
};

export function useCurrency(): CurrencyControl {
  const { currency, available, pending, error } = useCurrencyStore();
  const { kind } = useConnection();
  const canSwitch = kind === "live" && engine.supports("POST", SETTINGS);
  return {
    currency: currency ?? GBP_TARIFF,
    available,
    pending,
    error,
    canSwitch,
    reason: canSwitch ? null : REPLAY_CURRENCY_REASON,
    setCurrency: (code) => void setDisplayCurrency(code),
  };
}
