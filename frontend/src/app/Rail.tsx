import { NavLink } from "react-router";
import { cn } from "@/lib/utils";
import { VIEWS } from "./views";

export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden>
      <path d="M2 16h7l3-8 4.5 16 3.5-10 1.5 2H30" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Rail() {
  return (
    <nav aria-label="Views" className="flex w-[6.5rem] shrink-0 flex-col border-r border-line bg-ground">
      <div className="grid h-16 shrink-0 place-items-center border-b border-line text-ink">
        <Mark className="size-9" />
      </div>
      <ul className="flex min-h-0 flex-1 flex-col justify-start py-1">
        {VIEWS.map((view) => (
          <li key={view.id}>
            <NavLink
              to={view.path}
              end={view.path === "/"}
              className={({ isActive }) =>
                cn(
                  "relative flex h-[4.25rem] flex-col items-center justify-center gap-1 text-meta font-medium transition-colors duration-100 [@media(max-height:760px)]:h-[3.75rem]",
                  isActive ? "text-ink" : "text-ink-3 hover:bg-hover hover:text-ink",
                )
              }
            >
              {({ isActive }) => (
                <>
                  <view.icon className="size-6" strokeWidth={isActive ? 2.1 : 1.6} aria-hidden />
                  <span>{view.label}</span>
                  {isActive && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-[2px] bg-ink" aria-hidden />}
                </>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
