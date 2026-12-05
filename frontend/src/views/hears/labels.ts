import type { DataSource, HomeEventKind, Severity } from "@hackathon418/shared";
import { BellRing, DoorClosed, Droplet, Droplets, GlassWater, PersonStanding, Refrigerator, Siren, Timer, WashingMachine, Coffee, type LucideIcon } from "lucide-react";
import type { MelSource, MicProblem } from "./audioSession";

export const BROWSER_SOURCE: DataSource = {
  kind: "browser",
  name: "this laptop's microphone",
  note: "Classified in this tab. The audio is never uploaded; only the label and its confidence go to the engine.",
};

export function melSource(mel: MelSource | null): DataSource | undefined {
  if (!mel) return undefined;
  if (mel.kind === "microphone") return BROWSER_SOURCE;
  if (mel.kind === "sample") return { kind: "dataset", name: `FSD50K eval clip ${mel.file}`, note: "A bundled held-out clip, played through the same path as the microphone." };
  return {
    kind: "dataset",
    name: `FSD50K eval clip ${mel.file}`,
    note: "A bundled example of the class the twin just reported. The twin replays the model's stored output on its own held-out clip, which is not sent to this page.",
  };
}

export const MIC_PROBLEM: Record<MicProblem, { title: string; body: string }> = {
  denied: { title: "The browser blocked the microphone", body: "Allow microphone access for this page in the address bar, then try again. Or play a bundled clip instead." },
  "no-device": { title: "No microphone found", body: "Plug one in or pick an input device in the system settings. The bundled clips work without one." },
  unsupported: { title: "This page cannot open a microphone", body: "Browsers only allow it on localhost or https. The bundled clips work without one." },
  failed: { title: "The microphone did not start", body: "Another app may be holding it. Close it and try again, or play a bundled clip." },
};

export type ReplacedSensor = { id: string; label: string; events: (HomeEventKind | "custom")[]; icon: LucideIcon };

export const REPLACED_SENSORS: ReplacedSensor[] = [
  { id: "leak", label: "Leak sensor", events: ["leak"], icon: Droplets },
  { id: "drip", label: "Dripping-tap sensor", events: ["drip"], icon: Droplet },
  { id: "door", label: "Door contact", events: ["door"], icon: DoorClosed },
  { id: "fall", label: "Fall detector", events: ["fall"], icon: PersonStanding },
  { id: "glass", label: "Glass-break sensor", events: ["glass"], icon: GlassWater },
  { id: "smoke", label: "Smoke-alarm listener", events: ["smoke"], icon: Siren },
  { id: "kettle", label: "Kettle status", events: ["kettle"], icon: Coffee },
  { id: "washing", label: "Washing-machine status", events: ["washing"], icon: WashingMachine },
  { id: "washing_done", label: "Cycle-finished alert", events: ["washing_done"], icon: Timer },
  { id: "fridge", label: "Fridge health monitor", events: ["fridge", "fridge_anomaly"], icon: Refrigerator },
  { id: "custom", label: "Anything you teach it", events: ["custom"], icon: BellRing },
];

export const SEVERITY_WORD: Record<Severity, string> = { info: "Noted", warning: "Warning", alert: "Alert" };

export function prettyClass(id: string): string {
  const text = id.replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}
