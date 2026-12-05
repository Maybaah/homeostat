import type {
  ClientMessage,
  EngineErrorResponse,
  EngineMessage,
  TwinControlRequest,
  TwinControlResponse,
} from "@hackathon418/shared";
import {
  Emitter,
  EngineRequestError,
  type ConnectionStatus,
  type EngineClient,
  type HttpMethod,
  type MessageListener,
  type StatusListener,
} from "./client";

const BASE = "/engine";
const BACKOFF_MS = [500, 1000, 2000, 4000, 8000];
const PING_MS = 15000;

export class LiveEngineClient implements EngineClient {
  readonly kind = "live" as const;
  readonly label = "Engine";

  private messages = new Emitter<EngineMessage>();
  private statuses = new Emitter<ConnectionStatus>();
  private socket: WebSocket | null = null;
  private attempt = 0;
  private stopped = true;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private pingTimer: ReturnType<typeof setInterval> | undefined;
  private outbox: ClientMessage[] = [];

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.statuses.emit("connecting");
    this.open();
  }

  stop(): void {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    clearInterval(this.pingTimer);
    this.socket?.close();
    this.socket = null;
    this.statuses.emit("closed");
  }

  subscribe(listener: MessageListener): () => void {
    return this.messages.on(listener);
  }

  onStatus(listener: StatusListener): () => void {
    return this.statuses.on(listener);
  }

  send(message: ClientMessage): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message));
    else if (message.type !== "ping") this.outbox = [message];
  }

  supports(): boolean {
    return true;
  }

  timeRange(): null {
    return null;
  }

  async request<T>(method: HttpMethod, path: string, body?: unknown): Promise<T> {
    const response = await fetch(BASE + path, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) {
      let detail = `${method} ${path} failed with ${response.status}`;
      try {
        const error = (await response.json()) as Partial<EngineErrorResponse>;
        if (typeof error.detail === "string") detail = error.detail;
      } catch {}
      throw new EngineRequestError(detail, response.status, path);
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  control(request: TwinControlRequest): Promise<TwinControlResponse> {
    return this.request<TwinControlResponse>("POST", "/twin/control", request);
  }

  private open(): void {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${location.host}${BASE}/ws`);
    this.socket = socket;

    socket.onopen = () => {
      this.attempt = 0;
      this.statuses.emit("open");
      for (const message of this.outbox) socket.send(JSON.stringify(message));
      this.outbox = [];
      clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => this.send({ type: "ping", t: Date.now() }), PING_MS);
    };

    socket.onmessage = (event) => {
      if (typeof event.data !== "string") return;
      let message: EngineMessage;
      try {
        message = JSON.parse(event.data) as EngineMessage;
      } catch {
        return;
      }
      if (message && typeof message.type === "string") this.messages.emit(message);
    };

    socket.onclose = () => {
      clearInterval(this.pingTimer);
      if (this.stopped || this.socket !== socket) return;
      this.statuses.emit("reconnecting");
      const delay = BACKOFF_MS[Math.min(this.attempt, BACKOFF_MS.length - 1)];
      this.attempt += 1;
      this.retryTimer = setTimeout(() => this.open(), delay);
    };

    socket.onerror = () => socket.close();
  }
}

export async function engineIsUp(timeoutMs = 1500): Promise<boolean> {
  try {
    const response = await fetch(`${BASE}/health`, { signal: AbortSignal.timeout(timeoutMs) });
    if (!response.ok) return false;
    const health = (await response.json()) as { ok?: unknown };
    return health.ok === true;
  } catch {
    return false;
  }
}
