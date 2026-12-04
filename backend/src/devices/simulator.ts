import type { Device, DeviceKind, DeviceValue } from "@hackathon418/shared";

type Spec = { id: string; name: string; room: string; kind: DeviceKind; unit?: string };

const SPECS: Spec[] = [
  { id: "living-temp", name: "Thermometer", room: "Living room", kind: "temperature", unit: "°C" },
  { id: "living-motion", name: "Motion sensor", room: "Living room", kind: "motion" },
  { id: "bedroom-temp", name: "Thermometer", room: "Bedroom", kind: "temperature", unit: "°C" },
  { id: "bathroom-humidity", name: "Humidity sensor", room: "Bathroom", kind: "humidity", unit: "%" },
  { id: "kitchen-smoke", name: "Smoke detector", room: "Kitchen", kind: "smoke" },
  { id: "front-door", name: "Front door", room: "Hall", kind: "door" },
  { id: "hall-light", name: "Ceiling light", room: "Hall", kind: "light" },
];

function hash(text: string) {
  let h = 2166136261;
  for (const c of text) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return (h >>> 0) / 2 ** 32;
}

function valueAt(spec: Spec, now: Date): DeviceValue {
  const minutes = now.getTime() / 60000;
  const hour = now.getUTCHours() + now.getUTCMinutes() / 60;
  const noise = hash(`${spec.id}:${Math.floor(minutes)}`);
  switch (spec.kind) {
    case "temperature":
      return Math.round((21 + 2 * Math.sin(((hour - 9) / 24) * 2 * Math.PI) + noise - 0.5) * 10) / 10;
    case "humidity":
      return Math.round(45 + 15 * noise);
    case "motion":
      return noise > 0.6;
    case "door":
      return noise > 0.9;
    case "light":
      return hour >= 17 || hour < 7;
    case "smoke":
      return false;
  }
}

export function simulateDevices(now: Date): Device[] {
  return SPECS.map((spec) => ({ ...spec, value: valueAt(spec, now), updatedAt: now.toISOString() }));
}
