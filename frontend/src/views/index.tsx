import {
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

export { HearsView } from "./hears/HearsView";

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
