import { Outlet } from "react-router";
import { TooltipProvider } from "@/components/ui/tooltip";
import { TourDock } from "@/tour/TourDock";
import { Rail } from "./Rail";
import { TraceTicker } from "./TraceTicker";
import { VitalsBar } from "./VitalsBar";

export function AppShell() {
  return (
    <TooltipProvider delayDuration={250}>
      <div className="flex h-dvh w-full overflow-hidden bg-ground text-ink">
        <Rail />
        <div className="flex min-w-0 flex-1 flex-col">
          <VitalsBar />
          <main className="scroll-quiet min-h-0 flex-1 overflow-auto">
            <Outlet />
          </main>
          <TourDock />
          <TraceTicker />
        </div>
      </div>
    </TooltipProvider>
  );
}
