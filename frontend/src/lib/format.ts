import type { CurrencyInfo } from "@hackathon418/shared";

const TIME = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const TIME_SHORT = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", hour12: false });
const DAY = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });

type TimeInput = string | number | Date;

const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i;

// The engine sends twin time as a naive ISO string (the demo day's wall clock). Reading it as UTC and
// formatting in UTC shows those digits unchanged, whatever zone the browser is in.
export function parseTime(t: TimeInput): number {
  if (typeof t === "number") return t;
  if (t instanceof Date) return t.getTime();
  return Date.parse(t.includes("T") && !HAS_ZONE.test(t) ? `${t}Z` : t);
}

export const toEngineTime = (ms: number): string => new Date(ms).toISOString().slice(0, 19);

export const formatClock = (t: TimeInput): string => TIME.format(parseTime(t));
export const formatClockShort = (t: TimeInput): string => TIME_SHORT.format(parseTime(t));
export const formatDay = (t: TimeInput): string => DAY.format(parseTime(t));

export function formatNumber(value: number, digits = 0): string {
  return value.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function formatPower(watts: number): { value: string; unit: string } {
  if (Math.abs(watts) >= 1000) return { value: (watts / 1000).toFixed(2), unit: "kW" };
  return { value: Math.round(watts).toString(), unit: "W" };
}

export function formatCount(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 10_000) return `${Math.round(value / 1000)}k`;
  return formatNumber(value);
}

export function formatLatency(ms: number): string {
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  if (ms >= 10) return `${Math.round(ms)} ms`;
  return `${ms.toFixed(1)} ms`;
}

export const GBP_TARIFF: CurrencyInfo = {
  code: "GBP",
  symbol: "£",
  minor: "p",
  unitPrice: "p/kWh",
  rate: 1,
  rateDate: "",
  base: "GBP",
  source: { kind: "synthetic", name: "Tariff currency, no conversion" },
};

const NBSP = " ";
const MINUS = "−";

function fixed(value: number, digits: number, cur: CurrencyInfo): string {
  const s = Math.abs(value).toFixed(digits);
  return cur.code === "PLN" ? s.replace(".", ",") : s;
}

function sign(value: number, signed: boolean, digits: number): string {
  if (Number(Math.abs(value).toFixed(digits)) === 0) return "";
  if (value < 0) return MINUS;
  return signed ? "+" : "";
}

export type MoneyOptions = { signed?: boolean; digits?: number };

export function formatMoney(amount: number, cur: CurrencyInfo = GBP_TARIFF, { signed = false, digits = 2 }: MoneyOptions = {}): string {
  const sg = sign(amount, signed, digits);
  return cur.code === "PLN" ? `${sg}${fixed(amount, digits, cur)}${NBSP}${cur.symbol}` : `${sg}${cur.symbol}${fixed(amount, digits, cur)}`;
}

export function unitPriceParts(pricePerKwh: number, cur: CurrencyInfo = GBP_TARIFF): { value: string; unit: string } {
  if (cur.code === "PLN") return { value: fixed(pricePerKwh, 2, cur), unit: cur.unitPrice };
  return { value: fixed(pricePerKwh * 100, 1, cur), unit: cur.unitPrice };
}

export function formatUnitPrice(pricePerKwh: number, cur: CurrencyInfo = GBP_TARIFF): string {
  const { value, unit } = unitPriceParts(pricePerKwh, cur);
  return cur.code === "PLN" ? `${value}${NBSP}${unit}` : `${value}${unit}`;
}

export function formatMoneyRate(amountPerHour: number, cur: CurrencyInfo = GBP_TARIFF): string {
  return `${formatMoney(amountPerHour, cur)}/h`;
}

export function moneyParts(amount: number, cur: CurrencyInfo = GBP_TARIFF, digits = 2): { value: string; unit: string } {
  if (cur.code === "PLN") return { value: `${sign(amount, false, digits)}${fixed(amount, digits, cur)}`, unit: cur.symbol };
  return { value: formatMoney(amount, cur, { digits }), unit: "" };
}

export function formatRate(cur: CurrencyInfo): string {
  return `1 ${cur.base} = ${cur.rate.toString().replace(".", ",")}${NBSP}${cur.symbol}`;
}

export function currencySourceLine(cur: CurrencyInfo = GBP_TARIFF): string {
  if (cur.code === cur.base) return "Octopus Agile (UK) prices, shown in £, the tariff's own currency";
  return `Octopus Agile (UK) prices, shown in ${cur.symbol} at the NBP rate of ${cur.rateDate}: ${formatRate(cur)}`;
}
