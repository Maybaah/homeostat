import type { SkillCatalogResponse, SkillDefinition } from "@hackathon418/shared";
import { useCallback, useEffect, useState } from "react";
import { engine, useConnection, type HttpMethod } from "@/data";

export const REPLAY_REASON = "This is a recording. Start the engine to change the home.";

export function useSupports(method: HttpMethod, path: string): boolean {
  const { kind, status } = useConnection();
  return kind !== null && status !== "closed" && engine.supports(method, path);
}

export function useEngineAction(): { run: (action: () => Promise<unknown>) => Promise<boolean>; busy: boolean; error: string | null; clear: () => void } {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The engine did not accept that.");
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { run, busy, error, clear: useCallback(() => setError(null), []) };
}

let catalogCache: SkillDefinition[] | null = null;

export function useSkillCatalog(): SkillDefinition[] | null {
  const [catalog, setCatalog] = useState(catalogCache);
  const { kind } = useConnection();
  useEffect(() => {
    if (catalogCache || kind === null) return;
    let alive = true;
    engine
      .get<SkillCatalogResponse>("/home/skills/catalog")
      .then((response) => {
        catalogCache = response.skills;
        if (alive) setCatalog(response.skills);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [kind]);
  return catalog;
}
