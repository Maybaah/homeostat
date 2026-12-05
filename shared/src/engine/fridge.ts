import type { DataSource } from "./core";

export type FridgePath = "claude-cli" | "gemini" | "local-clip" | "fallback";

export type Box = { x: number; y: number; w: number; h: number };

export type Ingredient = { name: string; confidence: number; box?: Box };

export type DishIdea = {
  name: string;
  uses: string[];
  missing: string[];
  minutes?: number;
  url?: string;
  steps?: string[];
  coverage?: number;
};

export type FridgeAnalysis = {
  id: string;
  t: string;
  path: FridgePath;
  ingredients: Ingredient[];
  dishes: DishIdea[];
  imageUrl?: string;
  latencyMs: number;
  source: DataSource;
  imageSource?: "upload" | "camera";
  note?: string;
  model?: string;
};

export type FridgeAnalyzeRequest = { image?: string; useLatestFrame?: boolean };
export type FridgeAnalyzeResponse = { analysis: FridgeAnalysis };
