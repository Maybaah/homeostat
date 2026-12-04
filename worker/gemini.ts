import { ApiError, FinishReason, GoogleGenAI, type Content, type Part } from "@google/genai";

export const MODELS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash"];
export const MODEL = MODELS[0];

async function withFallback<T>(call: (model: string) => Promise<T>): Promise<T> {
  let lastError: unknown;
  for (const model of MODELS) {
    try {
      return await call(model);
    } catch (err) {
      if (!(err instanceof ApiError) || ![429, 500, 503].includes(err.status)) throw err;
      lastError = err;
    }
  }
  throw lastError;
}

export type Attachment =
  | { kind: "image"; name: string; mediaType: string; data: string }
  | { kind: "pdf"; name: string; data: string }
  | { kind: "text"; name: string; text: string };

export type ChatTurn = { role: "user" | "assistant"; content: string };

const BLOCKED = new Set<string>([
  FinishReason.SAFETY,
  FinishReason.PROHIBITED_CONTENT,
  FinishReason.BLOCKLIST,
  FinishReason.SPII,
]);

export function client(apiKey: string) {
  return new GoogleGenAI({ apiKey });
}

function attachmentParts(files: Attachment[]): Part[] {
  return files.map((f) => {
    if (f.kind === "image") return { inlineData: { mimeType: f.mediaType, data: f.data } };
    if (f.kind === "pdf") return { inlineData: { mimeType: "application/pdf", data: f.data } };
    return { text: `File "${f.name}":\n${f.text}` };
  });
}

export function toContents(turns: ChatTurn[], files: Attachment[] = []): Content[] {
  return turns.map((t, i) => {
    const role = t.role === "assistant" ? "model" : "user";
    const isLastUser = i === turns.length - 1 && t.role === "user";
    const parts: Part[] = isLastUser ? [...attachmentParts(files), { text: t.content }] : [{ text: t.content }];
    return { role, parts };
  });
}

export async function* streamChat(ai: GoogleGenAI, opts: { system?: string; contents: Content[] }) {
  const stream = await withFallback((model) =>
    ai.models.generateContentStream({
      model,
      contents: opts.contents,
      config: { systemInstruction: opts.system },
    }),
  );
  for await (const chunk of stream) {
    if (chunk.text) yield chunk.text;
    const reason = chunk.candidates?.[0]?.finishReason;
    if ((reason && BLOCKED.has(reason)) || chunk.promptFeedback?.blockReason) {
      yield "\n\n[The model declined this request.]";
    }
  }
}

export async function askJson(
  ai: GoogleGenAI,
  opts: { system?: string; contents: Content[]; schema: Record<string, unknown> },
) {
  const res = await withFallback((model) =>
    ai.models.generateContent({
      model,
      contents: opts.contents,
      config: {
        systemInstruction: opts.system,
        responseMimeType: "application/json",
        responseJsonSchema: opts.schema,
      },
    }),
  );
  const reason = res.candidates?.[0]?.finishReason;
  if ((reason && BLOCKED.has(reason)) || res.promptFeedback?.blockReason || !res.text) {
    throw new Error("The model declined this request.");
  }
  return JSON.parse(res.text) as unknown;
}
