import { create } from "zustand";

export type Theme = "dark" | "light";

const KEY = "homeostat.theme";

function initial(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

type ThemeState = { theme: Theme; setTheme: (theme: Theme) => void; toggle: () => void };

export const useTheme = create<ThemeState>((set, get) => ({
  theme: initial(),
  setTheme: (theme) => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(KEY, theme);
    } catch {}
    set({ theme });
  },
  toggle: () => get().setTheme(get().theme === "dark" ? "light" : "dark"),
}));
