import Anthropic from "@anthropic-ai/sdk";
import type {
  BetaContentBlockParam,
  BetaMessageParam,
} from "@anthropic-ai/sdk/resources/beta/messages/messages";

export const MODEL = "claude-sonnet-5-5";
const BETAS = ["server-side-fallback-2026-07-01"];

export type Attachment =
  | { kind: "image"; name: string; mediaType: string; data: string }
  | { kind: "pdf"; name: string; data: string }
  | { kind: "text"; name: string; text: string };

export type ChatTurn = { role: "user" | "assistant"; content: string };

export function client(apiKey: string) {
  return new Anthropic({ apiKey });
}

function attachmentBlocks(files: Attachment[]): BetaContentBlockParam[] {
  return files.map((f) => {
    if (f.kind === "image") {
      return {
        type: "image",
        source: { type: "base64", media_type: f.mediaType as "image/png", data: f.data },
      };
    }
    if (f.kind === "pdf") {
      return {
        type: "document",
        title: f.name,
        source: { type: "base64", media_type: "application/pdf", data: f.data },
      };
    }
    return {
      type: "document",
      title: f.name,
      source: { type: "text", media_type: "text/plain", data: f.text },
    };
  });
}

export function toMessages(turns: ChatTurn[], files: Attachment[] = []): BetaMessageParam[] {
  return turns.map((t, i) => {
    const isLastUser = i === turns.length - 1 && t.role === "user";
    if (!isLastUser || files.length === 0) return { role: t.role, content: t.content };
    return {
      role: "user",
      content: [...attachmentBlocks(files), { type: "text", text: t.content }],
    };
  });
}

export function streamChat(
  ai: Anthropic,
  opts: { system?: string; messages: BetaMessageParam[]; effort?: "low" | "medium" | "high" },
) {
  return ai.beta.messages.stream({
    model: MODEL,
    max_tokens: 64000,
    betas: BETAS,
    fallbacks: "default",
    output_config: { effort: opts.effort ?? "medium" },
    system: opts.system,
    messages: opts.messages,
  });
}

export async function askJson(
  ai: Anthropic,
  opts: {
    system?: string;
    messages: BetaMessageParam[];
    schema: Record<string, unknown>;
    effort?: "low" | "medium" | "high";
  },
) {
  const stream = ai.beta.messages.stream({
    model: MODEL,
    max_tokens: 32000,
    betas: BETAS,
    fallbacks: "default",
    output_config: {
      effort: opts.effort ?? "medium",
      format: { type: "json_schema", schema: opts.schema },
    },
    system: opts.system,
    messages: opts.messages,
  });
  const msg = await stream.finalMessage();
  if (msg.stop_reason === "refusal") {
    throw new Error("The model declined this request.");
  }
  const text = msg.content.flatMap((b) => (b.type === "text" ? [b.text] : [])).join("");
  return JSON.parse(text) as unknown;
}
