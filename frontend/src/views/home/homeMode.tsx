import { Component, type ReactNode } from "react";

export type HomeMode = "plan" | "graph" | "3d";

const KEY = "homeostat.home.mode";
let webgl: boolean | null = null;

export function webglAvailable(): boolean {
  if (webgl !== null) return webgl;
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
    webgl = gl !== null;
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
  } catch {
    webgl = false;
  }
  return webgl;
}

export function initialHomeMode(): HomeMode {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {}
  if (saved === "plan" || saved === "graph") return saved;
  return webglAvailable() ? "3d" : "plan";
}

export function rememberHomeMode(mode: HomeMode): void {
  try {
    localStorage.setItem(KEY, mode);
  } catch {}
}

export class Home3DBoundary extends Component<{ onError: (reason: string) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onError("The 3D view could not start in this browser, so the plan is showing instead.");
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}
