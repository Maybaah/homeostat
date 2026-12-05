import type { Hysteresis, TimelineEntry } from "./types";

type ClassState = { on: boolean; run: number; startMs: number; lastEndMs: number; peak: number };

export class HysteresisDetector {
  private states = new Map<string, ClassState>();

  step(tMs: number, scores: Record<string, number>, config: Record<string, Hysteresis>) {
    const started: { id: string; score: number }[] = [];
    const updated: { id: string; score: number }[] = [];
    const ended: { id: string; peak: number }[] = [];
    for (const [id, h] of Object.entries(config)) {
      const v = scores[id] ?? 0;
      let s = this.states.get(id);
      if (!s) {
        s = { on: false, run: 0, startMs: 0, lastEndMs: -Infinity, peak: 0 };
        this.states.set(id, s);
      }
      if (!s.on) {
        s.run = v >= h.on ? s.run + 1 : 0;
        if (s.run >= h.minOnFrames && tMs - s.lastEndMs >= h.cooldownMs) {
          s.on = true;
          s.startMs = tMs;
          s.peak = v;
          started.push({ id, score: v });
        }
      } else if (v < h.off && tMs - s.startMs >= h.holdMs) {
        s.on = false;
        s.run = 0;
        s.lastEndMs = tMs;
        ended.push({ id, peak: s.peak });
      } else {
        s.peak = Math.max(s.peak, v);
        updated.push({ id, score: v });
      }
    }
    return { started, updated, ended };
  }

  isActive(id: string) {
    return this.states.get(id)?.on ?? false;
  }

  activeIds() {
    return [...this.states.entries()].filter(([, s]) => s.on).map(([id]) => id);
  }

  forget(id: string) {
    this.states.delete(id);
  }

  reset() {
    this.states.clear();
  }
}

export class Timeline {
  private entries: TimelineEntry[] = [];

  constructor(private readonly windowMs: number) {}

  add(e: TimelineEntry) {
    this.entries.push(e);
    this.prune(Date.parse(e.at));
  }

  end(id: string, endT: number, peak: number): TimelineEntry | undefined {
    for (let i = this.entries.length - 1; i >= 0; i--) {
      const e = this.entries[i];
      if (e.classId === id && e.endT === undefined) {
        e.endT = endT;
        e.peak = Math.max(e.peak, peak);
        return e;
      }
    }
    return undefined;
  }

  bump(id: string, confidence: number) {
    for (let i = this.entries.length - 1; i >= 0; i--) {
      const e = this.entries[i];
      if (e.classId === id && e.endT === undefined) {
        e.peak = Math.max(e.peak, confidence);
        return;
      }
    }
  }

  prune(nowMs: number) {
    const cut = nowMs - this.windowMs;
    this.entries = this.entries.filter((e) => Date.parse(e.at) + ((e.endT ?? e.t) - e.t) * 1000 >= cut);
  }

  list(): TimelineEntry[] {
    return this.entries.map((e) => ({ ...e }));
  }

  clear() {
    this.entries = [];
  }
}
