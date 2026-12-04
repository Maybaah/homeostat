import type { ChatRequest } from "@hackathon418/shared";
import { client, streamChat, toContents } from "../ai/gemini";
import type { Env } from "../env";
import { describeError } from "../http";

export async function chat(req: Request, env: Env) {
  const body = (await req.json()) as ChatRequest;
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
