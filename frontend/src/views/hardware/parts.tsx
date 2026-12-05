import type { HardwareDevice, HardwareDeviceStatus } from "@hackathon418/shared";
import { Check, CircleCheck, CircleDashed, CircleOff, Copy, Footprints, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export const ENGINE_BASE = "/engine";

export function clockOf(t: string | null | undefined): string {
  if (!t) return "never";
  const match = /T(\d\d:\d\d:\d\d)/.exec(t);
  return match ? match[1] : t;
}

export function CodeBlock({ code, label, className }: { code: string; label?: string; className?: string }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = () => {
    const done = () => {
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 1600);
    };
    const fallback = () => {
      const area = document.createElement("textarea");
      area.value = code;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      if (ok) done();
    };
    if (navigator.clipboard?.writeText) void navigator.clipboard.writeText(code).then(done, fallback);
    else fallback();
  };
  return (
    <div className={cn("flex items-start gap-2 rounded-panel border border-line bg-ground", className)}>
      <pre className="scroll-quiet readout min-w-0 flex-1 overflow-x-auto px-3 py-2 text-meta leading-5 tracking-normal whitespace-pre text-ink">
        {code}
      </pre>
      <button
        type="button"
        onClick={copy}
        aria-label={label ? `Copy ${label}` : "Copy"}
        data-copied={copied || undefined}
        className={cn(
          "pressable relative m-1 inline-flex h-8 min-w-[5.5rem] shrink-0 items-center justify-center gap-1.5 rounded-control px-2.5 text-meta font-medium hover:bg-hover hover:text-ink",
          copied ? "bg-hover text-ink" : "text-ink-2",
        )}
      >
        <span className="sr-only" role="status">
          {copied ? "Copied to the clipboard" : ""}
        </span>
        {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

const STATUS: Record<HardwareDeviceStatus, { label: string; icon: LucideIcon; className: string }> = {
  online: { label: "Online", icon: CircleCheck, className: "text-good" },
  offline: { label: "Offline", icon: CircleOff, className: "text-ink-3" },
  pending: { label: "Pending", icon: CircleDashed, className: "text-warn" },
  calibrating: { label: "Calibrating", icon: Footprints, className: "text-warn" },
};

export function StatusTag({ status }: { status: HardwareDeviceStatus }) {
  const info = STATUS[status] ?? STATUS.pending;
  return (
    <span data-status={status} className="inline-flex items-center gap-1.5 text-label font-medium whitespace-nowrap text-ink">
      <info.icon className={cn("size-4", info.className)} aria-hidden />
      {info.label}
    </span>
  );
}

export function Readout({ label, value, unit }: { label: string; value: ReactNode; unit?: string }) {
  return (
    <div className="flex min-w-0 flex-col">
      <span className="truncate text-meta text-ink-2">{label}</span>
      <span className="flex items-baseline gap-1">
        <span className="readout text-readout-sm font-medium text-ink">{value}</span>
        {unit && <span className="text-meta text-ink-3">{unit}</span>}
      </span>
    </div>
  );
}

function num(value: unknown, digits = 1): string {
  return typeof value === "number" ? value.toFixed(digits) : "–";
}

export function cameraUrl(device: HardwareDevice): string | null {
  const frame = device.lastReading?.frame;
  if (device.kind !== "esp32-cam" || typeof frame !== "string") return null;
  return `${ENGINE_BASE}/hardware/camera/latest.jpg?device=${encodeURIComponent(device.id)}&n=${encodeURIComponent(frame)}`;
}

export function LiveReading({ device }: { device: HardwareDevice }) {
  const reading = device.lastReading;
  if (!reading) return <p className="text-label text-ink-2">No reading yet. The first one appears here as soon as the device posts.</p>;

  if (device.kind === "ble-scanner" && Array.isArray(reading.readings)) {
    const rows = reading.readings as { beacon: string; rssi: number }[];
    return (
      <div className="flex flex-col gap-1.5">
        {rows.length === 0 && <p className="text-label text-ink-2">No known beacon in range.</p>}
        {rows.map((row) => (
          <div key={row.beacon} className="grid grid-cols-[7rem_minmax(0,1fr)_5rem] items-center gap-3">
            <span className="truncate text-label text-ink">{row.beacon}</span>
            <span className="h-2.5 rounded-[2px] bg-[var(--chart-grid)]">
              <span
                className="block h-full rounded-[2px] bg-radio transition-[width] duration-200"
                style={{ width: `${Math.max(2, Math.min(100, ((row.rssi + 100) / 70) * 100))}%` }}
              />
            </span>
            <span className="readout text-right text-label text-ink">{row.rssi.toFixed(0)} dBm</span>
          </div>
        ))}
      </div>
    );
  }
  if (device.kind === "esp32-cam") {
    const url = cameraUrl(device);
    return (
      <div className="flex items-start gap-4">
        {url && <img src={url} alt={`Latest frame from ${device.label}`} className="h-36 rounded-panel border border-line object-cover" />}
        <div className="grid grid-cols-2 gap-x-6 gap-y-2">
          <Readout label="Frame" value={`${num(reading.width, 0)} × ${num(reading.height, 0)}`} />
          <Readout label="Size" value={typeof reading.bytes === "number" ? Math.round(reading.bytes / 1024) : "–"} unit="kB" />
          <Readout label="Trigger" value={String(reading.trigger ?? "–")} />
        </div>
      </div>
    );
  }
  if (device.kind === "power-meter" || device.kind === "smart-plug") {
    return (
      <div className="grid grid-cols-3 gap-6">
        <Readout label="Power" value={num(reading.watts, 0)} unit="W" />
        <Readout label="Voltage" value={num(reading.voltage, 1)} unit="V" />
        <Readout label="Meter" value={num(reading.kwh, 2)} unit="kWh" />
      </div>
    );
  }
  if (device.kind === "csi-node") {
    return (
      <div className="grid grid-cols-4 gap-6">
        <Readout label="Frames per post" value={num(reading.frames, 0)} />
        <Readout label="Subcarriers" value={num(reading.subcarriers, 0)} />
        <Readout label="Mean amplitude" value={num(reading.meanAmp, 1)} />
        <Readout label="Motion index" value={num(reading.motion, 2)} />
      </div>
    );
  }
  if (device.kind === "thermal") {
    return (
      <div className="grid grid-cols-3 gap-6">
        <Readout label="Coldest pixel" value={num(reading.min)} unit="°C" />
        <Readout label="Mean" value={num(reading.mean)} unit="°C" />
        <Readout label="Warmest pixel" value={num(reading.max)} unit="°C" />
      </div>
    );
  }
  if (device.kind === "motion") return <Readout label="Motion" value={reading.motion ? "Moving" : "Still"} />;

  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-label">
      {Object.entries(reading).map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-ink-2">{key}</dt>
          <dd className="readout truncate text-ink">{typeof value === "object" ? JSON.stringify(value) : String(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
