import {
  useAudioEvents,
  useFlows,
  useHardware,
  useModules,
  usePlan,
  useTrace,
} from "@/data";
import { formatClock } from "@/lib/format";
import { Placeholder } from "./Placeholder";

export { HomeView } from "./home/HomeView";

export { SensesView } from "./senses/SensesView";

export { PeopleView } from "./people/PeopleView";

export { MetabolismView } from "./metabolism/MetabolismView";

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

export { ProcessesView } from "./processes";
