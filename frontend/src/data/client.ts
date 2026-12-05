import type { ClientMessage, EngineMessage, TwinControlRequest, TwinControlResponse } from "@hackathon418/shared";

export type ClientKind = "live" | "replay";
export type ConnectionStatus = "connecting" | "open" | "reconnecting" | "closed";
export type HttpMethod = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export type MessageListener = (message: EngineMessage) => void;
export type StatusListener = (status: ConnectionStatus) => void;
export type TimeRange = { start: string; end: string };

export interface EngineClient {
  readonly kind: ClientKind;
  readonly label: string;
  start(): void;
  stop(): void;
  subscribe(listener: MessageListener): () => void;
  onStatus(listener: StatusListener): () => void;
  send(message: ClientMessage): void;
  timeRange(): TimeRange | null;
  supports(method: HttpMethod, path: string): boolean;
  request<T>(method: HttpMethod, path: string, body?: unknown): Promise<T>;
  control(request: TwinControlRequest): Promise<TwinControlResponse>;
}

export class EngineRequestError extends Error {
  readonly status: number;
  readonly path: string;

  constructor(message: string, status: number, path: string) {
    super(message);
    this.name = "EngineRequestError";
    this.status = status;
    this.path = path;
  }
}

export class Emitter<T> {
  private listeners = new Set<(value: T) => void>();

  on(listener: (value: T) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit(value: T): void {
    for (const listener of this.listeners) listener(value);
  }
}
