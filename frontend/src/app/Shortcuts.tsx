import { useEffect } from "react";
import { useLocation } from "react-router";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Keys } from "./CommandPalette";
import { goToView, stepSpeed, togglePlay, toggleTour } from "./commands";
import { useSettings } from "./settings";
import { viewByPath } from "./views";

const TYPING = 'input, textarea, select, [contenteditable="true"], [role="slider"], [role="combobox"], [role="textbox"]';
const PRESSABLE = 'button, a, [role="button"], [role="tab"], [role="radio"], [role="switch"], [role="option"], [role="menuitem"], summary';
const OPEN_LAYER = '[role="dialog"], [role="menu"], [role="listbox"]';

const MOD = /Mac|iPhone|iPad/.test(navigator.platform) ? "Cmd" : "Ctrl";

export const SHORTCUTS: readonly { keys: string[]; does: string }[] = [
  { keys: [MOD, "K"], does: "Open the command palette" },
  { keys: ["1", "7"], does: "Go to a view: 1 to 7, in rail order" },
  { keys: ["Space"], does: "Run or pause the clock" },
  { keys: ["["], does: "Slow the clock down" },
  { keys: ["]"], does: "Speed the clock up" },
  { keys: ["T"], does: "Start or end the guided tour" },
  { keys: ["←", "→"], does: "Previous and next tour step" },
  { keys: ["?"], does: "Show this sheet" },
  { keys: ["Esc"], does: "Close whatever is on top" },
];

export function useShortcuts(): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const settings = useSettings.getState();
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (!settings.welcomeOpen) settings.setPalette(!settings.paletteOpen);
        return;
      }
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.repeat) return;
      if (settings.welcomeOpen || settings.paletteOpen) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest(TYPING)) return;
      if (event.key === "?") {
        event.preventDefault();
        settings.setHelp(!settings.helpOpen);
        return;
      }
      if (document.querySelector(OPEN_LAYER)) return;
      if (event.key >= "1" && event.key <= "7") {
        event.preventDefault();
        goToView(Number(event.key) - 1);
      } else if (event.key === " ") {
        if (target?.closest(PRESSABLE)) return;
        event.preventDefault();
        togglePlay();
      } else if (event.key === "[") {
        stepSpeed(-1);
      } else if (event.key === "]") {
        stepSpeed(1);
      } else if (event.key.toLowerCase() === "t") {
        toggleTour();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

export function useDocumentTitle(): void {
  const { pathname } = useLocation();
  useEffect(() => {
    const view = viewByPath(pathname);
    const known = view && (view.path !== "/" || pathname === "/");
    document.title = known ? `Homeostat · ${view.label}` : pathname === "/kit" ? "Homeostat · Kit" : "Homeostat · Not found";
  }, [pathname]);
}

export function HelpSheet() {
  const open = useSettings((s) => s.helpOpen);
  const setHelp = useSettings((s) => s.setHelp);
  return (
    <Dialog open={open} onOpenChange={setHelp}>
      <DialogContent className="w-[min(34rem,calc(100vw-2rem))]" data-help>
        <DialogTitle>Keyboard shortcuts</DialogTitle>
        <DialogDescription>Everything on the page can be driven without the mouse.</DialogDescription>
        <dl className="mt-4">
          {SHORTCUTS.map((shortcut) => (
            <div key={shortcut.does} className="flex h-10 items-center justify-between gap-4 border-t border-line-soft">
              <dt className="text-label text-ink">{shortcut.does}</dt>
              <dd>
                <Keys keys={shortcut.keys} />
              </dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  );
}
