import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export type EmptyStateProps = {
  title: string;
  body?: ReactNode;
  icon?: LucideIcon;
  action?: ReactNode;
  className?: string;
};

export function EmptyState({ title, body, icon: Icon, action, className }: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex h-full min-h-32 flex-col items-start justify-center gap-2 rounded-panel border border-dashed border-line-strong px-6 py-5",
        className,
      )}
    >
      {Icon && <Icon className="size-5 text-ink-3" aria-hidden />}
      <p className="text-title font-semibold text-ink">{title}</p>
      {body && <p className="max-w-[60ch] text-body text-ink-2">{body}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
