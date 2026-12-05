import type { ScenarioId, SensingMethod } from "@hackathon418/shared";
import { engine, useEngine } from "@/data";

export type StageTools = {
  post: (path: string, body?: unknown) => Promise<void>;
  patch: (path: string, body: unknown) => Promise<void>;
  scenario: (id: ScenarioId) => Promise<void>;
  speed: (speed: number) => Promise<void>;
  press: (selector: string) => Promise<void>;
  preset: () => string | null;
  ensureEquipped: () => Promise<void>;
};

export type Stage = (tools: StageTools) => Promise<void>;
export type StageOutcome = "none" | "setting" | "ready" | "skipped" | "failed";

const ALL_METHODS: SensingMethod[] = ["ble", "thermal", "motion", "csi", "nilm", "audio"];

class Cancelled extends Error {}

const sleep = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

async function until<T>(read: () => T | null | undefined, signal: AbortSignal, timeoutMs: number): Promise<T | null> {
  const deadline = performance.now() + timeoutMs;
  for (;;) {
    if (signal.aborted) throw new Cancelled();
    const value = read();
    if (value !== null && value !== undefined) return value;
    if (performance.now() > deadline) return null;
    await sleep(100);
  }
}

export async function runStage(stage: Stage | undefined, signal: AbortSignal): Promise<StageOutcome> {
  if (!stage) return "none";
  try {
    const kind = await until(() => engine.kind(), signal, 8000);
    if (kind !== "live") return "skipped";
    const guard = () => {
      if (signal.aborted) throw new Cancelled();
    };
    const preset = () => useEngine.getState().home?.preset ?? null;
    const tools: StageTools = {
      post: async (path, body) => {
        guard();
        await engine.post(path, body);
      },
      patch: async (path, body) => {
        guard();
        await engine.patch(path, body);
      },
      scenario: async (id) => {
        guard();
        await engine.control({ action: "scenario", scenario: id });
        await engine.control({ action: "play" });
      },
      speed: async (speed) => {
        guard();
        await engine.control({ action: "speed", speed });
      },
      press: async (selector) => {
        const button = await until(() => document.querySelector<HTMLButtonElement>(selector), signal, 6000);
        if (!button || button.disabled) throw new Error(`Nothing to press at ${selector}`);
        button.click();
      },
      preset,
      ensureEquipped: async () => {
        guard();
        await until(() => preset(), signal, 4000);
        if (preset() !== "uk-terrace") await engine.post("/home/reset", { preset: "uk-terrace" });
        const methods = useEngine.getState().methods;
        if (methods && ALL_METHODS.some((m) => methods[m] === false)) {
          await engine.patch("/presence/methods", { methods: Object.fromEntries(ALL_METHODS.map((m) => [m, true])) });
        }
      },
    };
    await stage(tools);
    return signal.aborted ? "none" : "ready";
  } catch (error) {
    if (error instanceof Cancelled || signal.aborted) return "none";
    return "failed";
  }
}
