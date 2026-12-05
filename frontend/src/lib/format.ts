const TIME = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const TIME_SHORT = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", hour12: false });
const DAY = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });

type TimeInput = string | number | Date;

export const formatClock = (t: TimeInput): string => TIME.format(new Date(t));
export const formatClockShort = (t: TimeInput): string => TIME_SHORT.format(new Date(t));
export const formatDay = (t: TimeInput): string => DAY.format(new Date(t));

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
