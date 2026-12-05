import { Box, CircleCheck, CircleDashed, Cpu, History, Moon, Pause, Play, Route, Sun, TriangleAlert, Unplug, type LucideIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { engine, useClock, useConnection, useMode, type ConnectionStatus, type DisplayMode } from "@/data";
import { useTheme } from "@/design/theme";
import { formatClock, formatClockShort, formatDay, parseTime, toEngineTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useTour } from "@/tour/store";

const SPEEDS = [1, 10, 60, 600];
const DAY_MS = 86_400_000;

function Clock() {
  const clock = useClock();
  return (
    <div className="flex shrink-0 flex-col justify-center leading-none" aria-label="Twin time">
      <span className="readout text-readout font-medium text-ink">{clock ? formatClock(clock.t) : "--:--:--"}</span>
      <span className="mt-0.5 text-meta text-ink-3">{clock ? formatDay(clock.t) : "Waiting for the clock"}</span>
    </div>
  );
}

function Transport() {
  const clock = useClock();
  const ready = clock !== null;
  const playing = clock?.playing ?? false;
  const speed = clock?.speed ?? 1;
  return (
    <div className="flex shrink-0 items-center gap-2">
      <Tooltip content={playing ? "Pause the clock" : "Run the clock"}>
        <Button
          variant="primary"
          size="icon"
          disabled={!ready}
          aria-label={playing ? "Pause" : "Play"}
          onClick={() => void (playing ? engine.pause() : engine.play()).catch(() => {})}
        >
          {playing ? <Pause className="size-5 fill-current" /> : <Play className="size-5 translate-x-px fill-current" />}
        </Button>
      </Tooltip>
      <ToggleGroup
        type="single"
        aria-label="Clock speed"
        value={String(speed)}
        disabled={!ready}
        onValueChange={(value) => value && void engine.setSpeed(Number(value)).catch(() => {})}
      >
        {SPEEDS.map((s) => (
          <ToggleGroupItem key={s} value={String(s)} className="readout">
            {s}x
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  );
}

function DayScrubber({ className }: { className?: string }) {
  const clock = useClock();
  const { range } = useConnection();
  const [dragging, setDragging] = useState<number | null>(null);

  const [start, end] = useMemo<[number, number]>(() => {
    if (range) return [parseTime(range.start), parseTime(range.end)];
    const day = clock?.day ? parseTime(`${clock.day}T00:00:00.000Z`) : NaN;
    const base = Number.isFinite(day) ? day : Math.floor(Date.now() / DAY_MS) * DAY_MS;
    return [base, base + DAY_MS];
  }, [range, clock?.day]);

  const now = clock ? Math.min(end, Math.max(start, parseTime(clock.t))) : start;
  const fullDay = end - start === DAY_MS;
  const labels = useMemo(
    () =>
      (fullDay ? [0, 0.25, 0.5, 0.75, 1] : [0, 0.5, 1]).map((f) => {
        if (fullDay) return f === 1 ? "24:00" : formatClockShort(start + f * DAY_MS);
        return end - start < 3_600_000 ? formatClock(start + f * (end - start)) : formatClockShort(start + f * (end - start));
      }),
    [start, end, fullDay],
  );

  return (
    <div className={cn("flex min-w-32 flex-col justify-center", className)}>
      <Slider
        aria-label="Seek within the day"
        className="h-6"
        min={start}
        max={end}
        step={Math.max(1000, Math.round((end - start) / 1440))}
        value={[dragging ?? now]}
        disabled={!clock}
        onValueChange={([value]) => setDragging(value)}
        onValueCommit={([value]) => {
          setDragging(null);
          void engine.seek(toEngineTime(value)).catch(() => {});
        }}
      />
      <div className="readout flex justify-between text-meta leading-4 text-ink-3" aria-hidden>
        {labels.map((label, i) => (
          <span key={i}>{label}</span>
        ))}
      </div>
    </div>
  );
}

const MODES: Record<DisplayMode, { label: string; icon: LucideIcon; meaning: string }> = {
  twin: { label: "Twin", icon: Box, meaning: "A digital twin of a UK home replays a family day built from public datasets." },
  hardware: { label: "Hardware", icon: Cpu, meaning: "The pipeline is fed by real devices in this room." },
  replay: { label: "Replay", icon: History, meaning: "The engine is not reachable, so the page plays a recording bundled with it. Controls that need the engine are off." },
};

function ModeBadge() {
  const mode = useMode();
  const { label } = useConnection();
  if (!mode) return null;
  const info = MODES[mode];
  return (
    <Tooltip content={info.meaning}>
      <span tabIndex={0} className="inline-flex h-8 shrink-0 items-center gap-2 rounded-tag border border-line-strong px-2.5 text-label font-semibold text-ink">
        <info.icon className="size-4" aria-hidden />
        {info.label}
        {mode === "replay" && label && <span className="hidden max-w-40 truncate font-normal text-ink-2 2xl:inline">{label}</span>}
      </span>
    </Tooltip>
  );
}

const LIVE_STATUS: Record<ConnectionStatus, { label: string; icon: LucideIcon; className: string }> = {
  connecting: { label: "Connecting", icon: CircleDashed, className: "text-ink-2" },
  open: { label: "Engine live", icon: CircleCheck, className: "text-good" },
  reconnecting: { label: "Reconnecting", icon: TriangleAlert, className: "text-warn" },
  closed: { label: "Offline", icon: Unplug, className: "text-crit" },
};

function ConnectionBadge() {
  const { kind, status, messages } = useConnection();
  const info =
    kind === "replay" && status === "open"
      ? { label: "No engine", icon: Unplug, className: "text-warn" }
      : LIVE_STATUS[status];
  return (
    <Tooltip content={`${messages.toLocaleString("en-GB")} messages received from ${kind === "replay" ? "the recording" : "the engine"}.`}>
      <span tabIndex={0} role="status" className={cn("inline-flex h-8 shrink-0 items-center gap-1.5 text-label font-medium", info.className)}>
        <info.icon className="size-4" aria-hidden />
        <span className="text-ink">{info.label}</span>
      </span>
    </Tooltip>
  );
}

function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const label = theme === "dark" ? "Switch to the light theme" : "Switch to the dark theme";
  return (
    <Tooltip content={label}>
      <Button variant="quiet" size="icon" aria-label={label} onClick={toggle}>
        {theme === "dark" ? <Sun /> : <Moon />}
      </Button>
    </Tooltip>
  );
}

function TourButton() {
  const { active, start, stop } = useTour();
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && useTour.getState().active) stop();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [stop]);
  return (
    <Button variant={active ? "primary" : "outline"} onClick={active ? stop : start} aria-pressed={active}>
      <Route />
      {active ? "End tour" : "Tour"}
    </Button>
  );
}

export function VitalsBar() {
  return (
    <header className="flex h-16 shrink-0 items-center gap-5 border-b border-line bg-ground px-4">
      <span className="shrink-0 text-title font-bold tracking-[-0.01em] text-ink">Homeostat</span>
      <span className="h-8 w-px shrink-0 bg-line" aria-hidden />
      <Clock />
      <Transport />
      <DayScrubber className="flex-1" />
      <div className="flex shrink-0 items-center gap-4">
        <ModeBadge />
        <ConnectionBadge />
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        <TourButton />
        <ThemeToggle />
      </div>
    </header>
  );
}
