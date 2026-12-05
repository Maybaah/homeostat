import type { ReactNode } from "react";
import { ViewFrame } from "@/app/ViewFrame";
import type { ViewId } from "@/app/views";
import { EmptyState, Panel } from "@/primitives";

export type Feed = { hook: string; value: ReactNode };

export function Placeholder({ view, plan, feeds }: { view: ViewId; plan: string; feeds: Feed[] }) {
  return (
    <ViewFrame view={view} className="grid grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] gap-3">
      <EmptyState title="This view is not built yet" body={plan} />
      <Panel title="Data already arriving" note="Hooks from @/data">
        <dl>
          {feeds.map((feed) => (
            <div key={feed.hook} className="flex items-baseline justify-between gap-4 border-t border-line-soft py-2 first:border-t-0">
              <dt className="readout text-label text-ink-2">{feed.hook}</dt>
              <dd className="readout text-label text-ink">{feed.value}</dd>
            </div>
          ))}
        </dl>
      </Panel>
    </ViewFrame>
  );
}
