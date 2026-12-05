import type { DataSource } from "./core";

export type FridgePath = "gemini" | "local-clip" | "fallback";

export type Ingredient = { name: string; confidence: number };

export type DishIdea = { name: string; uses: string[]; missing: string[]; minutes?: number; url?: string };

export type FridgeAnalysis = {
  id: string;
  t: string;
  path: FridgePath;
  ingredients: Ingredient[];
  dishes: DishIdea[];
  imageUrl?: string;
  latencyMs: number;
  source: DataSource;
};

export type FridgeAnalyzeRequest = { image?: string; useLatestFrame?: boolean };
export type FridgeAnalyzeResponse = { analysis: FridgeAnalysis };
