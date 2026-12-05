import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useEffect } from "react";
import { useNavigate } from "react-router";
import { VIEWS } from "@/app/views";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { BEATS } from "./beats";
import { useTour } from "./store";

export function TourDock() {
  const { active, index, next, previous, stop, goTo } = useTour();
  const navigate = useNavigate();
  const beat = BEATS[index];

  useEffect(() => {
    if (!active) return;
    const view = VIEWS.find((v) => v.id === beat.view);
    if (view) navigate(view.path);
    void beat.run?.();
  }, [active, beat, navigate]);

  if (!active) return null;

  return (
    <aside aria-label="Guided tour" className="flex shrink-0 items-center gap-4 border-t border-line-strong bg-raised px-4 py-2.5">
      <ol className="flex shrink-0 items-center gap-1.5" aria-label="Tour steps">
        {BEATS.map((b, i) => (
          <li key={b.id}>
            <button
              type="button"
              aria-label={`Step ${i + 1}: ${b.title}`}
              aria-current={i === index ? "step" : undefined}
              onClick={() => goTo(i)}
              className={cn(
                "readout grid size-7 place-items-center rounded-control border text-meta font-medium transition-colors duration-100",
                i === index ? "border-ink bg-ink text-ink-inverse" : i < index ? "border-ink-3 text-ink-2" : "border-line-strong text-ink-3 hover:text-ink",
              )}
            >
              {i + 1}
            </button>
          </li>
        ))}
      </ol>
      <div className="min-w-0 flex-1">
        <p className="truncate text-title font-semibold text-ink">{beat.title}</p>
        <p className="truncate text-label text-ink-2">{beat.line}</p>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <Button variant="outline" onClick={previous} disabled={index === 0}>
          <ChevronLeft />
          Back
        </Button>
        <Button variant="primary" onClick={next} disabled={index === BEATS.length - 1}>
          Next
          <ChevronRight />
        </Button>
        <Button variant="quiet" size="icon" aria-label="End the tour" onClick={stop}>
          <X />
        </Button>
      </div>
    </aside>
  );
}
