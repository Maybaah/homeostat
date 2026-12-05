import { Outlet, useLocation } from "react-router";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useCurrencySync } from "@/data/currency";
import { MotionRoot } from "@/motion";
import { TourDock } from "@/tour/TourDock";
import { CommandPalette } from "./CommandPalette";
import { ViewErrorBoundary } from "./ErrorBoundary";
import { Toaster } from "./Notifications";
import { Rail } from "./Rail";
import { HelpSheet, useDocumentTitle, useShortcuts } from "./Shortcuts";
import { TraceTicker } from "./TraceTicker";
import { VitalsBar } from "./VitalsBar";
import { viewByPath } from "./views";
import { Welcome } from "./Welcome";

export function AppShell() {
  const { pathname } = useLocation();
  useShortcuts();
  useDocumentTitle();
  useCurrencySync();

  return (
    <MotionRoot>
      <TooltipProvider delayDuration={250}>
        <div className="flex h-dvh w-full overflow-hidden bg-ground text-ink">
          <Rail />
          <div className="flex min-w-0 flex-1 flex-col">
            <VitalsBar />
            <main className="scroll-quiet min-h-0 flex-1 overflow-auto">
              <ViewErrorBoundary key={pathname} name={viewByPath(pathname)?.label ?? "This view"}>
                <Outlet />
              </ViewErrorBoundary>
            </main>
            <TourDock />
            <TraceTicker />
          </div>
        </div>
        <Toaster />
        <CommandPalette />
        <HelpSheet />
        <Welcome />
      </TooltipProvider>
    </MotionRoot>
  );
}
