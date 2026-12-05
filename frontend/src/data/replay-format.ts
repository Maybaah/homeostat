import type { DataSource, EngineMessage } from "@hackathon418/shared";

export const REPLAY_BASE = "/replay";
export const REPLAY_MANIFEST = "manifest.json";

export type ReplayFrame = { at: number; msg: EngineMessage };

/**
 * `at` is seconds of sim time after `start`. Timeline files are arrays of ReplayFrame sorted by `at`.
 * `rest` keys are "<METHOD> <path with query>" or, for a request with a body,
 * "<METHOD> <path> <JSON of the body with sorted keys>"; values are file names next to the manifest.
 */
export type ReplayManifest = {
  version: 1;
  name: string;
  source: DataSource;
  start: string;
  durationS: number;
  speed: number;
  snapshot: string;
  timeline: string[];
  rest: Record<string, string>;
};

export function stableJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stableJson).join(",")}]`;
  if (value && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${stableJson(v)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}
