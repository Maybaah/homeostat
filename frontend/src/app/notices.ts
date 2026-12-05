import type { TraceEvent } from "@hackathon418/shared";
import { create } from "zustand";
import { useEngine } from "@/data";

export type NoticeSeverity = "crit" | "warn" | "good" | "info";

export type Notice = {
  id: string;
  key: string;
  severity: NoticeSeverity;
  title: string;
  body?: string;
  room?: string;
  t: string;
  traceId?: string;
  read: boolean;
  acknowledged: boolean;
  toast: boolean;
};

export type NoticeInput = Pick<Notice, "key" | "severity" | "title"> & Partial<Pick<Notice, "body" | "room" | "t" | "traceId">>;

const HISTORY = 40;
const QUIET_START_MS = 2500;
const REPEAT_MS = 45_000;
const startedAt = performance.now();
const lastRaised = new Map<string, number>();
let sequence = 0;

type NoticeState = {
  items: Notice[];
  push: (input: NoticeInput, options?: { silent?: boolean }) => void;
  dismissToast: (id: string) => void;
  dismissToasts: () => void;
  acknowledge: (id: string) => void;
  acknowledgeAll: () => void;
  markRead: () => void;
  clear: () => void;
};

export const useNotices = create<NoticeState>((set) => ({
  items: [],
  push: (input, options) => {
    const now = performance.now();
    const last = lastRaised.get(input.key);
    if (last !== undefined && now - last < REPEAT_MS) return;
    const silent = options?.silent ?? now - startedAt < QUIET_START_MS;
    if (!silent) lastRaised.set(input.key, now);
    const notice: Notice = {
      id: `n${++sequence}`,
      ...input,
      t: input.t ?? useEngine.getState().clock?.t ?? new Date().toISOString(),
      read: silent,
      acknowledged: silent || (input.severity !== "crit" && input.severity !== "warn"),
      toast: !silent,
    };
    set((s) => ({ items: [notice, ...s.items].slice(0, HISTORY) }));
  },
  dismissToast: (id) => set((s) => ({ items: s.items.map((n) => (n.id === id ? { ...n, toast: false } : n)) })),
  acknowledge: (id) => set((s) => ({ items: s.items.map((n) => (n.id === id ? { ...n, acknowledged: true, read: true, toast: false } : n)) })),
  dismissToasts: () => set((s) => (s.items.some((n) => n.toast) ? { items: s.items.map((n) => (n.toast ? { ...n, toast: false } : n)) } : s)),
  acknowledgeAll: () => set((s) => ({ items: s.items.map((n) => ({ ...n, acknowledged: true, read: true, toast: false })) })),
  markRead: () => set((s) => (s.items.some((n) => !n.read) ? { items: s.items.map((n) => (n.read ? n : { ...n, read: true })) } : s)),
  clear: () => set({ items: [] }),
}));

export function notify(input: NoticeInput, options?: { silent?: boolean }): void {
  useNotices.getState().push(input, options);
}

const HOME_EVENT_TITLE: Record<string, string> = {
  leak: "Water leak",
  drip: "Dripping tap",
  fall: "Impact: possible fall",
  smoke: "Smoke alarm",
  glass: "Glass breaking",
  fridge_anomaly: "Fridge sounds wrong",
  washing_done: "Washing finished",
  door: "Door",
};

function alertKind(text: string): string {
  if (/leak/i.test(text)) return "leak";
  if (/fall|impact/i.test(text)) return "fall";
  if (/smoke/i.test(text)) return "smoke";
  if (/glass/i.test(text)) return "glass";
  return text.toLowerCase();
}

function sentence(text: string): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

function roomName(room: string | undefined): string | undefined {
  return room ? sentence(room.replace(/[-_]/g, " ")) : undefined;
}

export function noticeFromTrace(event: TraceEvent): NoticeInput | null {
  const data = event.data ?? {};
  const base = { t: event.t, traceId: event.id, room: event.room };

  if (event.module.startsWith("audio.") && event.stage === "infer") {
    const severity = data.severity;
    const kind = typeof data.homeEvent === "string" ? data.homeEvent : "";
    if (severity !== "alert" && severity !== "warning") return null;
    const confidence = typeof data.confidence === "number" ? `${Math.round(data.confidence * 100)}% sure` : undefined;
    return {
      ...base,
      key: `alert:${kind || alertKind(event.title)}:${event.room ?? ""}`,
      severity: severity === "alert" ? "crit" : "warn",
      title: HOME_EVENT_TITLE[kind] ?? sentence(String(data.label ?? event.title).replace(/_/g, " ")),
      body: [roomName(event.room), "heard by the microphone", confidence].filter(Boolean).join(", "),
    };
  }
  if (event.stage === "act" && typeof data.output === "string" && data.output.endsWith("-alert") && data.on === true) {
    const kind = alertKind(String(data.label ?? event.title));
    const confidence = /(\d\.\d+)\s*$/.exec(String(data.label ?? event.title));
    return {
      ...base,
      key: `alert:${kind}:${event.room ?? ""}`,
      severity: "crit",
      title: HOME_EVENT_TITLE[kind] ?? "The home raised an alert",
      body: [roomName(event.room), "heard by the microphone", confidence ? `${Math.round(Number(confidence[1]) * 100)}% sure` : undefined].filter(Boolean).join(", "),
    };
  }
  if (event.module === "hardware.ingest" && event.title.startsWith("new device")) {
    return { ...base, key: `device:${event.title}`, severity: "good", title: "New device: first contact", body: sentence(event.title.replace(/^new device\s*/, "")) };
  }
  if (event.stage === "act" && /at its planned slot/.test(event.title)) {
    return { ...base, key: `plan:${event.title}`, severity: "info", title: "Plan applied", body: sentence(event.title) };
  }
  if (/skill/i.test(event.module + event.title) && /unlock|learn|new skill|gained/i.test(event.title)) {
    return { ...base, key: `skill:${event.title}`, severity: "good", title: "Skill unlocked", body: sentence(event.title) };
  }
  return null;
}

let listening = false;
const seen = new Set<string>();

export function startNotifications(): void {
  if (listening) return;
  listening = true;
  let last: TraceEvent[] | null = null;
  const sync = (trace: TraceEvent[]): void => {
    if (trace === last) return;
    last = trace;
    if (seen.size > 4000) seen.clear();
    for (const event of trace) {
      if (seen.has(event.id)) continue;
      seen.add(event.id);
      const input = noticeFromTrace(event);
      if (input) notify(input);
    }
  };
  sync(useEngine.getState().trace);
  useEngine.subscribe((state) => sync(state.trace));
}
