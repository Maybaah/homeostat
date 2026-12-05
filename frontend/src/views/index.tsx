import {
  useAllComfort,
  useAudioEvents,
  useBeliefs,
  useEdges,
  useFlows,
  useHardware,
  useLatestCsi,
  useLatestPowerFrame,
  useMethods,
  useModules,
  usePeople,
  usePlan,
  useRooms,
  useTrace,
} from "@/data";
import { formatClock } from "@/lib/format";
import { Placeholder } from "./Placeholder";

export function HomeView() {
  const rooms = useRooms();
  const edges = useEdges();
  const people = usePeople();
  const beliefs = useBeliefs();
  return (
    <Placeholder
      view="home"
      plan="The floor plan that morphs into the room graph, people moving along edges with belief against truth, and each room's pipeline with its skills ladder and IQ."
      feeds={[
        { hook: "useRooms()", value: `${rooms.length} rooms` },
        { hook: "useEdges()", value: `${edges.length} edges` },
        { hook: "usePeople()", value: people.map((p) => p.name).join(", ") || "none" },
        { hook: "useBeliefs()", value: Object.values(beliefs).map((b) => `${b.person} in ${b.room}`).join(", ") || "none" },
      ]}
    />
  );
}

export function SensesView() {
  const csi = useLatestCsi();
  const power = useLatestPowerFrame();
  const audio = useAudioEvents();
  const methods = useMethods();
  return (
    <Placeholder
      view="senses"
      plan="Three live lanes, Wi-Fi CSI, power and sound, each drawn as raw signal, model, inference and what it tells the home, with the sensing-method toggles."
      feeds={[
        { hook: "useLatestCsi()", value: csi ? `${csi.subcarriers} x ${csi.samples}, ${csi.inference.activity.label}` : "none" },
        { hook: "useLatestPowerFrame()", value: power ? `${Math.round(power.aggregateW)} W` : "none" },
        { hook: "useAudioEvents()", value: `${audio.length} events` },
        { hook: "useMethods()", value: methods ? Object.entries(methods).filter(([, on]) => on).map(([m]) => m).join(", ") : "none" },
      ]}
    />
  );
}

export function PeopleView() {
  const people = usePeople();
  const comfort = useAllComfort();
  return (
    <Placeholder
      view="people"
      plan="Preference vectors, clothing and context, the conflict view with each person's ideal curve and the chosen compromise, and chat calibration."
      feeds={[
        { hook: "usePeople()", value: people.map((p) => `${p.name} (${p.clothing.label})`).join(", ") || "none" },
        { hook: "useAllComfort()", value: `${Object.keys(comfort).length} decisions` },
      ]}
    />
  );
}

export function MetabolismView() {
  const flows = useFlows();
  const plan = usePlan();
  return (
    <Placeholder
      view="metabolism"
      plan="A live Sankey of electricity, heat and water, and the day planner driven by the eco slider with its savings headline."
      feeds={[
        { hook: "useFlows()", value: flows ? `${flows.nodes.length} nodes, ${flows.links.length} links` : "none" },
        { hook: "usePlan()", value: plan ? plan.headline : "none" },
      ]}
    />
  );
}

export function HearsView() {
  const audio = useAudioEvents();
  const last = audio[audio.length - 1];
  return (
    <Placeholder
      view="hears"
      plan="The live microphone spectrogram, event cards, and teaching a new sound from five examples."
      feeds={[
        { hook: "useAudioEvents()", value: `${audio.length} events` },
        { hook: "latest", value: last ? `${last.label} in ${last.room} (${last.confidence.toFixed(2)})` : "none" },
      ]}
    />
  );
}

export function HardwareView() {
  const devices = useHardware();
  return (
    <Placeholder
      view="hardware"
      plan="The setup flow for real devices, the device list with live readings, and the fridge camera with dish ideas."
      feeds={[{ hook: "useHardware()", value: devices.map((d) => `${d.label}: ${d.status}`).join(", ") || "none" }]}
    />
  );
}

export function ProcessesView() {
  const modules = useModules();
  const trace = useTrace();
  const last = trace[trace.length - 1];
  return (
    <Placeholder
      view="processes"
      plan="Every module with its status, model card, data source and latency, and the causal trace from any action back to the raw signal."
      feeds={[
        { hook: "useModules()", value: `${modules.length} modules` },
        { hook: "useTrace()", value: `${trace.length} events` },
        { hook: "latest", value: last ? `${formatClock(last.t)} ${last.stage}` : "none" },
      ]}
    />
  );
}
