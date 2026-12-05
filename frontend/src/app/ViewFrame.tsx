import { useEffect, useRef, useState, type ReactNode } from "react";
import { useEngine } from "@/data";
import { cn } from "@/lib/utils";
import { useEnterSequence } from "@/motion";
import { PulseLine } from "./Mark";
import { VIEWS, type ViewId } from "./views";

export type ViewFrameProps = {
  view: ViewId;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
};

const CONNECT_GRACE_MS = 4000;

function useHomeReady(): boolean {
  const arrived = useEngine((s) => s.clock !== null || s.rooms.length > 0 || s.connection.status === "closed");
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    if (arrived) return;
    const timer = window.setTimeout(() => setWaited(true), CONNECT_GRACE_MS);
    return () => window.clearTimeout(timer);
  }, [arrived]);
  return arrived || waited;
}

export function Connecting() {
  return (
    <div className="fade-enter grid h-full min-h-64 place-items-center rounded-panel border border-line bg-well" role="status" data-connecting>
      <div className="flex w-[min(34rem,80%)] flex-col gap-4">
        <PulseLine className="h-14 w-full text-ink-3" draw />
        <div>
          <p className="text-title font-semibold text-ink">Connecting to the home</p>
          <p className="mt-1 text-body text-ink-2">Waiting for the first reading. If the engine does not answer, a bundled recording plays instead.</p>
        </div>
      </div>
    </div>
  );
}

export function ViewFrame({ view, actions, children, className }: ViewFrameProps) {
  const info = VIEWS.find((v) => v.id === view)!;
  const ready = useHomeReady();
  const body = useRef<HTMLDivElement>(null);
  useEnterSequence(body, `${view}:${ready}`);

  return (
    <div className="flex h-full min-h-[40.5rem] flex-col gap-3 p-4" data-view={view}>
      <header className="view-enter flex min-h-10 shrink-0 items-baseline gap-4">
        <h1 className="shrink-0 text-view font-[650] tracking-[-0.01em] text-ink">{info.label}</h1>
        <p className="min-w-0 flex-1 truncate text-body text-ink-2" title={info.purpose}>
          {info.purpose}
        </p>
        {actions && <div className="flex shrink-0 items-center gap-2 self-center">{actions}</div>}
      </header>
      <div ref={body} className={cn("min-h-0 flex-1", ready && className)}>
        {ready ? children : <Connecting />}
      </div>
    </div>
  );
}
