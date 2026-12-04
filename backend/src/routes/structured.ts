import type { JsonRequest } from "@hackathon418/shared";
import { askJson, client, toContents } from "../ai/gemini";
import type { Env } from "../env";
import { json } from "../http";

export async function structured(req: Request, env: Env) {
  const body = (await req.json()) as JsonRequest;
  const data = await askJson(client(env.GEMINI_API_KEY), {
    system: body.system,
    schema: body.schema,
    contents: toContents([{ role: "user", content: body.prompt }], body.files),
  });
  return json(data);
}
