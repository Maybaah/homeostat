import { ApiError } from "@google/genai";

export const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });

export function describeError(err: unknown): { error: string; status: number } {
  if (err instanceof ApiError) {
    if (err.status === 429) return { error: "Rate limited, try again in a moment.", status: 429 };
    if (/API_KEY_INVALID|API key not valid/i.test(err.message)) return { error: "Bad or missing GEMINI_API_KEY.", status: 500 };
    return { error: err.message, status: err.status || 500 };
  }
  return { error: err instanceof Error ? err.message : String(err), status: 500 };
}

export function errorResponse(err: unknown) {
  const { error, status } = describeError(err);
  return json({ error }, status);
}
