import Anthropic from "@anthropic-ai/sdk";
import { askJson, client, MODEL, streamChat, toMessages, type Attachment, type ChatTurn } from "./claude";

interface Env {
  ANTHROPIC_API_KEY: string;
  ASSETS: Fetcher;
}

type ChatBody = { system?: string; messages: ChatTurn[]; files?: Attachment[] };
type JsonBody = { system?: string; prompt: string; schema: Record<string, unknown>; files?: Attachment[] };

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });

function errorResponse(err: unknown) {
  if (err instanceof Anthropic.RateLimitError) return json({ error: "Rate limited, try again in a moment." }, 429);
  if (err instanceof Anthropic.AuthenticationError) return json({ error: "Bad or missing ANTHROPIC_API_KEY." }, 500);
  if (err instanceof Anthropic.APIError) return json({ error: err.message }, err.status ?? 500);
  return json({ error: err instanceof Error ? err.message : String(err) }, 500);
}

async function chat(req: Request, env: Env) {
  const body = (await req.json()) as ChatBody;
  const stream = streamChat(client(env.ANTHROPIC_API_KEY), {
    system: body.system,
    messages: toMessages(body.messages, body.files),
  });

  const encoder = new TextEncoder();
  const out = new ReadableStream<Uint8Array>({
    async start(controller) {
      try {
        stream.on("text", (delta) => controller.enqueue(encoder.encode(delta)));
        const final = await stream.finalMessage();
        if (final.stop_reason === "refusal") {
          controller.enqueue(encoder.encode("\n\n[The model declined this request.]"));
        }
      } catch (err) {
        controller.enqueue(encoder.encode(`\n\n[Error: ${err instanceof Error ? err.message : String(err)}]`));
      } finally {
        controller.close();
      }
    },
  });

  return new Response(out, { headers: { "content-type": "text/plain; charset=utf-8" } });
}

async function structured(req: Request, env: Env) {
  const body = (await req.json()) as JsonBody;
  const data = await askJson(client(env.ANTHROPIC_API_KEY), {
    system: body.system,
    schema: body.schema,
    messages: toMessages([{ role: "user", content: body.prompt }], body.files),
  });
  return json(data);
}

export default {
  async fetch(req, env): Promise<Response> {
    const { pathname } = new URL(req.url);
    try {
      if (pathname === "/api/health") return json({ ok: true, model: MODEL, key: Boolean(env.ANTHROPIC_API_KEY) });
      if (pathname.startsWith("/api/") && !env.ANTHROPIC_API_KEY) {
        return json({ error: "ANTHROPIC_API_KEY is not set. Put it in .dev.vars locally or run `npx wrangler secret put ANTHROPIC_API_KEY`." }, 500);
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
