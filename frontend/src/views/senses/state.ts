import type { SensingMethod } from "@hackathon418/shared";
import { create } from "zustand";
import { engine, useConnection, type HttpMethod } from "@/data";
import { createTimeCursor } from "@/primitives";

/** The instant under the pointer, shared by the Wi-Fi heatmap, the mains trace and the appliance trace. */
export const sensesCursor = createTimeCursor();

export const REPLAY_REASON = "This is a recording. Start the engine to change the home.";

export function useSupports(method: HttpMethod, path: string): boolean {
  const { kind, status } = useConnection();
  return kind !== null && status !== "closed" && engine.supports(method, path);
}

type SensesState = {
  person: string | null;
  csiRoom: string | null;
  appliance: string | null;
  viewMethod: SensingMethod | null;
  setViewMethod: (method: SensingMethod | null) => void;
  setPerson: (person: string) => void;
  setCsiRoom: (room: string) => void;
  setAppliance: (appliance: string | null) => void;
};

export const useSenses = create<SensesState>((set) => ({
  person: null,
  csiRoom: null,
  appliance: null,
  viewMethod: null,
  setViewMethod: (viewMethod) => set({ viewMethod }),
  setPerson: (person) => set({ person }),
  setCsiRoom: (csiRoom) => set({ csiRoom }),
  setAppliance: (appliance) => set({ appliance }),
}));

export function pretty(id: string): string {
  const text = id.replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}
