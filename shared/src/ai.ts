export type Attachment =
  | { kind: "image"; name: string; mediaType: string; data: string }
  | { kind: "pdf"; name: string; data: string }
  | { kind: "text"; name: string; text: string };

export type ChatTurn = { role: "user" | "assistant"; content: string };

export type ChatRequest = { system?: string; messages: ChatTurn[]; files?: Attachment[] };

export type JsonRequest = {
  system?: string;
  prompt: string;
  schema: Record<string, unknown>;
  files?: Attachment[];
};
