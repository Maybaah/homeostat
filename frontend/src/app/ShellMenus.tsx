import { CircleHelp, Command, Keyboard, PanelsTopLeft, Search, Settings2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { useClock, useConnection, useMode } from "@/data";
import { useCurrency } from "@/data/currency";
import { useTheme, type Theme } from "@/design/theme";
import { Keys } from "./CommandPalette";
import { canControlTwin, setSpeed, SPEEDS } from "./commands";
import { useSettings, type MotionPref } from "./settings";

const MOD = /Mac|iPhone|iPad/.test(navigator.platform) ? "Cmd" : "Ctrl";

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex min-h-12 items-center justify-between gap-4 border-t border-line-soft py-2 first:border-t-0" data-settings-row={label}>
      <div className="min-w-0">
        <p className="text-label font-medium text-ink">{label}</p>
        {hint && <p className="text-meta text-ink-3">{hint}</p>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

const CURRENCY_NAMES: Record<string, { short: string; name: string }> = {
  PLN: { short: "zł", name: "Polish złoty" },
  GBP: { short: "£", name: "British pounds" },
};

function CurrencyRow() {
  const control = useCurrency();
  const codes = control.available.length > 0 ? control.available : [control.currency.code];
  return (
    <Row label="Currency" hint={control.reason ? "Fixed while a recording plays" : (control.error ?? "Prices stay the real UK tariff, converted")}>
      <ToggleGroup
        type="single"
        aria-label="Display currency"
        value={control.currency.code}
        disabled={!control.canSwitch || control.pending}
        onValueChange={(value) => value && control.setCurrency(value as typeof control.currency.code)}
      >
        {codes.map((code) => (
          <ToggleGroupItem key={code} value={code} aria-label={CURRENCY_NAMES[code]?.name ?? code}>
            {CURRENCY_NAMES[code]?.short ?? code}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </Row>
  );
}

const SOURCE_NOTE = {
  twin: "Live engine, digital twin of a UK home",
  hardware: "Live engine, fed by devices in this room",
  replay: "Bundled recording: the engine is not reachable",
} as const;

export function SettingsPopover() {
  const { theme, setTheme } = useTheme();
  const motion = useSettings((s) => s.motion);
  const setMotion = useSettings((s) => s.setMotion);
  const rows = useSettings((s) => s.rows);
  const clock = useClock();
  const mode = useMode();
  const { messages, label } = useConnection();
  const steerable = canControlTwin();

  return (
    <Popover>
      <Tooltip content="Settings">
        <PopoverTrigger asChild>
          <Button variant="quiet" size="icon" aria-label="Settings" data-settings>
            <Settings2 />
          </Button>
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent align="end" className="w-[26rem] px-4 py-2" data-settings-panel>
        <Row label="Theme">
          <ToggleGroup type="single" aria-label="Theme" value={theme} onValueChange={(value) => value && setTheme(value as Theme)}>
            <ToggleGroupItem value="dark">Dark</ToggleGroupItem>
            <ToggleGroupItem value="light">Light</ToggleGroupItem>
          </ToggleGroup>
        </Row>
        <Row label="Clock speed" hint={steerable ? "Home seconds per second" : "Fixed while a recording plays"}>
          <ToggleGroup type="single" aria-label="Clock speed" value={String(clock?.speed ?? 1)} disabled={!clock || !steerable} onValueChange={(value) => value && setSpeed(Number(value))}>
            {SPEEDS.map((s) => (
              <ToggleGroupItem key={s} value={String(s)} className="readout">
                {s}x
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </Row>
        <Row label="Motion" hint="System follows your device setting">
          <ToggleGroup type="single" aria-label="Motion" value={motion} onValueChange={(value) => value && setMotion(value as MotionPref)}>
            <ToggleGroupItem value="system">System</ToggleGroupItem>
            <ToggleGroupItem value="full">Full</ToggleGroupItem>
            <ToggleGroupItem value="reduced">Reduced</ToggleGroupItem>
          </ToggleGroup>
        </Row>
        <CurrencyRow />
        {rows.map((row) => (
          <Row key={row.id} label={row.label} hint={row.hint}>
            {row.render()}
          </Row>
        ))}
        <Row label="Data" hint={mode ? SOURCE_NOTE[mode] : "Waiting for the home"}>
          <span className="readout text-meta text-ink-2" title={label || undefined}>
            {messages.toLocaleString("en-GB")} messages
          </span>
        </Row>
      </PopoverContent>
    </Popover>
  );
}

function MenuItem({ icon, label, keys, onSelect }: { icon: ReactNode; label: string; keys?: string[]; onSelect: () => void }) {
  return (
    <button type="button" role="menuitem" onClick={onSelect} className="flex h-10 w-full items-center gap-3 rounded-tag px-2 text-left text-label text-ink hover:bg-hover [&_svg]:size-[1.125rem] [&_svg]:text-ink-2">
      {icon}
      <span className="flex-1">{label}</span>
      {keys && <Keys keys={keys} />}
    </button>
  );
}

export function HelpMenu() {
  const [open, setOpen] = useState(false);
  const { openWelcome, setHelp, setPalette } = useSettings.getState();
  const pick = (action: () => void) => () => {
    setOpen(false);
    action();
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip content="Help">
        <PopoverTrigger asChild>
          <Button variant="quiet" size="icon" aria-label="Help" data-help-button>
            <CircleHelp />
          </Button>
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent align="end" className="w-72 p-1.5" role="menu" data-help-menu>
        <MenuItem icon={<PanelsTopLeft />} label="Show the welcome" onSelect={pick(openWelcome)} />
        <MenuItem icon={<Keyboard />} label="Keyboard shortcuts" keys={["?"]} onSelect={pick(() => setHelp(true))} />
        <MenuItem icon={<Command />} label="Command palette" keys={[MOD, "K"]} onSelect={pick(() => setPalette(true))} />
      </PopoverContent>
    </Popover>
  );
}

export function PaletteButton() {
  const setPalette = useSettings((s) => s.setPalette);
  return (
    <Tooltip
      content={
        <span className="inline-flex items-center gap-2">
          Jump anywhere, run a scenario <Keys keys={[MOD, "K"]} />
        </span>
      }
    >
      <Button variant="quiet" size="icon" aria-label="Command palette" onClick={() => setPalette(true)} data-palette-button>
        <Search />
      </Button>
    </Tooltip>
  );
}
