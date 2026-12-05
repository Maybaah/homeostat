import { create } from "zustand";
import { BEATS, type TourPart } from "./beats";
import type { StageOutcome } from "./stage";

const KEY = "homeostat-tour";

type Position = { step: number; part: number };

type TourState = Position & {
  active: boolean;
  stage: StageOutcome;
  start: () => void;
  stop: () => void;
  goTo: (step: number) => void;
  next: () => void;
  previous: () => void;
  setStage: (stage: StageOutcome) => void;
};

function clamp({ step, part }: Position): Position {
  const s = Math.min(BEATS.length - 1, Math.max(0, Math.trunc(step) || 0));
  return { step: s, part: Math.min(BEATS[s].parts.length - 1, Math.max(0, Math.trunc(part) || 0)) };
}

function restore(): Position & { active: boolean } {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<Position & { active: boolean }> | null;
    if (saved) return { ...clamp({ step: saved.step ?? 0, part: saved.part ?? 0 }), active: saved.active === true };
  } catch {
    /* private mode or a damaged entry: start from the beginning */
  }
  return { active: false, step: 0, part: 0 };
}

function persist(state: Position & { active: boolean }): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ active: state.active, step: state.step, part: state.part }));
  } catch {
    /* progress simply is not kept */
  }
}

export const isLastPart = ({ step, part }: Position): boolean => step === BEATS.length - 1 && part === BEATS[step].parts.length - 1;
export const isFirstPart = ({ step, part }: Position): boolean => step === 0 && part === 0;
export const partAt = ({ step, part }: Position): TourPart => BEATS[step].parts[part];

export const useTour = create<TourState>((set, get) => {
  const move = (position: Position, active = true) => {
    const next = { ...clamp(position), active };
    persist(next);
    set({ ...next, stage: "none" });
  };
  return {
    ...restore(),
    stage: "none",
    start: () => move(isLastPart(get()) ? { step: 0, part: 0 } : get()),
    stop: () => move(get(), false),
    goTo: (step) => move({ step, part: 0 }),
    next: () => {
      const { step, part } = get();
      if (isLastPart({ step, part })) return move({ step: 0, part: 0 }, false);
      move(part < BEATS[step].parts.length - 1 ? { step, part: part + 1 } : { step: step + 1, part: 0 });
    },
    previous: () => {
      const { step, part } = get();
      if (isFirstPart({ step, part })) return;
      move(part > 0 ? { step, part: part - 1 } : { step: step - 1, part: BEATS[step - 1].parts.length - 1 });
    },
    setStage: (stage) => set({ stage }),
  };
});
