import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type {
  ApplianceEstimate,
  AudioEvent,
  ComfortDecision,
  CsiWindow,
  DataSource,
  DayPlan,
  EngineMessage,
  FlowGraph,
  HardwareDevice,
  HomeState,
  MarketResponse,
  ModuleInfo,
  Person,
  PersonTruth,
  PlanSlot,
  PresenceBelief,
  Room,
  RoomDynamics,
  RoomInput,
  RoomIntelligence,
  RoomOutput,
  SensingMethod,
  Skill,
  Tick,
  TraceEvent,
  TraceStage,
} from "@hackathon418/shared";
import type { ReplayFrame, ReplayManifest } from "../src/data/replay-format.ts";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "replay");
const START = Date.parse("2026-03-12T07:30:00.000Z");
const DURATION_S = 120;
const FIXTURE: DataSource = { kind: "synthetic", name: "Frontend fixture" };
const FIXTURE_NOTE = "Hand-made by frontend/scripts/make-replay-fixture.ts. Not measured, not a model output.";

let seed = 418;
function random(): number {
  seed = (seed * 1664525 + 1013904223) >>> 0;
  return seed / 4294967296;
}
const noise = (amount: number): number => (random() - 0.5) * 2 * amount;
const round = (value: number, digits = 2): number => Number(value.toFixed(digits));
const iso = (at: number): string => new Date(START + at * 1000).toISOString();

const rooms: Room[] = [
  { id: "hall", name: "Hall", kind: "hall", floor: 0, plan: { x: 0, y: 0, w: 2, h: 6.5 } },
  { id: "living", name: "Living room", kind: "living", floor: 0, plan: { x: 2, y: 0, w: 4.5, h: 3.6 } },
  { id: "kitchen", name: "Kitchen", kind: "kitchen", floor: 0, plan: { x: 2, y: 3.6, w: 4.5, h: 2.9 } },
  { id: "landing", name: "Landing", kind: "landing", floor: 1, plan: { x: 0, y: 0, w: 2, h: 4.2 } },
  { id: "bedroom", name: "Bedroom", kind: "bedroom", floor: 1, plan: { x: 2, y: 0, w: 4.5, h: 3.6 } },
  { id: "study", name: "Study", kind: "study", floor: 1, plan: { x: 2, y: 3.6, w: 3, h: 2.9 } },
  { id: "bathroom", name: "Bathroom", kind: "bathroom", floor: 1, plan: { x: 0, y: 4.2, w: 2, h: 2.3 } },
];

const edges: HomeState["edges"] = [
  ["hall", "living", "door"],
  ["hall", "kitchen", "door"],
  ["living", "kitchen", "door"],
  ["hall", "landing", "stairs"],
  ["landing", "bedroom", "door"],
  ["landing", "study", "door"],
  ["landing", "bathroom", "door"],
].map(([a, b, via]) => ({ id: `${a}-${b}`, a, b, via: via as "door" | "stairs" }));

function person(id: string, name: string, color: string, tempC: number, light: number, volume: number, clothing: Person["clothing"]): Person {
  return {
    id,
    name,
    color,
    carries: id === "ava" ? ["phone", "watch"] : ["phone"],
    clothing,
    prefs: {
      latent: Array.from({ length: 8 }, () => round(noise(1))),
      summary: { tempC, light, volume },
      confidence: round(0.55 + random() * 0.3),
      updates: [],
    },
  };
}

const people: Person[] = [
  person("ava", "Ava", "#7ab22c", 20.5, 0.6, 0.35, { label: "Hoodie", clo: 0.96 }),
  person("ben", "Ben", "#35afc9", 21.5, 0.9, 0.5, { label: "T-shirt", clo: 0.5 }),
  person("cleo", "Cleo", "#9674e1", 22, 0.3, 0.2, { label: "Jumper", clo: 0.74 }),
];

const methods: Record<SensingMethod, boolean> = { ble: true, thermal: true, motion: true, csi: true, nilm: true, audio: true };

type Stay = { from: number; room: string; activity: string };
const schedule: Record<string, Stay[]> = {
  ava: [
    { from: 0, room: "kitchen", activity: "making tea" },
    { from: 84, room: "living", activity: "sitting" },
  ],
  ben: [
    { from: 0, room: "bedroom", activity: "getting dressed" },
    { from: 30, room: "landing", activity: "walking" },
    { from: 36, room: "hall", activity: "walking" },
    { from: 44, room: "kitchen", activity: "standing" },
  ],
  cleo: [
    { from: 0, room: "bathroom", activity: "showering" },
    { from: 96, room: "landing", activity: "walking" },
    { from: 102, room: "bedroom", activity: "getting dressed" },
  ],
};

function stayAt(id: string, at: number): Stay {
  const stays = schedule[id];
  let current = stays[0];
  for (const stay of stays) if (stay.from <= at) current = stay;
  return current;
}

function nextStay(id: string, at: number): Stay | undefined {
  return schedule[id].find((stay) => stay.from > at);
}

const kettleOn = (at: number): boolean => at >= 12 && at < 72;
const showerOn = (at: number): boolean => at < 90;

function beliefFor(p: Person, at: number): PresenceBelief {
  const stay = stayAt(p.id, at);
  const next = nextStay(p.id, at);
  const settling = Math.min(1, (at - stay.from) / 6);
  const certainty = 0.5 + 0.44 * settling;
  const neighbours = edges.flatMap((edge) => (edge.a === stay.room ? [edge.b] : edge.b === stay.room ? [edge.a] : []));
  const probs: Record<string, number> = {};
  for (const room of rooms) probs[room.id] = 0.004;
  probs[stay.room] = certainty;
  const rest = 1 - certainty - 0.004 * (rooms.length - 1 - neighbours.length);
  for (const room of neighbours) probs[room] = rest / neighbours.length;
  for (const key of Object.keys(probs)) probs[key] = round(probs[key], 3);

  const spread = (focus: number): Record<string, number> => {
    const out: Record<string, number> = {};
    for (const room of rooms) out[room.id] = round(room.id === stay.room ? focus : (1 - focus) / (rooms.length - 1), 3);
    return out;
  };
  const belief: PresenceBelief = {
    person: p.id,
    room: stay.room,
    probs,
    perMethod: {
      ble: { probs: spread(0.55 + noise(0.05)), weight: 0.3, enabled: true },
      thermal: { probs: spread(0.4 + noise(0.05)), weight: 0.15, enabled: true },
      motion: { probs: spread(0.45 + noise(0.05)), weight: 0.15, enabled: true },
      csi: { probs: spread(stay.room === "kitchen" ? 0.82 : 0.3), weight: 0.3, enabled: true },
      nilm: { probs: spread(kettleOn(at) && stay.room === "kitchen" ? 0.7 : 0.2), weight: 0.05, enabled: true },
      audio: { probs: spread(stay.room === "bathroom" && showerOn(at) ? 0.75 : 0.2), weight: 0.05, enabled: true },
    },
    activity: { label: stay.activity, confidence: round(0.7 + 0.2 * settling), via: stay.room === "kitchen" ? "csi" : "motion" },
    truthRoom: stay.room,
  };
  if (next && next.from - at < 12) {
    belief.headingTo = { room: next.room, prob: round(0.4 + 0.5 * (1 - (next.from - at) / 12)), etaS: round(next.from - at, 1) };
  }
  if (at - stay.from < 2 && stay.from > 0) {
    const previous = stayAt(p.id, stay.from - 1);
    belief.room = previous.room;
  }
  return belief;
}

function truthFor(p: Person, at: number): PersonTruth {
  const stay = stayAt(p.id, at);
  return {
    person: p.id,
    room: stay.room,
    activity: stay.activity,
    posture: stay.activity === "sitting" ? "sitting" : "standing",
    clothing: p.clothing,
    since: iso(stay.from),
  };
}

function dynamicsAt(at: number): RoomDynamics[] {
  return rooms.map((room, i) => {
    const occupancy = people.filter((p) => stayAt(p.id, at).room === room.id).length;
    const base = [18.2, 20.4, 19.6, 18.4, 19.1, 19.8, 22.6][i];
    return {
      room: room.id,
      tempC: round(base + at * 0.004 * (occupancy > 0 ? 1.5 : 0.4) + noise(0.03)),
      humidity: round((room.id === "bathroom" && showerOn(at) ? 68 + at * 0.1 : 46) + noise(0.4), 1),
      lux: round(occupancy > 0 ? 260 + noise(8) : 40 + noise(3)),
      noiseDb: round((room.id === "kitchen" && kettleOn(at) ? 58 : occupancy > 0 ? 42 : 31) + noise(1.5), 1),
      powerW: round(room.id === "kitchen" ? (kettleOn(at) ? 2990 : 95) + noise(12) : occupancy > 0 ? 30 + noise(4) : 4),
      occupancy,
    };
  });
}

function inputsAt(at: number): RoomInput[] {
  const dynamics = dynamicsAt(at);
  const inputs: RoomInput[] = [];
  for (const room of rooms) {
    const d = dynamics.find((x) => x.room === room.id)!;
    inputs.push(
      { id: `${room.id}-temp`, room: room.id, kind: "temperature", label: "Air temperature", value: d.tempC, unit: "°C", source: FIXTURE },
      { id: `${room.id}-motion`, room: room.id, kind: "motion", method: "motion", label: "Motion", value: d.occupancy > 0, confidence: 0.8, source: FIXTURE },
      { id: `${room.id}-ble`, room: room.id, kind: "ble", method: "ble", label: "Bluetooth scanner", value: d.occupancy, unit: "beacons", confidence: 0.7, source: FIXTURE },
    );
  }
  inputs.push(
    { id: "kitchen-csi", room: "kitchen", kind: "csi", method: "csi", label: "Wi-Fi link router to plug", value: stayAt("ava", at).room === "kitchen" ? "walking" : "empty", confidence: 0.91, source: FIXTURE },
    { id: "kitchen-power", room: "kitchen", kind: "power", method: "nilm", label: "Mains meter", value: dynamics[2].powerW, unit: "W", source: FIXTURE },
    { id: "kitchen-mic", room: "kitchen", kind: "microphone", method: "audio", label: "Laptop microphone", value: kettleOn(at) ? "kettle boiling" : "quiet", confidence: 0.88, source: FIXTURE },
    { id: "bathroom-water", room: "bathroom", kind: "water", label: "Hot water flow", value: showerOn(at) ? 8.5 : 0, unit: "l/min", source: FIXTURE },
  );
  return inputs;
}

function outputsAt(at: number): RoomOutput[] {
  const dynamics = dynamicsAt(at);
  const outputs: RoomOutput[] = [];
  for (const room of rooms) {
    const occupied = dynamics.find((d) => d.room === room.id)!.occupancy > 0;
    outputs.push({
      id: `${room.id}-light`,
      room: room.id,
      kind: "light",
      label: "Ceiling light",
      on: occupied,
      level: occupied ? 0.7 : 0,
      mode: "auto",
      reasonTraceId: occupied ? "tr-0005" : undefined,
    });
    if (room.kind !== "hall" && room.kind !== "landing") {
      outputs.push({
        id: `${room.id}-heating`,
        room: room.id,
        kind: "heating",
        label: "Radiator valve",
        on: occupied,
        target: occupied ? 20.5 : 17,
        unit: "°C",
        mode: "auto",
      });
    }
  }
  return outputs;
}

function skill(id: string, label: string, description: string, requires: string[], unlocked: boolean, active: boolean): Skill {
  return { id, label, description, requires, missing: unlocked ? [] : requires.slice(-1), unlocked, active };
}

const intelligence: RoomIntelligence[] = rooms.map((room, i) => {
  const rich = room.id === "kitchen" || room.id === "living";
  const skills = [
    skill("lights-follow", "Lights follow people", "Turns the light on when someone is believed to be here.", ["presence", "light"], true, true),
    skill("personal", "Personal preferences", "Uses the preference vector of whoever is in the room.", ["presence", "identity"], true, i % 2 === 0),
    skill("pre-warm", "Pre-warm the next room", "Starts heating the room a person is heading to.", ["adjacency", "heating"], rich, false),
    skill("appliance-activity", "Activity from appliances", "Reads what people do from the mains signal.", ["power meter"], room.id === "kitchen", room.id === "kitchen"),
    skill("alerts", "Leak and fall alerts", "Listens for running water and impacts.", ["microphone"], room.id === "kitchen", false),
  ];
  const unlocked = skills.filter((s) => s.unlocked).length;
  return { room: room.id, iq: Math.round((unlocked / skills.length) * 100 * 0.82), skills, observations: 120 + i * 37, calibration: 0.82 };
});

function comfortDecisions(): ComfortDecision[] {
  return [
    {
      room: "kitchen",
      dimension: "temperature",
      target: 20.9,
      unit: "°C",
      method: "compromise",
      perPerson: [
        { person: "ava", ideal: 19.8, tolerance: 1.4, weight: 1, dissatisfaction: 0.31, contextShift: { reason: "Hoodie (0.96 clo)", delta: -0.7 } },
        { person: "ben", ideal: 21.9, tolerance: 1.2, weight: 1, dissatisfaction: 0.33 },
      ],
      explanation: "Ava wears a hoodie, so her ideal drops by 0.7 °C. 20.9 °C leaves both about equally far from their ideal.",
      traceId: "tr-0012",
      source: FIXTURE,
    },
    {
      room: "kitchen",
      dimension: "light",
      target: 0.72,
      unit: "",
      method: "compromise",
      perPerson: [
        { person: "ava", ideal: 0.6, tolerance: 0.2, weight: 1, dissatisfaction: 0.28 },
        { person: "ben", ideal: 0.9, tolerance: 0.25, weight: 1, dissatisfaction: 0.3 },
      ],
      explanation: "Ben likes it bright, Ava moderate. 72% keeps the larger dissatisfaction as small as possible.",
      traceId: "tr-0013",
      source: FIXTURE,
    },
    {
      room: "bathroom",
      dimension: "temperature",
      target: 22,
      unit: "°C",
      method: "single",
      perPerson: [{ person: "cleo", ideal: 22, tolerance: 1, weight: 1, dissatisfaction: 0 }],
      explanation: "Only Cleo is here, so the room follows her.",
      traceId: "tr-0014",
      source: FIXTURE,
    },
  ];
}

const modules: ModuleInfo[] = [
  { id: "presence.fusion", area: "presence", label: "Presence fusion (HMM)", kind: "algorithm", description: "Per-person Bayesian filter over the room graph.", status: "stub", source: FIXTURE, stats: { calls: 1840, avgLatencyMs: 0.6, lastRunAt: iso(0) } },
  { id: "csi.activity", area: "csi", label: "CSI activity classifier", kind: "model", description: "Classifies activity from Wi-Fi channel state.", status: "stub", source: FIXTURE, stats: { calls: 92, avgLatencyMs: 4.1, lastRunAt: iso(0) } },
  { id: "nilm.seq2point", area: "nilm", label: "NILM seq2point", kind: "model", description: "Separates appliances from the mains total.", status: "stub", source: FIXTURE, stats: { calls: 120, avgLatencyMs: 2.3, lastRunAt: iso(0) } },
  { id: "comfort.resolver", area: "comfort", label: "Comfort resolver", kind: "algorithm", description: "Picks the target that minimises the largest weighted dissatisfaction.", status: "stub", source: FIXTURE, stats: { calls: 14, avgLatencyMs: 0.2 } },
  { id: "energy.milp", area: "energy", label: "Day planner (MILP)", kind: "algorithm", description: "Shifts flexible loads against price and carbon.", status: "stub", source: FIXTURE, stats: { calls: 1, avgLatencyMs: 310 } },
  { id: "twin.day", area: "twin", label: "Twin day simulator", kind: "simulator", description: "Drives people, appliances and taps.", status: "stub", source: FIXTURE, stats: { calls: 240, avgLatencyMs: 0.1 } },
];

const hardware: HardwareDevice[] = [
  { id: "sim-ble-1", kind: "ble-scanner", label: "Hall scanner", room: "hall", status: "online", firstSeen: iso(0), lastSeen: iso(0), readings: 412, lastReading: { beacon: "ava-watch", rssi: -61 }, firmware: "sim 0.1", source: FIXTURE },
  { id: "sim-cam-1", kind: "esp32-cam", label: "Fridge camera", room: "kitchen", status: "pending", firstSeen: null, lastSeen: null, readings: 0, source: FIXTURE },
];

function csiWindow(at: number, n: number): CsiWindow {
  const occupied = stayAt("ava", at).room === "kitchen" || stayAt("ben", at).room === "kitchen";
  const walking = occupied && (at < 12 || (at > 44 && at < 52) || at > 72);
  const subcarriers = 24;
  const samples = 32;
  const amplitude: number[][] = [];
  for (let s = 0; s < subcarriers; s += 1) {
    const row: number[] = [];
    const base = 0.45 + 0.25 * Math.sin(s / 3.2) + 0.1 * Math.cos(s / 1.3);
    for (let i = 0; i < samples; i += 1) {
      const phase = at * 2 + i / 5;
      const motion = walking ? 0.22 * Math.sin(phase * 1.7 + s / 4) * Math.sin(phase / 2.3) : occupied ? 0.04 * Math.sin(phase * 0.6 + s / 9) : 0;
      row.push(round(Math.min(1, Math.max(0, base + motion + noise(walking ? 0.05 : 0.015))), 3));
    }
    amplitude.push(row);
  }
  const label = !occupied ? "empty" : walking ? "walking" : "standing";
  const confidence = round(0.84 + noise(0.06));
  const others = ["empty", "walking", "standing", "sitting", "falling"].filter((a) => a !== label);
  const probs: Record<string, number> = { [label]: confidence };
  for (const other of others) probs[other] = round((1 - confidence) / others.length, 3);
  const breathing = Array.from({ length: 64 }, (_, i) => round(Math.sin((at + i / 8) * 2 * Math.PI * 0.26) * 0.8 + noise(0.08), 3));
  return {
    id: `csi-${String(n).padStart(4, "0")}`,
    t: iso(at),
    room: "kitchen",
    link: "router to kitchen plug",
    subcarriers,
    samples,
    sampleRateHz: 16,
    amplitude,
    inference: {
      presence: { occupied, prob: round(occupied ? 0.96 + noise(0.02) : 0.06 + noise(0.02)) },
      activity: { label, confidence, probs },
      breathing: occupied && !walking ? { bpm: round(15.6 + noise(0.4), 1), confidence: 0.71, trace: breathing, sampleRateHz: 8, source: FIXTURE } : undefined,
      pose: occupied
        ? {
            kind: "prior",
            label,
            keypoints: [
              { name: "head", x: 0.5, y: 0.12 },
              { name: "neck", x: 0.5, y: 0.24 },
              { name: "left hand", x: 0.34, y: 0.5 },
              { name: "right hand", x: 0.66, y: 0.5 },
              { name: "hip", x: 0.5, y: 0.56 },
              { name: "left foot", x: 0.42, y: 0.94 },
              { name: "right foot", x: 0.58, y: 0.94 },
            ],
            edges: [[0, 1], [1, 2], [1, 3], [1, 4], [4, 5], [4, 6]],
            source: FIXTURE,
          }
        : undefined,
      model: "csi.activity (stub)",
      latencyMs: round(3.8 + noise(0.6), 1),
    },
    truth: { activity: label, person: occupied ? "ava" : undefined },
    source: FIXTURE,
  };
}

function powerFrame(at: number) {
  const ramp = Math.min(1, Math.max(0, (at - 12) / 2));
  const kettle = kettleOn(at) ? Math.max(0, 2900 * ramp + noise(20)) : 0;
  const fridge = Math.sin(at / 9) > 0.2 ? 92 + noise(3) : 3;
  const shower = showerOn(at) ? 0 : 0;
  const base = 148 + noise(6);
  const total = kettle + fridge + shower + base;
  const lag = (truth: number, error: number): number => Math.max(0, truth * (1 - error) + noise(truth * 0.03));
  const appliances: ApplianceEstimate[] = [
    { id: "kettle", label: "Kettle", room: "kitchen", estimateW: round(lag(kettle, 0.04)), truthW: round(kettle), on: kettle > 500, confidence: kettle > 500 ? 0.95 : 0.9, source: FIXTURE },
    { id: "fridge", label: "Fridge", room: "kitchen", estimateW: round(lag(fridge, 0.12)), truthW: round(fridge), on: fridge > 40, confidence: 0.78, source: FIXTURE },
    { id: "washing_machine", label: "Washing machine", room: "kitchen", estimateW: 0, truthW: 0, on: false, confidence: 0.93, source: FIXTURE },
  ];
  const estimated = appliances.reduce((sum, a) => sum + a.estimateW, 0);
  return {
    t: iso(at),
    aggregateW: round(total),
    residualW: round(Math.max(0, total - estimated)),
    appliances,
    truth: { totalW: round(total), perAppliance: { kettle: round(kettle), fridge: round(fridge), washing_machine: 0 } },
    model: "nilm.seq2point (stub)",
    source: FIXTURE,
  };
}

function flows(at: number): FlowGraph {
  const frame = powerFrame(at);
  const kettle = frame.truth.perAppliance.kettle;
  const fridge = frame.truth.perAppliance.fridge;
  const other = round(frame.aggregateW - kettle - fridge);
  const boilerGas = showerOn(at) ? 14200 : 5200;
  const showerHeat = showerOn(at) ? 9000 : 0;
  const radiators = boilerGas * 0.88 - showerHeat;
  const water = showerOn(at) ? 8.5 : 0.4;
  return {
    t: iso(at),
    nodes: [
      { id: "grid", label: "Grid", kind: "source", carrier: "electricity" },
      { id: "gas", label: "Gas main", kind: "source", carrier: "gas" },
      { id: "mains-water", label: "Water main", kind: "source", carrier: "water" },
      { id: "electricity", label: "Electricity", kind: "carrier", carrier: "electricity" },
      { id: "boiler", label: "Boiler", kind: "appliance", carrier: "heat" },
      { id: "kettle", label: "Kettle", kind: "appliance", carrier: "electricity" },
      { id: "fridge", label: "Fridge", kind: "appliance", carrier: "electricity" },
      { id: "other", label: "Lights and standby", kind: "appliance", carrier: "electricity" },
      { id: "shower", label: "Shower", kind: "appliance", carrier: "water" },
      { id: "radiators", label: "Radiators", kind: "appliance", carrier: "heat" },
      { id: "kitchen", label: "Kitchen", kind: "room" },
      { id: "bathroom", label: "Bathroom", kind: "room" },
      { id: "living", label: "Living room", kind: "room" },
    ],
    links: [
      { source: "grid", target: "electricity", value: frame.aggregateW, unit: "W", carrier: "electricity" as const },
      { source: "electricity", target: "kettle", value: kettle, unit: "W", carrier: "electricity" as const },
      { source: "electricity", target: "fridge", value: fridge, unit: "W", carrier: "electricity" as const },
      { source: "electricity", target: "other", value: other, unit: "W", carrier: "electricity" as const },
      { source: "kettle", target: "kitchen", value: kettle, unit: "W", carrier: "electricity" as const },
      { source: "fridge", target: "kitchen", value: fridge, unit: "W", carrier: "electricity" as const },
      { source: "other", target: "living", value: other, unit: "W", carrier: "electricity" as const },
      { source: "gas", target: "boiler", value: boilerGas, unit: "W", carrier: "gas" as const },
      { source: "boiler", target: "shower", value: showerHeat, unit: "W", carrier: "heat" as const },
      { source: "boiler", target: "radiators", value: round(radiators), unit: "W", carrier: "heat" as const },
      { source: "radiators", target: "kitchen", value: round(radiators * 0.4), unit: "W", carrier: "heat" as const },
      { source: "radiators", target: "living", value: round(radiators * 0.6), unit: "W", carrier: "heat" as const },
      { source: "shower", target: "bathroom", value: showerHeat, unit: "W", carrier: "heat" as const },
      { source: "mains-water", target: "shower", value: water, unit: "l/min", carrier: "water" as const },
    ].filter((link) => link.value > 0),
    source: FIXTURE,
  };
}

function market(): MarketResponse {
  const slots = Array.from({ length: 48 }, (_, i) => {
    const hour = i / 2;
    const peak = Math.exp(-((hour - 18) ** 2) / 5) * 22 + Math.exp(-((hour - 8) ** 2) / 4) * 9;
    return {
      start: new Date(Date.parse("2026-03-12T00:00:00.000Z") + i * 1800_000).toISOString(),
      priceP: round(12 + peak + noise(1.2), 1),
      carbonG: Math.round(120 + peak * 6 - Math.exp(-((hour - 13) ** 2) / 8) * 60 + noise(8)),
    };
  });
  return { date: "2026-03-12", region: "London", slots, priceSource: FIXTURE, carbonSource: FIXTURE };
}

function plan(slots: MarketResponse["slots"], eco: number): DayPlan {
  const planSlots: PlanSlot[] = slots.map((slot, i) => {
    const hour = i / 2;
    const baseline = 0.25 + Math.exp(-((hour - 18.5) ** 2) / 3) * 1.6 + Math.exp(-((hour - 7.75) ** 2) / 1.5) * 1.1;
    const shifted = 0.25 + Math.exp(-((hour - 18.5) ** 2) / 3) * (1.6 - 0.9 * (0.4 + 0.6 * eco)) + Math.exp(-((hour - 7.75) ** 2) / 1.5) * 1.1 + Math.exp(-((hour - 13.5) ** 2) / 2) * 0.9 * (0.4 + 0.6 * eco);
    return { ...slot, baselineKw: round(baseline), plannedKw: round(shifted) };
  });
  const cost = (key: "baselineKw" | "plannedKw") => planSlots.reduce((sum, s) => sum + (s[key] * 0.5 * s.priceP) / 100, 0);
  const carbon = (key: "baselineKw" | "plannedKw") => planSlots.reduce((sum, s) => sum + (s[key] * 0.5 * s.carbonG) / 1000, 0);
  const savings = {
    baselineCostGbp: round(cost("baselineKw")),
    plannedCostGbp: round(cost("plannedKw")),
    baselineCarbonKg: round(carbon("baselineKw")),
    plannedCarbonKg: round(carbon("plannedKw")),
    costGbp: round(cost("baselineKw") - cost("plannedKw")),
    carbonKg: round(carbon("baselineKw") - carbon("plannedKw")),
  };
  return {
    id: `plan-eco-${eco.toFixed(1)}`,
    date: "2026-03-12",
    eco,
    slots: planSlots,
    loads: [
      { appliance: "washing_machine", label: "Washing machine", baselineStart: "2026-03-12T18:00:00.000Z", plannedStart: "2026-03-12T13:00:00.000Z", durationMin: 90, kwh: 0.9, flexible: true },
      { appliance: "dishwasher", label: "Dishwasher", baselineStart: "2026-03-12T19:30:00.000Z", plannedStart: "2026-03-12T23:30:00.000Z", durationMin: 120, kwh: 1.2, flexible: true },
    ],
    heating: ["living", "kitchen", "bedroom"].map((room) => ({
      room,
      baselineC: slots.map((_, i) => (i >= 14 && i < 18) || (i >= 32 && i < 46) ? 21 : 18),
      plannedC: slots.map((_, i) => (i >= 13 && i < 17) || (i >= 34 && i < 45) ? 20.5 : 17),
    })),
    savings,
    solver: { name: "fixture", status: "not solved", timeMs: 0, variables: 0, constraints: 0, objective: 0 },
    headline: `Today: -£${savings.costGbp.toFixed(2)}, -${savings.carbonKg.toFixed(2)} kg CO2`,
    applied: false,
    source: FIXTURE,
  };
}

const frames: ReplayFrame[] = [];
const push = (at: number, msg: EngineMessage): void => {
  frames.push({ at: round(at, 2), msg });
};

let traceCount = 0;
function trace(at: number, stage: TraceStage, module: string, title: string, extra: Partial<TraceEvent> = {}): string {
  traceCount += 1;
  const id = `tr-${String(traceCount).padStart(4, "0")}`;
  push(at, { type: "trace", event: { id, t: iso(at), stage, module, title, source: FIXTURE, ...extra } });
  return id;
}

function chain(at: number, room: string, who: string, name: string): void {
  const ble = trace(at, "sense", "presence.ble", `${name}'s phone heard at -58 dBm`, { room, person: who, latencyMs: 0.2 });
  const csi = trace(at + 0.4, "sense", "csi.link", "Wi-Fi link amplitude changed", { room, latencyMs: 0.3 });
  const infer = trace(at + 0.9, "infer", "csi.activity", "Activity: walking (0.88)", { room, causes: [csi], latencyMs: 4.1 });
  const fuse = trace(at + 1.4, "fuse", "presence.fusion", `${name} is in the ${room} (0.91)`, { room, person: who, causes: [ble, infer], latencyMs: 0.6 });
  const decide = trace(at + 1.9, "decide", "comfort.resolver", "Light target 72%", { room, person: who, causes: [fuse], detail: "Compromise between the people in the room." });
  trace(at + 2.3, "act", "home.automation", "Ceiling light on at 72%", { room, causes: [decide] });
}

chain(1, "kitchen", "ava", "Ava");
const kettleSense = trace(13, "sense", "nilm.meter", "Mains total jumped by 2.9 kW", { room: "kitchen", latencyMs: 0.2 });
const kettleInfer = trace(14.2, "infer", "nilm.seq2point", "Kettle on (0.95)", { room: "kitchen", causes: [kettleSense], latencyMs: 2.3 });
trace(15, "fuse", "presence.fusion", "Kettle on, so someone is in the kitchen", { room: "kitchen", causes: [kettleInfer], latencyMs: 0.5 });
const hoodie = trace(22, "infer", "comfort.thermal", "Ava's ideal drops 0.7 °C in a hoodie", { room: "kitchen", person: "ava", latencyMs: 1.2 });
const compromise = trace(23, "decide", "comfort.resolver", "Kitchen target 20.9 °C for Ava and Ben", { room: "kitchen", causes: [hoodie], detail: "Minimises the larger of the two dissatisfactions." });
trace(23.6, "act", "home.automation", "Kitchen radiator set to 20.9 °C", { room: "kitchen", causes: [compromise] });
trace(30, "fuse", "presence.fusion", "Ben is heading to the landing (0.62)", { room: "bedroom", person: "ben", latencyMs: 0.6 });
chain(44, "kitchen", "ben", "Ben");
trace(60, "plan", "energy.milp", "Day re-planned at eco 0.5", { detail: "Washing machine moved from 18:00 to 13:00." });
const kettleOff = trace(72.5, "sense", "audio.yamnet", "Kettle click heard", { room: "kitchen", latencyMs: 9 });
trace(73.2, "infer", "nilm.seq2point", "Kettle off", { room: "kitchen", causes: [kettleOff], latencyMs: 2.2 });
const leakSense = trace(91, "sense", "audio.yamnet", "Running water after the shower stopped", { room: "bathroom", latencyMs: 9 });
const leakInfer = trace(92, "infer", "audio.events", "Water leak (0.94)", { room: "bathroom", causes: [leakSense], latencyMs: 1.1 });
trace(92.6, "act", "home.automation", "Leak alert raised for the bathroom", { room: "bathroom", causes: [leakInfer] });
trace(104, "learn", "comfort.feedback", "Cleo said \"too bright\": light preference nudged down", { room: "bedroom", person: "cleo", latencyMs: 3.4 });
chain(106, "bedroom", "cleo", "Cleo");

function audio(at: number, id: string, room: string, label: string, confidence: number, homeEvent?: AudioEvent["homeEvent"]): void {
  push(at, {
    type: "audio.event",
    event: { id, t: iso(at), room, label, confidence, origin: "twin", homeEvent, topk: [{ label, confidence }, { label: "silence", confidence: round(1 - confidence - 0.02) }], source: FIXTURE },
  });
}
audio(16, "au-1", "kitchen", "Kettle boiling", 0.88, { kind: "kettle", severity: "info", message: "Kettle boiling in the kitchen" });
audio(40, "au-2", "hall", "Speech (ignored)", 0.8, { kind: "speech", severity: "info", message: "Speech detected and discarded" });
audio(72.5, "au-3", "kitchen", "Kettle click", 0.74);
audio(92, "au-4", "bathroom", "Running water", 0.94, { kind: "leak", severity: "alert", message: "Water leak in the bathroom" });

const marketData = market();
push(0.1, { type: "modules", modules });
push(0.1, { type: "intelligence", rooms: intelligence });
push(0.2, { type: "hardware", devices: hardware });
push(0.3, { type: "comfort", decisions: comfortDecisions().slice(2) });
push(23, { type: "comfort", decisions: comfortDecisions().slice(0, 2) });
push(0.4, { type: "plan", plan: plan(marketData.slots, 0.3) });
push(60, { type: "plan", plan: plan(marketData.slots, 0.5) });
push(50, { type: "hardware", devices: [hardware[0], { ...hardware[1], status: "online", firstSeen: iso(50), lastSeen: iso(50), readings: 1 }] });

let csiCount = 0;
for (let at = 0; at < DURATION_S; at += 1) {
  const tick: Tick = {
    t: iso(at),
    speed: 1,
    playing: true,
    rooms: dynamicsAt(at),
    outputs: outputsAt(at),
    inputs: inputsAt(at),
    beliefs: people.map((p) => beliefFor(p, at)),
    truth: people.map((p) => truthFor(p, at)),
  };
  push(at, { type: "tick", tick });
  {
    push(at + 0.05, { type: "power.frame", frame: powerFrame(at) });
    push(at + 0.1, { type: "flows", graph: flows(at) });
    if (at % 2 === 0) {
      csiCount += 1;
      push(at + 0.15, { type: "csi.window", window: csiWindow(at, csiCount) });
    }
  }
}
frames.sort((a, b) => a.at - b.at);

const snapshot: HomeState = {
  version: 1,
  preset: "uk-terrace",
  clock: { t: iso(0), speed: 1, playing: true, mode: "twin", seed: 418, day: "2026-03-12", scenario: null },
  rooms,
  edges,
  people,
  inputs: inputsAt(0),
  outputs: outputsAt(0),
  methods,
  beliefs: people.map((p) => beliefFor(p, 0)),
  truth: people.map((p) => truthFor(p, 0)),
  dynamics: dynamicsAt(0),
  intelligence,
  comfort: comfortDecisions().slice(2),
  modules,
};

const rest: Record<string, string> = { "GET /energy/market": "market.json" };
const files: Record<string, unknown> = { "snapshot.json": snapshot, "timeline.json": frames, "market.json": marketData };
for (let i = 0; i <= 10; i += 1) {
  const eco = i / 10;
  const file = `plan-eco-${i}.json`;
  files[file] = { plan: plan(marketData.slots, eco) };
  rest[`GET /energy/plan?eco=${eco}`] = file;
}

const manifest: ReplayManifest = {
  version: 1,
  name: "Fixture replay",
  source: { ...FIXTURE, note: FIXTURE_NOTE },
  start: iso(0),
  durationS: DURATION_S,
  speed: 1,
  snapshot: "snapshot.json",
  timeline: ["timeline.json"],
  rest,
};
files["manifest.json"] = manifest;

mkdirSync(OUT, { recursive: true });
for (const [name, data] of Object.entries(files)) writeFileSync(join(OUT, name), JSON.stringify(data));
console.log(`${frames.length} frames, ${Object.keys(files).length} files written to ${OUT}`);
