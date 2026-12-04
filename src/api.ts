export type Attachment =
  | { kind: "image"; name: string; mediaType: string; data: string }
  | { kind: "pdf"; name: string; data: string }
  | { kind: "text"; name: string; text: string };

export type ChatTurn = { role: "user" | "assistant"; content: string };

export async function streamChat(
  body: { system?: string; messages: ChatTurn[]; files?: Attachment[] },
  onText: (delta: string) => void,
) {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) {
    const data = (await res.json().catch(() => null)) as { error?: string } | null;
    throw new Error(data?.error ?? res.statusText);
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    onText(value);
  }
}

export async function askJson<T>(body: {
  system?: string;
  prompt: string;
  schema: Record<string, unknown>;
  files?: Attachment[];
}): Promise<T> {
  const res = await fetch("/api/json", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = (await res.json()) as T & { error?: string };
  if (!res.ok) throw new Error(data?.error ?? res.statusText);
  return data as T;
}
