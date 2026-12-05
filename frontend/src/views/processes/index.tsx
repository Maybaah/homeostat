import { useCallback, useEffect } from "react";
import { useSearchParams } from "react-router";
import { ViewFrame } from "@/app/ViewFrame";
import { cn } from "@/lib/utils";
import { EmptyState } from "@/primitives";
import { TraceExplorer } from "@/trace";
import { ModulePanel } from "./ModulePanel";
import { startSampler, useProcessModel } from "./model";
import { PipelineMap } from "./PipelineMap";
import { SummaryStrip } from "./SummaryStrip";

startSampler();

type Tab = "map" | "trace";
type Target = { tab?: Tab; trace?: string | null; module?: string | null };

const TABS: { id: Tab; label: string }[] = [
  { id: "map", label: "Pipeline map" },
  { id: "trace", label: "Trace explorer" },
];

export function ProcessesView() {
  const [params, setParams] = useSearchParams();
  const traceId = params.get("trace");
  const moduleId = params.get("module");
  const tab: Tab = traceId || params.get("tab") === "trace" ? "trace" : "map";
  const model = useProcessModel();

  const go = useCallback(
    (target: Target, replace = true) => {
      const next = new URLSearchParams();
      const nextTab = target.tab ?? (target.trace ? "trace" : "map");
      if (target.trace) next.set("trace", target.trace);
      else if (nextTab === "trace") next.set("tab", "trace");
      if (target.module && nextTab === "map") next.set("module", target.module);
      setParams(next, { replace });
    },
    [setParams],
  );

  const selected = moduleId ? (model.nodes.find((n) => n.id === moduleId) ?? null) : null;

  useEffect(() => {
    if (!moduleId) return;
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") go({ tab: "map" });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [moduleId, go]);

  const tabs = (
    <div role="tablist" aria-label="Processes" className="flex items-stretch gap-1">
      {TABS.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={tab === item.id}
          data-tour={`processes-tab-${item.id}`}
          onClick={() => go({ tab: item.id }, false)}
          className={cn(
            "h-10 border-b-2 px-3 text-label font-medium transition-colors duration-100",
            tab === item.id ? "border-ink text-ink" : "border-transparent text-ink-2 hover:text-ink",
          )}
        >
          {item.label}
        </button>
      ))}
    </div>
  );

  return (
    <ViewFrame view="processes" actions={tabs} className="flex flex-col gap-3">
      <SummaryStrip summary={model.summary} />
      {tab === "map" ? (
        <div className="relative min-h-0 flex-1">
          {model.nodes.length === 0 ? (
            <EmptyState title="Waiting for the engine" body="Every module the engine registers appears here as a node, placed by the stage it works in." />
          ) : (
            <PipelineMap model={model} selectedId={selected?.id ?? null} onSelect={(id) => go({ tab: "map", module: id })} className="h-full" />
          )}
          {selected && (
            <ModulePanel
              node={selected}
              model={model}
              side={selected.stage === "decide" || selected.stage === "act" || selected.stage === "learn" ? "left" : "right"}
              onClose={() => go({ tab: "map" })}
              onSelectModule={(id) => go({ tab: "map", module: id })}
              onOpenTrace={(event) => go({ trace: event.id }, false)}
            />
          )}
        </div>
      ) : (
        <TraceExplorer
          className="flex-1"
          selectedId={traceId}
          onSelect={(id) => go({ tab: "trace", trace: id })}
          onOpenModule={(id) => go({ tab: "map", module: id }, false)}
        />
      )}
    </ViewFrame>
  );
}
