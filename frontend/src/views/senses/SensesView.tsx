import { ViewFrame } from "@/app/ViewFrame";
import { FusionPanel } from "./FusionPanel";
import { LaneHeader } from "./Lane";
import { PowerLane } from "./PowerLane";
import { SoundLane } from "./SoundLane";
import { Triggers } from "./Triggers";
import { WifiLane } from "./WifiLane";

export function SensesView() {
  return (
    <ViewFrame view="senses" actions={<Triggers />} className="grid grid-cols-[minmax(0,1fr)_24rem] gap-3">
      <div data-tour="senses-lanes" className="grid min-h-0 grid-rows-[auto_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)] rounded-panel border border-line bg-well">
        <LaneHeader />
        <WifiLane />
        <PowerLane />
        <SoundLane />
      </div>
      <FusionPanel />
    </ViewFrame>
  );
}
