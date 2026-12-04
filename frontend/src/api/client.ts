import type { ApiErrorBody, ChatRequest, DevicesResponse, HealthResponse, JsonRequest } from "@hackathon418/shared";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  const data = (await res.json().catch(() => null)) as (T & Partial<ApiErrorBody>) | null;
  if (!res.ok) throw new Error(data?.error ?? res.statusText);
  return data as T;
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export const getHealth = () => request<HealthResponse>("/api/health");

export const getDevices = () => request<DevicesResponse>("/api/devices");

export const askJson = <T>(body: JsonRequest) => request<T>("/api/json", post(body));

export async function streamChat(body: ChatRequest, onText: (delta: string) => void) {
  const res = await fetch("/api/chat", post(body));
  if (!res.ok || !res.body) {
    const data = (await res.json().catch(() => null)) as ApiErrorBody | null;
    throw new Error(data?.error ?? res.statusText);
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    onText(value);
  }
}
