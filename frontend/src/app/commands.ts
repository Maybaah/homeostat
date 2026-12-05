import type { TwinControlRequest } from "@hackathon418/shared";
import { engine, useEngine } from "@/data";
import { useTheme } from "@/design/theme";
import { BEATS } from "@/tour/beats";
import { useTour } from "@/tour/store";
import { notify } from "./notices";
import { useSettings } from "./settings";
import { VIEWS } from "./views";

export const SPEEDS = [1, 10, 60, 600] as const;

export const SCENARIOS: readonly { id: string; label: string; hint: string }[] = [
  { id: "morning-rush", label: "Morning rush", hint: "Three people, one bathroom, kettle and toaster" },
  { id: "hoodie-day", label: "Hoodie day", hint: "Ava dresses warmer, the living room re-decides" },
  { id: "light-conflict", label: "Light conflict", hint: "Ben loves light, Cleo does not" },
  { id: "kettle", label: "Kettle", hint: "A 2.8 kW load appears in the mains" },
  { id: "leak", label: "Leak", hint: "Water runs in an empty house" },
  { id: "fall", label: "Fall", hint: "Ben is home alone and falls in the hall" },
  { id: "empty-house", label: "Empty house", hint: "Everyone out: lights off, heating set back" },
];

function navigate(path: string): void {
  void import("./router").then(({ router }) => router.navigate(path));
}

export const canControlTwin = (): boolean => engine.supports("POST", "/twin/control");

function needsEngine(what: string): void {
  notify({ key: `replay:${what}`, severity: "info", title: `${what} needs the engine`, body: "This page is playing a recording, so the twin cannot be steered." }, { silent: false });
}

export function goToView(index: number): void {
  const view = VIEWS[index];
  if (view) navigate(view.path);
}

export function togglePlay(): void {
  const clock = useEngine.getState().clock;
  if (!clock) return;
  void (clock.playing ? engine.pause() : engine.play()).catch(() => needsEngine("The clock"));
}

export function setSpeed(speed: number): void {
  void engine.setSpeed(speed).catch(() => needsEngine("Clock speed"));
}

export function stepSpeed(direction: 1 | -1): void {
  const current = useEngine.getState().clock?.speed ?? 1;
  const nearest = SPEEDS.reduce((best, s, i) => (Math.abs(s - current) < Math.abs(SPEEDS[best] - current) ? i : best), 0);
  const next = SPEEDS[Math.min(SPEEDS.length - 1, Math.max(0, nearest + direction))];
  if (next !== current) setSpeed(next);
}

export function runScenario(id: string): void {
  const scenario = SCENARIOS.find((s) => s.id === id);
  if (!canControlTwin()) return needsEngine("A scenario");
  void engine
    .control({ action: "scenario", scenario: id } as TwinControlRequest)
    .then(() => notify({ key: `scenario:${id}:${Date.now()}`, severity: "info", title: `Scenario: ${scenario?.label ?? id}`, body: scenario?.hint }, { silent: false }))
    .catch(() => needsEngine("A scenario"));
}

export function toggleTour(): void {
  const tour = useTour.getState();
  if (tour.active) tour.stop();
  else tour.start();
}

export function startTourAt(step: number): void {
  useSettings.getState().closeWelcome();
  useTour.getState().goTo(step);
}

export function toggleTheme(): void {
  useTheme.getState().toggle();
}

export function focusRoom(id: string): void {
  engine.focusRoom(id);
  navigate(`/?room=${encodeURIComponent(id)}`);
}

export function showPerson(id: string): void {
  navigate(`/people?person=${encodeURIComponent(id)}`);
}

export type Command = { id: string; group: string; label: string; hint?: string; keys?: string[]; keywords?: string; run: () => void };

export function buildCommands(): Command[] {
  const state = useEngine.getState();
  const playing = state.clock?.playing ?? false;
  const theme = useTheme.getState().theme;
  const settings = useSettings.getState();
  return [
    ...VIEWS.map((view, i) => ({ id: `view:${view.id}`, group: "Go to", label: view.label, hint: view.purpose, keys: [String(i + 1)], keywords: "view open jump", run: () => goToView(i) })),
    ...SCENARIOS.map((s) => ({ id: `scenario:${s.id}`, group: "Run a scenario", label: s.label, hint: s.hint, keywords: "twin scenario stage scene", run: () => runScenario(s.id) })),
    { id: "clock:toggle", group: "Clock", label: playing ? "Pause the clock" : "Run the clock", keys: ["Space"], keywords: "play pause stop resume", run: togglePlay },
    ...SPEEDS.map((s) => ({ id: `clock:${s}`, group: "Clock", label: `Speed ${s}x`, hint: s === 1 ? "Real time" : `${s} seconds of the home per second`, keywords: "speed faster slower", run: () => setSpeed(s) })),
    ...BEATS.map((beat, i) => ({ id: `tour:${beat.id}`, group: "Tour", label: `Step ${i + 1}: ${beat.title}`, keywords: "tour guide walkthrough", run: () => startTourAt(i) })),
    ...state.people.map((p) => ({ id: `person:${p.id}`, group: "People", label: p.name, hint: "Preferences and comfort", keywords: "person housemate select", run: () => showPerson(p.id) })),
    ...state.rooms.map((r) => ({ id: `room:${r.id}`, group: "Rooms", label: r.name, hint: "Focus this room on the plan", keywords: "room select focus", run: () => focusRoom(r.id) })),
    { id: "theme", group: "Appearance", label: theme === "dark" ? "Switch to the light theme" : "Switch to the dark theme", keywords: "theme dark light appearance", run: toggleTheme },
    { id: "welcome", group: "Help", label: "Show the welcome", keywords: "intro about onboarding", run: settings.openWelcome },
    { id: "shortcuts", group: "Help", label: "Keyboard shortcuts", keys: ["?"], keywords: "help keys", run: () => settings.setHelp(true) },
  ];
}

export function matchCommands(commands: Command[], query: string): Command[] {
  const tokens = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return commands;
  const scored: { command: Command; score: number }[] = [];
  for (const command of commands) {
    const label = command.label.toLowerCase();
    const hay = `${label} ${command.group.toLowerCase()} ${command.keywords ?? ""} ${(command.hint ?? "").toLowerCase()}`;
    if (!tokens.every((token) => hay.includes(token))) continue;
    const score = tokens.reduce((sum, token) => sum + (label.startsWith(token) ? 3 : label.includes(token) ? 2 : 1), 0);
    scored.push({ command, score });
  }
  return scored.sort((a, b) => b.score - a.score).map((s) => s.command);
}
