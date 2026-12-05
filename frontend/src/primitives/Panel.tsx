import type { DataSource } from "@hackathon418/shared";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { SourceBadge } from "./SourceBadge";

export type SectionHeaderProps = {
  title: ReactNode;
  note?: ReactNode;
  source?: DataSource;
  actions?: ReactNode;
  className?: string;
};

export function SectionHeader({ title, note, source, actions, className }: SectionHeaderProps) {
  return (
    <header className={cn("flex min-h-8 items-center gap-3", className)}>
      <div className="flex min-w-0 flex-1 items-baseline gap-3">
        <h2 className="shrink-0 text-title font-semibold text-ink">{title}</h2>
        {note && <p className="min-w-0 truncate text-label text-ink-2">{note}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      {source && <SourceBadge source={source} size="full" className="max-w-[45%]" />}
    </header>
  );
}

export type PanelProps = SectionHeaderProps & {
  children?: ReactNode;
  flush?: boolean;
  bodyClassName?: string;
};

export function Panel({ title, note, source, actions, children, flush = false, className, bodyClassName }: PanelProps) {
  return (
    <section data-enter className={cn("flex min-h-0 min-w-0 flex-col rounded-panel border border-line bg-well", className)}>
      <SectionHeader title={title} note={note} source={source} actions={actions} className="px-4 pt-3 pb-2" />
      <div className={cn("min-h-0 flex-1", !flush && "px-4 pb-4", bodyClassName)}>{children}</div>
    </section>
  );
}
