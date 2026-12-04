import { ApiError } from "@google/genai";
import { askJson, client, MODEL, streamChat, toContents, type Attachment, type ChatTurn } from "./gemini";

interface Env {
  GEMINI_API_KEY: string;
  ASSETS: Fetcher;
}

type ChatBody = { system?: string; messages: ChatTurn[]; files?: Attachment[] };
type JsonBody = { system?: string; prompt: string; schema: Record<string, unknown>; files?: Attachment[] };

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });

function describeError(err: unknown): { error: string; status: number } {
  if (err instanceof ApiError) {
    if (err.status === 429) return { error: "Rate limited, try again in a moment.", status: 429 };
    if (/API_KEY_INVALID|API key not valid/i.test(err.message)) return { error: "Bad or missing GEMINI_API_KEY.", status: 500 };
    return { error: err.message, status: err.status || 500 };
  }
  return { error: err instanceof Error ? err.message : String(err), status: 500 };
}

function errorResponse(err: unknown) {
  const { error, status } = describeError(err);
  return json({ error }, status);
}

async function chat(req: Request, env: Env) {
  const body = (await req.json()) as ChatBody;
  const ai = client(env.GEMINI_API_KEY);

  const encoder = new TextEncoder();
  const out = new ReadableStream<Uint8Array>({
    async start(controller) {
      try {
        const deltas = streamChat(ai, { system: body.system, contents: toContents(body.messages, body.files) });
        for await (const delta of deltas) controller.enqueue(encoder.encode(delta));
      } catch (err) {
        controller.enqueue(encoder.encode(`\n\n[Error: ${describeError(err).error}]`));
      } finally {
        controller.close();
      }
    },
  });

  return new Response(out, { headers: { "content-type": "text/plain; charset=utf-8" } });
}

async function structured(req: Request, env: Env) {
  const body = (await req.json()) as JsonBody;
  const data = await askJson(client(env.GEMINI_API_KEY), {
    system: body.system,
    schema: body.schema,
    contents: toContents([{ role: "user", content: body.prompt }], body.files),
  });
  return json(data);
}

export default {
  async fetch(req, env): Promise<Response> {
    const { pathname } = new URL(req.url);
    try {
      if (pathname === "/api/health") return json({ ok: true, model: MODEL, key: Boolean(env.GEMINI_API_KEY) });
      if (pathname.startsWith("/api/") && !env.GEMINI_API_KEY) {
        return json({ error: "GEMINI_API_KEY is not set. Put it in .dev.vars locally or run `npx wrangler secret put GEMINI_API_KEY`." }, 500);
      }
      if (pathname === "/api/chat" && req.method === "POST") return await chat(req, env);
      if (pathname === "/api/json" && req.method === "POST") return await structured(req, env);
      if (pathname.startsWith("/api/")) return json({ error: "Not found" }, 404);
      return env.ASSETS.fetch(req);
    } catch (err) {
      return errorResponse(err);
    }
  },
} satisfies ExportedHandler<Env>;
