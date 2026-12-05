import { cn } from "@/lib/utils";

const PULSE = "M2 16h7l3-8 4.5 16 3.5-10 1.5 2H30";

export function Mark({ className, draw = false }: { className?: string; draw?: boolean }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden>
      <path d={PULSE} pathLength={1} stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" className={cn(draw && "stroke-enter")} />
    </svg>
  );
}

/** The mark stretched into a trace: a flat line with one beat. The product's signature, used where the home is silent. */
export function PulseLine({ className, draw = false }: { className?: string; draw?: boolean }) {
  return (
    <svg viewBox="0 0 400 48" fill="none" preserveAspectRatio="none" className={className} aria-hidden>
      <path
        d="M0 24h150l12-16 18 34 14-22 6 4h200"
        pathLength={1}
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
        className={cn(draw && "stroke-enter")}
      />
    </svg>
  );
}
