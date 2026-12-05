import type { DataSource } from "@hackathon418/shared";
import type { ReactNode } from "react";
import { DOMAINS, type Domain } from "@/design/tokens";
import { cn } from "@/lib/utils";
import { SourceBadge } from "./SourceBadge";

export type StatTileProps = {
  label: string;
  value: ReactNode;
  unit?: string;
  source: DataSource;
  hint?: ReactNode;
  domain?: Domain;
  size?: "sm" | "md" | "lg";
  className?: string;
};

const VALUE_SIZE = { sm: "text-readout-sm", md: "text-readout", lg: "text-readout-lg" } as const;

export function StatTile({ label, value, unit, source, hint, domain, size = "md", className }: StatTileProps) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <div className="flex items-center gap-2">
        {domain && (
          <span
            aria-hidden
            className="size-2.5 shrink-0 rounded-[2px]"
            style={{ background: `var(${DOMAINS[domain].cssVar})` }}
          />
        )}
        <span className="min-w-0 flex-1 truncate text-label font-medium text-ink-2">{label}</span>
        <SourceBadge source={source} size="dot" />
      </div>
      <div className="flex items-baseline gap-1.5">
        <span className={cn("readout font-medium text-ink", VALUE_SIZE[size])}>{value}</span>
        {unit && <span className="text-label text-ink-3">{unit}</span>}
      </div>
      {hint && <div className="text-meta text-ink-3">{hint}</div>}
    </div>
  );
}

export function StatStrip({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        "grid auto-cols-fr grid-flow-col divide-x divide-line rounded-panel border border-line bg-well [&>*]:px-4 [&>*]:py-3",
        className,
      )}
    >
      {children}
    </div>
  );
}
