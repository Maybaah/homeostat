import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { VIEWS, type ViewId } from "./views";

export type ViewFrameProps = {
  view: ViewId;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
};

export function ViewFrame({ view, actions, children, className }: ViewFrameProps) {
  const info = VIEWS.find((v) => v.id === view)!;
  return (
    <div className="flex h-full min-h-[40.5rem] flex-col gap-3 p-4">
      <header className="flex min-h-10 shrink-0 items-baseline gap-4">
        <h1 className="shrink-0 text-view font-[650] tracking-[-0.01em] text-ink">{info.label}</h1>
        <p className="min-w-0 flex-1 truncate text-body text-ink-2">{info.purpose}</p>
        {actions && <div className="flex shrink-0 items-center gap-2 self-center">{actions}</div>}
      </header>
      <div className={cn("min-h-0 flex-1", className)}>{children}</div>
    </div>
  );
}
