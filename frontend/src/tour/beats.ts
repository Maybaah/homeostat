import type { ViewId } from "@/app/views";

export type TourBeat = {
  id: string;
  title: string;
  line: string;
  view: ViewId;
  run?: () => void | Promise<void>;
};

export const BEATS: TourBeat[] = [
  { id: "graph", title: "Home as a graph", line: "The floor plan becomes a graph. Each input a room gains unlocks a new skill.", view: "home" },
  { id: "presence", title: "Who is where", line: "Bluetooth, thermal, motion and Wi-Fi evidence fuse into one belief per person.", view: "home" },
  { id: "conflict", title: "Preferences and conflict", line: "Ava wears a hoodie, Ben loves light, Cleo does not. The room shows its maths.", view: "people" },
  { id: "chat", title: "Chat calibration", line: "\"I'm too cold\" nudges that person's preference vector, and the nudge is drawn.", view: "people" },
  { id: "no-sensors", title: "No new sensors", line: "Wi-Fi finds the person, and the mains signal finds the kettle.", view: "senses" },
  { id: "metabolism", title: "Metabolism", line: "The eco slider re-plans the day against real prices and grid carbon.", view: "metabolism" },
  { id: "hears", title: "A home that hears", line: "Pour water, drop a chair, teach a new sound from five examples.", view: "hears" },
  { id: "extras", title: "Real hardware", line: "The same pipeline fed by real devices, and a fridge photo that becomes dinner.", view: "hardware" },
];
