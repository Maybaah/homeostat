import type { DataSource, DataSourceKind } from "@hackathon418/shared";
import { AppWindow, Archive, Cloud, Cpu, Database, FlaskConical, type LucideIcon } from "lucide-react";
import { Tooltip } from "@/components/ui/tooltip";
import { SOURCE_KINDS } from "@/design/tokens";
import { cn } from "@/lib/utils";

const ICONS: Record<DataSourceKind, LucideIcon> = {
  dataset: Database,
  "live-hardware": Cpu,
  browser: AppWindow,
  api: Cloud,
  cache: Archive,
  synthetic: FlaskConical,
};

export type SourceBadgeProps = {
  source: DataSource;
  size?: "dot" | "tag" | "full";
  className?: string;
};

export function SourceBadge({ source, size = "tag", className }: SourceBadgeProps) {
  const kind = SOURCE_KINDS[source.kind];
  const Icon = ICONS[source.kind];
  const synthetic = source.kind === "synthetic";
  const live = source.kind === "live-hardware";

  const badge = (
    <span
      data-source={source.kind}
      tabIndex={0}
      aria-label={`Source: ${kind.label}, ${source.name}`}
      className={cn(
        "inline-flex h-6 max-w-full shrink-0 items-center gap-1.5 rounded-tag border align-middle text-meta leading-none font-medium whitespace-nowrap",
        size === "dot" ? "w-6 justify-center" : "px-1.5",
        synthetic && "hatch border-dashed border-ink-3 text-ink",
        live && "border-ink text-ink",
        !synthetic && !live && "border-line-strong text-ink-2",
        className,
      )}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden />
      {size !== "dot" && <span>{kind.label}</span>}
      {size === "full" && (
        <span className="min-w-0 truncate border-l border-line-strong pl-1.5 font-normal text-ink-2">{source.name}</span>
      )}
    </span>
  );

  return (
    <Tooltip
      content={
        <span className="block">
          <span className="block font-semibold">
            {kind.label}: {source.name}
          </span>
          <span className="block text-ink-2">{kind.meaning}.</span>
          {source.note && <span className="mt-1 block text-ink-2">{source.note}</span>}
        </span>
      }
    >
      {badge}
    </Tooltip>
  );
}
