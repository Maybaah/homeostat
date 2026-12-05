import type { ViewId } from "@/app/views";
import type { Stage, StageTools } from "./stage";

export type TourSpot = { anchor: string; label: string };

export type TourPart = {
  view: ViewId;
  say: string;
  action?: string;
  spots: TourSpot[];
  stage?: Stage;
};

export type TourBeat = {
  id: string;
  title: string;
  parts: TourPart[];
};

// The mains splice follows switch-on events, so a kettle that is already on is switched off first.
// One spliced boil lasts about 80 s of twin time and the model lags 30 s: 4x keeps it on screen for 20 s.
async function boilKettle(s: StageTools): Promise<void> {
  await s.speed(4);
  await s.post("/twin/trigger", { kind: "appliance", appliance: "kettle", on: false }).catch(() => {});
  await s.post("/twin/trigger", { kind: "appliance", appliance: "kettle", on: true, durationS: 240, room: "kitchen" });
}

export const BEATS: TourBeat[] = [
  {
    id: "graph",
    title: "Home as a graph",
    parts: [
      {
        view: "home",
        say: "This is a bare house: seven rooms, no sensors, lights off. Nothing reacts and every room's IQ is zero. The floor plan is also a graph: a room is a node, a door is an edge.",
        action: "Press Graph, then Plan.",
        spots: [{ anchor: "home-morph", label: "Plan becomes graph" }],
        stage: async (s) => {
          await s.post("/home/reset", { preset: "bare" });
        },
      },
      {
        view: "home",
        say: "Everything a room gains unlocks a skill. Give the living room a motion sensor and a ceiling light: \"Lights follow people\" unlocks and the IQ ring climbs. The devices are simulated by the twin and badged synthetic.",
        action: "Press Sensing and pick Motion sensor, then Output and pick Ceiling light.",
        spots: [
          { anchor: "home-anatomy", label: "Inputs, skills, outputs" },
          { anchor: "home-house", label: "Pick a room" },
        ],
        stage: async (s) => {
          if (s.preset() !== "bare") await s.post("/home/reset", { preset: "bare" });
        },
      },
    ],
  },
  {
    id: "presence",
    title: "Who is where",
    parts: [
      {
        view: "home",
        say: "The same graph, standing up. Both floors as a live model: lit rooms glow, people walk through the doors as the home's belief moves, and a hollow figure marks where the twin says they really are.",
        action: "Drag the house to turn it, then press Explode floors to stack it.",
        spots: [{ anchor: "home-3d", label: "The same graph, standing up" }],
        stage: async (s) => {
          await s.post("/home/reset", { preset: "uk-terrace" });
          await s.scenario("morning-rush");
          await s.press('[data-tour="home-mode-3d"]').catch(() => {});
        },
      },
      {
        view: "home",
        say: "Fully equipped, the home keeps one belief per housemate. A filled marker is what the home believes, a hollow ring is the twin's ground truth, and the dashed arrow is the room someone is heading to, with its probability and ETA.",
        action: "Drag Ava into the kitchen and watch the belief catch up.",
        spots: [{ anchor: "home-house", label: "Belief filled, truth hollow" }],
        stage: async (s) => {
          await s.post("/home/reset", { preset: "uk-terrace" });
          await s.scenario("morning-rush");
        },
      },
      {
        view: "senses",
        say: "Bluetooth, thermal, motion, Wi-Fi, power and sound each vote for a room, and a filter over the room graph fuses them. The accuracy table is measured on the simulated twin day: all six together beat any single method.",
        action: "Switch Bluetooth off and watch the fused belief blur.",
        spots: [{ anchor: "senses-fusion", label: "Each method, then the fusion" }],
        stage: (s) => s.ensureEquipped(),
      },
    ],
  },
  {
    id: "conflict",
    title: "Preferences, context, conflict",
    parts: [
      {
        view: "people",
        say: "Ava likes it cool in a T-shirt, but tonight she wears a hoodie. Same person, different context: her ideal temperature shifts, and the room's fair target moves with it.",
        action: "On Ava's card switch hoodie to T-shirt and watch her ideal slide back.",
        spots: [
          { anchor: "people-context-shift", label: "Why the ideal moved" },
          { anchor: "people-conflict", label: "The compromise" },
        ],
        stage: async (s) => {
          await s.ensureEquipped();
          await s.press('[data-scenario="hoodie-day"]');
        },
      },
      {
        view: "people",
        say: "Ben loves bright light, Cleo gets migraines. Each curve is one person's dissatisfaction, the vertical line is the target that keeps the worst-off person least unhappy, and the ledger gives more weight next time to whoever gave way.",
        spots: [
          { anchor: "people-curves", label: "One curve per person, one fair target" },
          { anchor: "people-conflict", label: "The compromise" },
        ],
        stage: async (s) => {
          await s.ensureEquipped();
          await s.press('[data-scenario="light-conflict"]');
        },
      },
    ],
  },
  {
    id: "chat",
    title: "Chat calibration",
    parts: [
      {
        view: "people",
        say: "Nobody fills in a settings page. \"I'm too cold\" is parsed into who, which dimension, which way and how much, and nudges that person's preference vector for this room, clothing and hour. The badge says whether Gemini or the local parser read it.",
        action: "Pick Ava and press I'm too cold.",
        spots: [{ anchor: "people-chat", label: "Say how it feels" }],
        stage: async (s) => {
          await s.ensureEquipped();
          await s.press('[data-scenario="hoodie-day"]');
        },
      },
    ],
  },
  {
    id: "no-sensors",
    title: "No new sensors",
    parts: [
      {
        view: "senses",
        say: "Wi-Fi already fills the house. The model reads raw channel state and reports presence, activity and breathing rate. The CSI is public recorded data spliced to match the twin, and the skeleton is a pose prior for the detected activity, not regressed from the signal.",
        action: "Drag Ava into the living room on the small plan.",
        spots: [{ anchor: "senses-wifi", label: "Raw CSI to \"who, where, doing what\"" }],
        stage: async (s) => {
          await s.ensureEquipped();
          await s.scenario("kettle");
        },
      },
      {
        view: "senses",
        say: "One meter on the mains, no smart plugs. A seq2point network per appliance pulls the kettle out of the total, and the dashed line is the twin's truth to check it against. The model reads half a minute either side, so the kettle shows about ten seconds after it is switched on.",
        action: "Watch the kettle rise out of the mains total. Press Kettle to boil another.",
        spots: [{ anchor: "senses-power", label: "Mains total to one appliance" }],
        stage: async (s) => {
          await s.ensureEquipped();
          await boilKettle(s);
        },
      },
      {
        view: "metabolism",
        say: "The same estimate feeds the live Sankey: grid, gas and water on the left, appliances and rooms in the middle, people on the right. Give it ten seconds: the kettle becomes a new branch from the grid.",
        spots: [{ anchor: "sankey", label: "The kettle, live" }],
        stage: async (s) => {
          await boilKettle(s);
        },
      },
    ],
  },
  {
    id: "metabolism",
    title: "Metabolism",
    parts: [
      {
        view: "metabolism",
        say: "The day is planned as a MILP over 48 half-hours against real UK Octopus Agile prices, shown in złoty at the National Bank of Poland rate, and grid carbon intensity. Slide towards greenest: the dishwasher, the washing machine and the heating move, and the headline is the saving against the usual routine. Demand is a forecast, shown with its band.",
        action: "Move the eco slider, then read the headline.",
        spots: [{ anchor: "eco-slider", label: "Cheapest to greenest" }],
      },
    ],
  },
  {
    id: "hears",
    title: "A home that hears",
    parts: [
      {
        view: "hears",
        say: "Sound is classified in this tab by YAMNet with a small head trained on household clips. Audio never leaves the browser and speech frames are dropped. Pour water and the card reads water leak, kitchen. It is not perfect: its measured accuracy is on the page.",
        action: "Press Enable microphone and pour water, or press Or play running water.",
        spots: [{ anchor: "hears-spectrogram+hears-detection+hears-topk", label: "Hear it, then name it" }],
      },
      {
        view: "hears",
        say: "One microphone stands in for ten single-purpose sensors, and it can learn. Name a sound, record it five times, and it is detected from then on. Nothing is uploaded.",
        action: "Type a name and press Record example.",
        spots: [{ anchor: "hears-teach", label: "Teach a sound from five examples" }],
      },
    ],
  },
  {
    id: "extras",
    title: "Real hardware, and every process",
    parts: [
      {
        view: "hardware",
        say: "The same pipeline runs on real devices. This flow takes an ESP32 from wiring to live readings. With no board on the table, the simulators post to the same routes as the firmware and are badged synthetic.",
        action: "Press Run the simulators and copy the command.",
        spots: [{ anchor: "setup-flow", label: "From the box to live readings" }],
      },
      {
        view: "hardware",
        say: "A photo of the fridge becomes ingredients and dish ideas: Gemini through the Worker when a key is set, otherwise a local CLIP model with a bundled recipe set. The badge says which one answered.",
        action: "Press Upload a photo.",
        spots: [{ anchor: "fridge", label: "A photo becomes dinner ideas" }],
      },
      {
        view: "processes",
        say: "Every backend process, with its causes. Each module shows its status, its data source and a model card with measured metrics, and any action can be traced back to the raw signals that caused it.",
        action: "Open Trace explorer and click an Act event.",
        spots: [{ anchor: "pipeline-map", label: "Sense, infer, fuse, decide, act" }],
      },
    ],
  },
];

export const PART_COUNT = BEATS.reduce((sum, beat) => sum + beat.parts.length, 0);
