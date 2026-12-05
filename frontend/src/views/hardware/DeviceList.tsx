import type { HardwareDevice } from "@hackathon418/shared";
import { FlaskConical, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tooltip } from "@/components/ui/tooltip";
import { engine, useHardware, useMode, useRooms } from "@/data";
import { EmptyState, SourceBadge } from "@/primitives";
import { KIND_LABEL, setupContext, simulatorCommand } from "./deviceKinds";
import { clockOf, CodeBlock, StatusTag } from "./parts";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

const NONE = "__none__";

function summary(device: HardwareDevice): string {
  const r = device.lastReading;
  if (!r) return "no reading yet";
  if (Array.isArray(r.readings)) {
    const rows = r.readings as { beacon: string; rssi: number }[];
    const best = [...rows].sort((a, b) => b.rssi - a.rssi)[0];
    return best ? `${rows.length} beacons, best ${best.rssi.toFixed(0)} dBm` : "no beacon in range";
  }
  if (typeof r.watts === "number") return `${r.watts.toFixed(0)} W`;
  if (typeof r.frame === "string") return `${r.frame}, ${String(r.trigger ?? "push")}`;
  if (typeof r.motion === "boolean") return r.motion ? "moving" : "still";
  if (typeof r.meanAmp === "number") return `${String(r.frames)} frames, motion ${Number(r.motion).toFixed(2)}`;
  if (typeof r.mean === "number") return `${r.mean.toFixed(1)} °C mean, ${Number(r.max).toFixed(1)} max`;
  return Object.keys(r).join(", ");
}

export function DeviceList() {
  const devices = useHardware();
  const rooms = useRooms();
  const live = useMode() !== "replay";
  const [error, setError] = useState<string | null>(null);

  const sorted = useMemo(
    () => [...devices].sort((a, b) => Number(b.status !== "offline") - Number(a.status !== "offline") || a.id.localeCompare(b.id)),
    [devices],
  );
  const online = devices.filter((d) => d.status === "online" || d.status === "calibrating").length;

  const run = (request: Promise<unknown>) =>
    request.then(
      () => setError(null),
      (cause: unknown) => setError(cause instanceof Error ? cause.message : "The engine refused the request"),
    );

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="scroll-quiet min-h-0 flex-1 overflow-y-auto" data-tour="device-list" data-device-count={devices.length} data-online={online}>
        {sorted.length === 0 ? (
          <EmptyState
            title="No device has said hello yet"
            body="A board appears here with its first post. Without boards, run the simulators below: they use the same routes and are labelled synthetic."
            className="min-h-24"
          />
        ) : (
          <table className="w-full table-fixed border-collapse text-label">
            <colgroup>
              <col className="w-[33%]" />
              <col className="w-[15%]" />
              <col className="w-[9.5rem]" />
              <col className="w-[6rem]" />
              <col className="w-[5rem]" />
              <col />
              <col className="w-10" />
            </colgroup>
            <thead className="sticky top-0 bg-well">
              <tr className="text-left text-meta text-ink-3">
                <th className="py-1.5 pr-3 font-normal">Device</th>
                <th className="px-2 py-1.5 font-normal">State</th>
                <th className="px-2 py-1.5 font-normal">Room</th>
                <th className="px-2 py-1.5 font-normal">Last seen</th>
                <th className="px-2 py-1.5 text-right font-normal">Rate</th>
                <th className="px-2 py-1.5 font-normal">Latest reading</th>
                <th className="py-1.5 pl-2 font-normal" />
              </tr>
            </thead>
            <tbody>
              {sorted.map((device) => (
                <tr key={device.id} data-device={device.id} data-device-status={device.status} className="border-t border-line-soft">
                  <td className="py-1.5 pr-3">
                    <span className="flex min-w-0 items-center gap-2 overflow-hidden" title={device.label}>
                      <SourceBadge source={device.source} size="dot" />
                      <span className="readout min-w-0 shrink-0 truncate font-medium text-ink">{device.id}</span>
                      <span className="truncate text-meta text-ink-3">{KIND_LABEL[device.kind] ?? device.kind}</span>
                    </span>
                  </td>
                  <td className="px-2 py-1.5">
                    <StatusTag status={device.status} />
                  </td>
                  <td className="px-2 py-1.5">
                    <Select
                      value={device.room ?? NONE}
                      disabled={!live}
                      onValueChange={(value) =>
                        void run(engine.patch(`/hardware/devices/${encodeURIComponent(device.id)}`, { room: value === NONE ? null : value }))
                      }
                    >
                      <SelectTrigger className="h-8 w-32 px-3 text-meta" aria-label={`Room of ${device.label}`}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={NONE}>No room</SelectItem>
                        {rooms.map((room) => (
                          <SelectItem key={room.id} value={room.id}>
                            {room.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </td>
                  <td className="readout px-2 py-1.5 text-ink-2">{clockOf(device.lastSeen)}</td>
                  <td className="readout px-2 py-1.5 text-right text-ink">{device.ratePerMin !== undefined ? `${device.ratePerMin.toFixed(0)}/min` : "–"}</td>
                  <td key={summary(device)} className="flash-once truncate px-2 py-1.5 text-meta text-ink-2" title={summary(device)}>
                    {summary(device)}
                  </td>
                  <td className="py-1.5 pl-2 text-right">
                    <Tooltip content={live ? "Forget this device. It registers again with its next post." : "This needs the engine."}>
                      <span>
                        <Button
                          variant="quiet"
                          size="icon-sm"
                          aria-label={`Forget ${device.label}`}
                          disabled={!live}
                          onClick={() => void run(engine.del(`/hardware/devices/${encodeURIComponent(device.id)}`))}
                        >
                          <Trash2 className="size-4" />
                        </Button>
                      </span>
                    </Tooltip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {error && <p className="shrink-0 text-label text-crit">{error}</p>}
    </div>
  );
}

export function SimulatorsNote() {
  const ctx = useMemo(setupContext, []);
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button size="sm" data-tour="simulators">
          <FlaskConical className="size-4" />
          Run the simulators
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="flex w-[34rem] flex-col gap-2">
        <p className="text-label text-ink-2">
          <span className="font-semibold text-ink">No boards needed.</span> The simulators emulate eleven devices (five BLE scanners, a
          CSI node, a thermal array, two motion sensors, a mains meter and the fridge camera) against this page's engine. They use
          the same routes as the firmware and are labelled synthetic everywhere.
        </p>
        <CodeBlock code={simulatorCommand(ctx, undefined, true)} label="simulator command for every device" />
        <p className="text-meta text-ink-3">One kind only, left unassigned so the setup flow can catch it:</p>
        <CodeBlock code={simulatorCommand(ctx, "ble")} label="simulator command for the BLE scanners" />
      </PopoverContent>
    </Popover>
  );
}
