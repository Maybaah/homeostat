import type { ReactNode } from "react";
import { personColor } from "@/design/tokens";
import { cn } from "@/lib/utils";

export type PersonChipProps = {
  person: { id: string; name: string; color?: string };
  variant?: "belief" | "truth";
  size?: "sm" | "md" | "lg";
  detail?: ReactNode;
  showName?: boolean;
  className?: string;
};

const DISC = { sm: "size-6 text-meta", md: "size-8 text-label", lg: "size-11 text-title" } as const;

export function PersonChip({ person, variant = "belief", size = "md", detail, showName = true, className }: PersonChipProps) {
  const color = personColor(person);
  const truth = variant === "truth";
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-2 align-middle", className)}>
      <span
        aria-hidden={showName}
        aria-label={showName ? undefined : `${person.name}${truth ? " (actual)" : ""}`}
        className={cn(
          "grid shrink-0 place-items-center rounded-full leading-none font-semibold",
          DISC[size],
          truth ? "border-2 border-dashed bg-transparent text-ink" : "text-ink-inverse",
        )}
        style={truth ? { borderColor: color } : { background: color }}
      >
        {person.name.slice(0, 1).toUpperCase()}
      </span>
      {showName && (
        <span className="flex min-w-0 flex-col leading-tight">
          <span className={cn("truncate font-medium text-ink", size === "sm" ? "text-meta" : "text-label")}>{person.name}</span>
          {detail && <span className="truncate text-meta text-ink-3">{detail}</span>}
        </span>
      )}
    </span>
  );
}
