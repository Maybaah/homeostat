import type { ReactNode } from "react";
import { create } from "zustand";

export type MotionPref = "system" | "reduced" | "full";

const MOTION_KEY = "homeostat.motion";
const WELCOME_KEY = "homeostat.welcome";

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

function initialMotion(): MotionPref {
  const saved = read(MOTION_KEY);
  return saved === "reduced" || saved === "full" ? saved : "system";
}

function applyMotion(pref: MotionPref): void {
  if (pref === "system") delete document.documentElement.dataset.motion;
  else document.documentElement.dataset.motion = pref;
}

function welcomeAtStart(): boolean {
  const params = new URLSearchParams(window.location.search);
  if (params.has("welcome")) return params.get("welcome") !== "0";
  if (window.location.pathname === "/node" || window.location.pathname === "/kit") return false;
  // Automated browsers (screenshot and test scripts) land on the product itself unless they ask for the welcome.
  if (navigator.webdriver) return false;
  return read(WELCOME_KEY) !== "seen";
}

export type SettingsRow = { id: string; label: string; hint?: string; render: () => ReactNode };

type SettingsState = {
  motion: MotionPref;
  welcomeOpen: boolean;
  paletteOpen: boolean;
  helpOpen: boolean;
  rows: SettingsRow[];
  setMotion: (motion: MotionPref) => void;
  openWelcome: () => void;
  closeWelcome: () => void;
  setPalette: (open: boolean) => void;
  setHelp: (open: boolean) => void;
};

applyMotion(initialMotion());

export const useSettings = create<SettingsState>((set) => ({
  motion: initialMotion(),
  welcomeOpen: welcomeAtStart(),
  paletteOpen: false,
  helpOpen: false,
  rows: [],
  setMotion: (motion) => {
    applyMotion(motion);
    write(MOTION_KEY, motion);
    set({ motion });
  },
  openWelcome: () => set({ welcomeOpen: true, paletteOpen: false, helpOpen: false }),
  closeWelcome: () => {
    write(WELCOME_KEY, "seen");
    set({ welcomeOpen: false });
  },
  setPalette: (paletteOpen) => set(paletteOpen ? { paletteOpen, helpOpen: false } : { paletteOpen }),
  setHelp: (helpOpen) => set(helpOpen ? { helpOpen, paletteOpen: false } : { helpOpen }),
}));

/**
 * Adds a row to the settings popover (for example the currency switch). Call it once at module scope;
 * registering the same id again replaces the row. Returns a function that removes it.
 */
export function registerSettingsRow(row: SettingsRow): () => void {
  useSettings.setState((s) => ({ rows: [...s.rows.filter((r) => r.id !== row.id), row] }));
  return () => useSettings.setState((s) => ({ rows: s.rows.filter((r) => r.id !== row.id) }));
}

export function prefersReducedMotion(): boolean {
  const { motion } = useSettings.getState();
  if (motion !== "system") return motion === "reduced";
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
