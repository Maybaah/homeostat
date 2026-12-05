import { Cpu, Ear, House, Users, Waves, Waypoints, Zap, type LucideIcon } from "lucide-react";

export type ViewId = "home" | "senses" | "people" | "metabolism" | "hears" | "hardware" | "processes";

export type ViewInfo = { id: ViewId; path: string; label: string; purpose: string; icon: LucideIcon };

export const VIEWS: readonly ViewInfo[] = [
  { id: "home", path: "/", label: "Home", purpose: "The house as a graph of rooms: who is where, and what each room can do.", icon: House },
  { id: "senses", path: "/senses", label: "Senses", purpose: "Wi-Fi, power and sound, each from raw signal to what it tells the home.", icon: Waves },
  { id: "people", path: "/people", label: "People", purpose: "What each housemate prefers, and how the home settles a disagreement.", icon: Users },
  { id: "metabolism", path: "/metabolism", label: "Metabolism", purpose: "Where electricity, heat and water flow, and the cheapest, cleanest plan for today.", icon: Zap },
  { id: "hears", path: "/hears", label: "Hears", purpose: "Household sounds recognised in this tab. Audio never leaves the browser.", icon: Ear },
  { id: "hardware", path: "/hardware", label: "Hardware", purpose: "Real devices feeding the same pipeline, and the fridge camera.", icon: Cpu },
  { id: "processes", path: "/processes", label: "Processes", purpose: "Every model and algorithm at work, and the chain of causes behind each action.", icon: Waypoints },
];

export function viewByPath(pathname: string): ViewInfo | undefined {
  return VIEWS.find((view) => (view.path === "/" ? pathname === "/" : pathname.startsWith(view.path)));
}
