import type { Env } from "./env";
import { errorResponse, json } from "./http";
import { chat } from "./routes/chat";
import { devices } from "./routes/devices";
import { health } from "./routes/health";
import { structured } from "./routes/structured";

type Handler = (req: Request, env: Env) => Response | Promise<Response>;

const routes: Record<string, Handler> = {
  "GET /api/health": health,
  "GET /api/devices": devices,
  "POST /api/chat": chat,
  "POST /api/json": structured,
};

const NEEDS_AI = new Set(["/api/chat", "/api/json"]);

export default {
  async fetch(req, env): Promise<Response> {
    const { pathname } = new URL(req.url);
    if (!pathname.startsWith("/api/")) return env.ASSETS.fetch(req);
    const handler = routes[`${req.method} ${pathname}`];
    if (!handler) return json({ error: "Not found" }, 404);
    if (NEEDS_AI.has(pathname) && !env.GEMINI_API_KEY) {
      return json({ error: "GEMINI_API_KEY is not set. Put it in backend/.dev.vars locally or run `npx wrangler secret put GEMINI_API_KEY` in backend/." }, 500);
    }
    try {
      return await handler(req, env);
    } catch (err) {
      return errorResponse(err);
    }
  },
} satisfies ExportedHandler<Env>;
