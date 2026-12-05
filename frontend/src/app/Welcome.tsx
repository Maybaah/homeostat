import { Database, FlaskConical, Route } from "lucide-react";
import { motion } from "motion/react";
import { Dialog as DialogPrimitive } from "radix-ui";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { DURATION, EASE } from "@/motion";
import { useTour } from "@/tour/store";
import { Keys } from "./CommandPalette";
import { Mark } from "./Mark";
import { useSettings } from "./settings";

const rise = (delay: number) => ({
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: DURATION.layout, ease: EASE, delay },
});

const HEAT_COLS = 14;
const HEAT_ROWS = 6;

function SensesDiagram() {
  const cells: ReactNode[] = [];
  for (let r = 0; r < HEAT_ROWS; r++) {
    for (let c = 0; c < HEAT_COLS; c++) {
      const wave = Math.exp(-((c - 4 - r * 1.1) ** 2) / 5);
      const ripple = 0.5 + 0.5 * Math.sin(c * 1.7 + r * 0.9);
      const level = Math.min(1, 0.1 + 0.75 * wave + 0.14 * ripple);
      cells.push(<rect key={`${r}-${c}`} x={c * 8} y={8 + r * 12} width={7} height={11} fill="var(--radio)" opacity={level} />);
    }
  }
  const rooms = [
    { name: "Kitchen", p: 0.82, truth: true },
    { name: "Living", p: 0.13, truth: false },
    { name: "Study", p: 0.05, truth: false },
  ];
  return (
    <svg viewBox="0 0 240 88" className="h-full w-full" role="img" aria-label="A Wi-Fi signal map turning into a belief about which room someone is in">
      <g className="fade-enter" style={{ animationDelay: "420ms" }}>
        {cells}
      </g>
      <path d="M118 44h12m-4-4 4 4-4 4" stroke="var(--ink-3)" strokeWidth="1.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      {rooms.map((room, i) => (
        <g key={room.name} transform={`translate(138 ${14 + i * 24})`}>
          <text x="0" y="5" fontSize="9" fill="var(--ink-2)">
            {room.name}
          </text>
          <rect x="0" y="10" width="84" height="5" rx="1" fill="var(--line-soft)" />
          <motion.rect
            x="0"
            y="10"
            height="5"
            rx="1"
            fill="var(--radio)"
            initial={{ width: 0 }}
            animate={{ width: 84 * room.p }}
            transition={{ duration: DURATION.data, ease: EASE, delay: 0.7 + i * 0.06 }}
          />
          {room.truth && <circle cx="94" cy="12.5" r="4" fill="none" stroke="var(--chart-truth)" strokeWidth="1.5" />}
        </g>
      ))}
    </svg>
  );
}

function bell(center: number, width: number): string {
  const points: string[] = [];
  for (let x = 0; x <= 240; x += 4) {
    const y = 76 - 58 * Math.exp(-((x - center) ** 2) / (2 * width ** 2));
    points.push(`${x === 0 ? "M" : "L"}${x} ${y.toFixed(1)}`);
  }
  return points.join(" ");
}

function LearnsDiagram() {
  const people = [
    { id: "ava", center: 78, width: 30, dash: undefined, color: "var(--ava)" },
    { id: "ben", center: 132, width: 36, dash: "8 5", color: "var(--ben)" },
    { id: "cleo", center: 176, width: 26, dash: "2 4", color: "var(--cleo)" },
  ];
  return (
    <svg viewBox="0 0 240 88" className="h-full w-full" role="img" aria-label="Three people's comfort curves and the one setting the home picks between them">
      <path d="M0 76.5h240" stroke="var(--chart-grid)" />
      {people.map((p, i) => (
        <motion.path
          key={p.id}
          d={bell(p.center, p.width)}
          fill="none"
          stroke={p.color}
          strokeWidth="2"
          strokeDasharray={p.dash}
          strokeLinecap="round"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: DURATION.data, ease: EASE, delay: 0.55 + i * 0.06 }}
        />
      ))}
      <motion.g initial={{ x: 60, opacity: 0 }} animate={{ x: 128, opacity: 1 }} transition={{ duration: 0.9, ease: EASE, delay: 0.9 }}>
        <path d="M0 12v64" stroke="var(--ink)" strokeWidth="1.5" />
        <path d="M0 4l5 6-5 6-5-6z" fill="var(--ink)" />
      </motion.g>
      <text x="4" y="86" fontSize="9" fill="var(--ink-3)">
        18 °C
      </text>
      <text x="236" y="86" fontSize="9" fill="var(--ink-3)" textAnchor="end">
        24 °C
      </text>
    </svg>
  );
}

function BalancesDiagram() {
  const price = [3, 3, 2, 2, 2, 3, 5, 7, 8, 6, 5, 4, 4, 4, 5, 6, 8, 9, 9, 7, 5, 4, 3, 3];
  const load = [5, 6, 8, 8, 7, 4, 2, 1, 1, 2, 3, 5, 6, 5, 3, 2, 1, 1, 1, 2, 3, 4, 5, 5];
  const step = price.map((p, i) => `${i === 0 ? "M" : "L"}${i * 10} ${40 - p * 3.6}H${i * 10 + 10}`).join(" ");
  return (
    <svg viewBox="0 0 240 88" className="h-full w-full" role="img" aria-label="Flexible loads moved into the cheap hours of the day under a price curve">
      <path d={step} pathLength={1} fill="none" stroke="var(--ink-3)" strokeWidth="1.5" className="stroke-enter" style={{ animationDelay: "500ms" }} />
      <path d="M0 76.5h240" stroke="var(--chart-grid)" />
      {load.map((v, i) => (
        <rect
          key={i}
          x={i * 10 + 1}
          y={76 - v * 3.6}
          width={8}
          height={v * 3.6}
          fill="var(--electricity)"
          className="grow-enter"
          style={{ animationDelay: `${650 + i * 18}ms` }}
        />
      ))}
      <text x="4" y="86" fontSize="9" fill="var(--ink-3)">
        00:00
      </text>
      <text x="236" y="86" fontSize="9" fill="var(--ink-3)" textAnchor="end">
        24:00
      </text>
      <text x="236" y="9" fontSize="9" fill="var(--ink-3)" textAnchor="end">
        price
      </text>
    </svg>
  );
}

const CAPABILITIES: readonly { verb: string; line: string; diagram: ReactNode }[] = [
  { verb: "Senses", line: "Wi-Fi, the mains meter and a microphone tell it who is where and what is running.", diagram: <SensesDiagram /> },
  { verb: "Learns", line: "It learns what each person finds comfortable and settles disagreements in the open.", diagram: <LearnsDiagram /> },
  { verb: "Balances", line: "Heat, power and water are planned against tomorrow's prices and carbon.", diagram: <BalancesDiagram /> },
];

export function Welcome() {
  const open = useSettings((s) => s.welcomeOpen);
  const close = useSettings((s) => s.closeWelcome);

  const takeTour = () => {
    close();
    useTour.getState().goTo(0);
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && close()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Content
          aria-describedby="welcome-line"
          data-welcome
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            (event.currentTarget as HTMLElement).querySelector<HTMLElement>("[data-welcome-primary]")?.focus({ preventScroll: true });
          }}
          className="fixed inset-0 z-[80] overflow-y-auto bg-ground text-ink outline-none data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:duration-200"
        >
          <div className="mx-auto grid min-h-full w-full max-w-[100rem] grid-rows-[auto_1fr_auto] px-8 py-6 lg:px-14">
            <header className="flex items-center gap-3">
              <Mark className="size-9 text-ink" draw />
              <span className="text-title font-bold tracking-[-0.01em]">Homeostat</span>
            </header>

            <div className="grid items-center gap-10 py-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:gap-16">
              <div className="flex flex-col items-start">
                <motion.div {...rise(0.1)}>
                  <DialogPrimitive.Title className="max-w-[18ch] text-[clamp(2.25rem,3.4vw,3.75rem)] leading-[1.04] font-[650] tracking-[-0.025em] text-ink">
                    A home that senses, learns and balances itself
                  </DialogPrimitive.Title>
                  <p id="welcome-line" className="mt-5 max-w-[34ch] text-[1.375rem] leading-[1.9rem] text-ink-2">
                    With no new sensors: it reads the Wi-Fi, the meter and the sounds a house already has.
                  </p>
                </motion.div>
                <motion.div {...rise(0.22)} className="mt-9 flex flex-wrap items-center gap-3">
                  <Button variant="primary" size="lg" onClick={takeTour} data-welcome-primary>
                    <Route />
                    Take the 3-minute tour
                  </Button>
                  <Button size="lg" onClick={close} data-welcome-explore>
                    Explore on my own
                  </Button>
                </motion.div>
                <motion.p {...rise(0.3)} className="mt-9 flex flex-wrap items-center gap-x-2.5 gap-y-2 text-label text-ink-2">
                  <span className="inline-flex h-7 items-center gap-1.5 rounded-tag border border-line-strong px-2 text-meta font-medium text-ink">
                    <Database className="size-3.5" aria-hidden />
                    Real recordings where marked
                  </span>
                  <span className="hatch inline-flex h-7 items-center gap-1.5 rounded-tag border border-dashed border-line-strong px-2 text-meta font-medium text-ink">
                    <FlaskConical className="size-3.5" aria-hidden />
                    Simulated where hatched
                  </span>
                </motion.p>
              </div>

              <ol className="flex flex-col gap-3">
                {CAPABILITIES.map((capability, i) => (
                  <motion.li
                    key={capability.verb}
                    {...rise(0.18 + i * 0.06)}
                    className="grid grid-cols-[minmax(0,1fr)_minmax(0,17rem)] items-center gap-6 rounded-panel border border-line bg-well py-4 pr-4 pl-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,20rem)]"
                  >
                    <div>
                      <h2 className="text-view font-[650] tracking-[-0.01em] text-ink">{capability.verb}</h2>
                      <p className="mt-1 max-w-[36ch] text-body text-ink-2">{capability.line}</p>
                    </div>
                    <div className="aspect-[240/88] w-full">{capability.diagram}</div>
                  </motion.li>
                ))}
              </ol>
            </div>

            <footer className="flex flex-wrap items-center gap-x-6 gap-y-2 text-meta text-ink-3">
              <span className="inline-flex items-center gap-2">
                <Keys keys={["Enter"]} /> starts the tour
              </span>
              <span className="inline-flex items-center gap-2">
                <Keys keys={["Esc"]} /> goes straight in
              </span>
              <span className="inline-flex items-center gap-2">
                <Keys keys={["?"]} /> lists every shortcut, any time
              </span>
            </footer>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
