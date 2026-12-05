export type TimeCursorValue = { t: number; origin: string };

export type TimeCursor = {
  get: () => TimeCursorValue | null;
  set: (t: number | null, origin: string) => void;
  subscribe: (listener: () => void) => () => void;
};

/** One hovered instant shared by several plots. It lives outside React so a mouse move repaints only the plots that listen. */
export function createTimeCursor(): TimeCursor {
  let value: TimeCursorValue | null = null;
  const listeners = new Set<() => void>();
  return {
    get: () => value,
    set: (t, origin) => {
      if (t === null) {
        if (value === null || value.origin !== origin) return;
        value = null;
      } else {
        if (value && value.t === t && value.origin === origin) return;
        value = { t, origin };
      }
      for (const listener of listeners) listener();
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}
