import { ChevronLeft, ChevronRight, MousePointerClick, X } from "lucide-react";
import { useEffect } from "react";
import { useNavigate } from "react-router";
import { VIEWS } from "@/app/views";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { BEATS } from "./beats";
import { Spotlight } from "./Spotlight";
import { runStage, type StageOutcome } from "./stage";
import { isFirstPart, isLastPart, useTour } from "./store";

const STAGE_NOTE: Partial<Record<StageOutcome, string>> = {
  setting: "Setting the scene",
  skipped: "Recording: the scene is not re-staged and controls that need the engine are off.",
  failed: "The engine did not take this set-up. Use the controls on the page instead.",
};

const BUSY_WIDGET = 'input, textarea, select, [contenteditable="true"], [role="slider"], [role="radio"], [role="tab"], [role="menuitem"], [role="option"], [role="combobox"]';
const OPEN_LAYER = '[role="dialog"], [role="menu"], [role="listbox"], [data-radix-popper-content-wrapper]';

function useTourKeys(active: boolean) {
  useEffect(() => {
    if (!active) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
      const { next, previous, stop } = useTour.getState();
      if (event.key === "Escape") {
        if (!document.querySelector(OPEN_LAYER)) stop();
        return;
      }
      if (event.target instanceof Element && event.target.closest(BUSY_WIDGET)) return;
      if (event.key === "ArrowRight" || event.key === "PageDown") {
        event.preventDefault();
        next();
      } else if (event.key === "ArrowLeft" || event.key === "PageUp") {
        event.preventDefault();
        previous();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active]);
}

export function TourDock() {
  const { active, step, part, stage, next, previous, stop, goTo, setStage } = useTour();
  const navigate = useNavigate();
  const beat = BEATS[step];
  const current = beat.parts[part];

  useTourKeys(active);

  useEffect(() => {
    if (!active) return;
    const path = VIEWS.find((v) => v.id === current.view)?.path;
    if (path && window.location.pathname !== path) navigate(path);
    const controller = new AbortController();
    if (current.stage) setStage("setting");
    // Deferred so that a mount that is torn down at once (React strict mode) never reaches the engine.
    const timer = window.setTimeout(() => {
      void runStage(current.stage, controller.signal).then((outcome) => {
        if (!controller.signal.aborted) setStage(outcome);
      });
    }, 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [active, current, navigate, setStage]);

  if (!active) return null;

  const last = isLastPart({ step, part });
  const note = STAGE_NOTE[stage];

  return (
    <aside aria-label="Guided tour" className="relative z-[45] flex shrink-0 flex-col gap-1.5 border-t border-line-strong bg-raised px-4 pt-2 pb-2.5" data-tour-dock>
      <div className="flex items-center gap-4">
        <ol className="flex shrink-0 items-center gap-1.5" aria-label="Tour steps">
          {BEATS.map((b, i) => (
            <li key={b.id}>
              <button
                type="button"
                aria-label={`Step ${i + 1}: ${b.title}`}
                aria-current={i === step ? "step" : undefined}
                onClick={() => goTo(i)}
                className={cn(
                  "readout grid size-7 place-items-center rounded-control border text-meta font-medium transition-colors duration-100",
                  i === step ? "border-ink bg-ink text-ink-inverse" : i < step ? "border-ink-3 text-ink-2 hover:text-ink" : "border-line-strong text-ink-3 hover:text-ink",
                )}
              >
                {i + 1}
              </button>
            </li>
          ))}
        </ol>
        <p className="min-w-0 truncate text-title font-semibold text-ink" data-tour-title>
          {beat.title}
          {beat.parts.length > 1 && (
            <span className="readout ml-2.5 text-meta font-normal text-ink-3">
              {part + 1} of {beat.parts.length}
            </span>
          )}
        </p>
        <p className="min-w-0 flex-1 truncate text-right text-meta text-ink-2" role="status" data-tour-stage={stage}>
          {note}
        </p>
        <div className="flex shrink-0 items-center gap-2">
          <Button size="sm" variant="outline" onClick={previous} disabled={isFirstPart({ step, part })}>
            <ChevronLeft />
            Back
          </Button>
          <Button size="sm" variant="primary" onClick={next}>
            {last ? "Finish" : "Next"}
            {!last && <ChevronRight />}
          </Button>
          <Button variant="quiet" size="icon" className="size-8" aria-label="End the tour" title="End the tour (Esc)" onClick={stop}>
            <X />
          </Button>
        </div>
      </div>
      <p className="max-w-[110rem] text-body text-ink" data-tour-say>
        {current.say}
      </p>
      {current.action && (
        <p className="flex items-center gap-2 text-label font-semibold text-ink" data-tour-action>
          <MousePointerClick className="size-4 shrink-0" aria-hidden />
          {current.action}
        </p>
      )}
      <Spotlight spots={current.spots} />
    </aside>
  );
}
