import { Switch as SwitchPrimitive } from "radix-ui";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Switch({ className, ...props }: ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      className={cn(
        "inline-flex h-6 w-11 shrink-0 items-center rounded-control border border-line-strong bg-well transition-colors duration-100",
        "data-[state=checked]:border-ink data-[state=checked]:bg-ink disabled:opacity-45",
        className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb className="block size-4 translate-x-1 rounded-control bg-ink-3 transition-transform duration-100 data-[state=checked]:translate-x-6 data-[state=checked]:bg-ink-inverse" />
    </SwitchPrimitive.Root>
  );
}
