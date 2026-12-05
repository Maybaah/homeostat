import { motion } from "motion/react";
import { NavLink } from "react-router";
import { cn } from "@/lib/utils";
import { layoutTransition } from "@/motion";
import { Tooltip } from "@/components/ui/tooltip";
import { Mark } from "./Mark";
import { VIEWS } from "./views";

export { Mark };

export function Rail() {
  return (
    <nav
      aria-label="Views"
      className="flex w-[6.5rem] shrink-0 flex-col border-r border-line bg-ground"
    >
      <div className="grid h-16 shrink-0 place-items-center border-b border-line text-ink">
        <Mark className="size-9" />
      </div>
      <ul className="flex min-h-0 flex-1 flex-col justify-start py-1">
        {VIEWS.map((view, i) => (
          <li key={view.id}>
            <Tooltip
              side="right"
              content={
                <span className="inline-flex items-center gap-2">
                  {view.purpose} <kbd className="kbd">{i + 1}</kbd>
                </span>
              }
            >
              <div>
                <NavLink
                  to={view.path}
                  end={view.path === "/"}
                  className={({ isActive }) =>
                    cn(
                      "relative flex h-[4.25rem] flex-col items-center justify-center gap-1 text-meta font-medium transition-colors duration-120 active:bg-raised [@media(max-height:760px)]:h-[3.75rem]",
                      isActive
                        ? "text-ink"
                        : "text-ink-3 hover:bg-hover hover:text-ink",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <view.icon
                        className="size-6"
                        strokeWidth={isActive ? 2.1 : 1.6}
                        aria-hidden
                      />
                      <span>{view.label}</span>
                      {isActive && (
                        <motion.span
                          layoutId="rail-selection"
                          transition={layoutTransition}
                          className="absolute inset-y-2 left-0 w-[3px] rounded-r-[2px] bg-ink"
                          aria-hidden
                        />
                      )}
                    </>
                  )}
                </NavLink>
              </div>
            </Tooltip>
          </li>
        ))}
      </ul>
    </nav>
  );
}
