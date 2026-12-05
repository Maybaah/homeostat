import type { ClockState, EngineMode } from "@hackathon418/shared";
import { useState } from "react";
import { ViewFrame } from "@/app/ViewFrame";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { engine, useClock, useHardware, useMode } from "@/data";
import { Panel } from "@/primitives";
import { DeviceList, SimulatorsNote } from "./DeviceList";
import { Fridge } from "./Fridge";
import { SetupFlow } from "./SetupFlow";

function ModeSwitch() {
  const clock = useClock();
  const mode = useMode();
  const [error, setError] = useState<string | null>(null);
  const replay = mode === "replay";
  const hint = replay
    ? "The page is showing a recorded replay. Start the engine to switch modes."
    : "Twin: the simulated family day feeds the pipeline. Hardware: only the devices below do, in wall-clock time.";
  return (
    <div className="flex items-center gap-3" data-tour="mode-switch" data-mode={clock?.mode ?? ""}>
      {error && <span className="text-meta text-crit">{error}</span>}
      <span className="text-label text-ink-2">The pipeline listens to</span>
      <Tooltip content={hint}>
        <span>
          <ToggleGroup
            type="single"
            aria-label="Engine mode"
            value={clock?.mode ?? ""}
            disabled={replay || !clock}
            onValueChange={(value) => {
              if (!value) return;
              engine.post<ClockState>("/mode", { mode: value as EngineMode }).then(
                () => setError(null),
                (cause: unknown) => setError(cause instanceof Error ? cause.message : "The mode did not change"),
              );
            }}
          >
            <ToggleGroupItem value="twin">The twin</ToggleGroupItem>
            <ToggleGroupItem value="hardware">Real devices</ToggleGroupItem>
          </ToggleGroup>
        </span>
      </Tooltip>
    </div>
  );
}

export function HardwareView() {
  const devices = useHardware();
  const online = devices.filter((d) => d.status === "online" || d.status === "calibrating").length;
  return (
    <ViewFrame
      view="hardware"
      actions={<ModeSwitch />}
      className="grid grid-cols-[minmax(0,7fr)_minmax(0,5fr)] grid-rows-[minmax(0,13fr)_minmax(0,9fr)] gap-3"
    >
      <Panel title="Add a device" note="from the box to live readings" className="min-h-0" bodyClassName="min-h-0">
        <SetupFlow />
      </Panel>
      <Panel title="Fridge" note="a photo becomes dinner ideas" className="row-span-2 min-h-0" bodyClassName="min-h-0">
        <Fridge />
      </Panel>
      <Panel
        title="Devices"
        note={devices.length === 0 ? "none yet" : `${online} of ${devices.length} online`}
        actions={<SimulatorsNote />}
        className="min-h-0"
        bodyClassName="min-h-0"
      >
        <DeviceList />
      </Panel>
    </ViewFrame>
  );
}
