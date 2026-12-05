import { create } from "zustand";
import { BEATS } from "./beats";

type TourState = {
  active: boolean;
  index: number;
  start: () => void;
  stop: () => void;
  goTo: (index: number) => void;
  next: () => void;
  previous: () => void;
};

export const useTour = create<TourState>((set, get) => ({
  active: false,
  index: 0,
  start: () => set({ active: true, index: 0 }),
  stop: () => set({ active: false }),
  goTo: (index) => set({ index: Math.min(BEATS.length - 1, Math.max(0, index)) }),
  next: () => get().goTo(get().index + 1),
  previous: () => get().goTo(get().index - 1),
}));
