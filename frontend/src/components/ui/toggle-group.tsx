import { ToggleGroup as ToggleGroupPrimitive } from "radix-ui";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function ToggleGroup({ className, ...props }: ComponentProps<typeof ToggleGroupPrimitive.Root>) {
  return (
    <ToggleGroupPrimitive.Root
      data-slot="toggle-group"
      className={cn("inline-flex h-10 items-stretch rounded-control border border-line-strong px-1.5", className)}
      {...props}
    />
  );
}

export function ToggleGroupItem({ className, children, ...props }: ComponentProps<typeof ToggleGroupPrimitive.Item>) {
  return (
    <ToggleGroupPrimitive.Item
      className={cn(
        "group relative px-2.5 text-label font-medium text-ink-3 pressable hover:text-ink data-[state=on]:text-ink",
        className,
      )}
      {...props}
    >
      {children}
      <span className="absolute inset-x-2.5 bottom-1 h-0.5 origin-left scale-x-0 bg-ink transition-transform duration-240 ease-instrument group-data-[state=on]:scale-x-100" />
    </ToggleGroupPrimitive.Item>
  );
}
