import type { HealthResponse } from "@hackathon418/shared";
import { MODEL } from "../ai/gemini";
import type { Env } from "../env";
import { json } from "../http";

export function health(_req: Request, env: Env) {
  const body: HealthResponse = { ok: true, model: MODEL, key: Boolean(env.GEMINI_API_KEY) };
  return json(body);
}
