import { Mic, MicOff, ShieldCheck } from "lucide-react";
import { useEffect } from "react";
import { useEngine, useRooms } from "@/data";
import { cn } from "@/lib/utils";
import { MelSpectrogram } from "../hears/MelSpectrogram";
import { prettyClass } from "../hears/labels";
import { nodeSession, useNode, type Link } from "./nodeSession";

const LINK_TEXT: Record<Link, string> = {
  idle: "not connected yet",
  connecting: "connecting to the home",
  online: "connected to the home",
  reconnecting: "home not reachable, retrying",
};

function levelPercent(db: number | null): number {
  if (db === null) return 0;
  return Math.max(0, Math.min(100, ((db + 80) / 80) * 100));
}

export function NodeView() {
  const rooms = useRooms();
  const node = useNode();
  const listening = node.status === "listening";
  const last = node.heard[0];

  useEffect(() => {
    document.title = `${node.name} · Homeostat microphone`;
  }, [node.name]);

  useEffect(() => () => nodeSession.stop(), []);

  const roomName = (id: string | null | undefined) => rooms.find((r) => r.id === id)?.name ?? id ?? "no room";

  return (
    <main data-node={node.nodeId} data-node-status={node.status} data-link={node.link} className="min-h-dvh bg-ground text-ink">
      <div className="mx-auto flex w-full max-w-md flex-col gap-5 px-4 pt-6 pb-10">
        <header className="flex items-baseline justify-between gap-3">
          <h1 className="text-title font-semibold">Microphone node</h1>
          <span className={cn("flex items-center gap-1.5 text-meta", node.link === "reconnecting" ? "text-warn" : "text-ink-3")} role="status">
            <span className={cn("size-2 rounded-full", node.link === "online" ? "bg-good" : node.link === "reconnecting" ? "bg-warn" : "bg-line-strong")} aria-hidden />
            {LINK_TEXT[node.link]}
          </span>
        </header>

        <section className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5">
            <span className="text-meta text-ink-2">Name of this device</span>
            <input
              value={node.name}
              onChange={(event) => nodeSession.setName(event.target.value.slice(0, 40))}
              disabled={listening}
              aria-label="Node name"
              className="h-11 rounded-control border border-line-strong bg-well px-4 text-body text-ink disabled:opacity-60"
            />
          </label>
          <div className="flex flex-col gap-1.5">
            <span className="text-meta text-ink-2">Room it stands in</span>
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Room">
              {(rooms.length ? rooms : node.room ? [{ id: node.room, name: node.room }] : []).map((room) => (
                <button
                  key={room.id}
                  type="button"
                  role="radio"
                  aria-checked={room.id === node.room}
                  data-room={room.id}
                  onClick={() => void nodeSession.setRoom(room.id)}
                  className={cn(
                    "h-10 rounded-control border px-4 text-label font-medium transition-colors duration-100",
                    room.id === node.room ? "border-ink bg-ink text-ink-inverse" : "border-line-strong text-ink-2 hover:bg-hover",
                  )}
                >
                  {room.name}
                </button>
              ))}
              {rooms.length === 0 && !node.room && <span className="text-label text-ink-3">Rooms appear once the home answers.</span>}
            </div>
          </div>
        </section>

        <button
          type="button"
          data-action={listening ? "stop" : "start"}
          onClick={() => (listening ? nodeSession.stop() : void nodeSession.start(() => useEngine.getState().rooms))}
          disabled={node.status === "loading"}
          className={cn(
            "flex h-20 w-full items-center justify-center gap-3 rounded-panel text-title font-semibold transition-colors duration-100 disabled:opacity-70",
            listening ? "border border-line-strong bg-raised text-ink" : "bg-ink text-ink-inverse",
          )}
        >
          {listening ? <MicOff className="size-6" aria-hidden /> : <Mic className="size-6" aria-hidden />}
          {node.status === "loading" ? "Loading the sound model" : listening ? "Stop listening" : "Start listening"}
        </button>

        <p className="flex items-start gap-2 text-label text-ink-2">
          <ShieldCheck className="mt-0.5 size-4 shrink-0 text-good" aria-hidden />
          Audio never leaves this device. Only a label, a confidence and a loudness figure are sent.
        </p>

        {node.error && <p className="text-label text-crit" role="alert">{node.error}</p>}

        <section className="flex flex-col gap-2" aria-label="Live level">
          <div className="flex items-baseline justify-between">
            <span className="text-meta text-ink-2">Level</span>
            <span className="readout text-label text-ink" data-level>
              {node.levelDb === null ? "–" : `${node.levelDb.toFixed(0)} dBFS`}
            </span>
          </div>
          <div className="h-2 overflow-hidden rounded-control bg-line">
            <div className="h-full bg-sound transition-[width] duration-200" style={{ width: `${levelPercent(node.levelDb)}%` }} />
          </div>
          <MelSpectrogram seconds={4} axis={false} className="h-20" />
        </section>

        <section className="flex flex-col gap-2 rounded-panel border border-line bg-well p-4" aria-label="Current detection">
          <span className="text-meta text-ink-2">Heard last</span>
          {last ? (
            <>
              <p className="text-title font-semibold" data-heard={last.classId}>
                {prettyClass(last.classId || last.label)} <span className="readout text-ink-2">{last.confidence.toFixed(2)}</span>
              </p>
              <p className="text-label text-ink-2" data-delivery={last.delivery}>
                {last.delivery === "sent"
                  ? `Home told: ${last.message ?? prettyClass(last.classId)}${last.fusedWith?.length ? `, also heard by ${last.fusedWith.join(", ")}` : ""}`
                  : last.delivery === "queued"
                    ? "Not delivered yet; resent when the home answers"
                    : "Sending to the home"}
              </p>
            </>
          ) : (
            <p className="text-label text-ink-3">{listening ? "Listening. Nothing above threshold yet." : "Nothing yet."}</p>
          )}
        </section>

        <footer className="flex flex-col gap-1 text-meta text-ink-3">
          <span>
            Node <span className="readout">{node.nodeId}</span> in {roomName(node.room)}
            {listening && node.peers > 0 ? ` · ${node.peers} other microphone${node.peers === 1 ? "" : "s"} live` : ""}
          </span>
          {listening && (
            <span>
              {node.wakeLock === "held"
                ? "The screen stays on while listening."
                : "Keep the screen on: this browser cannot hold it awake, and listening stops when the screen locks."}
            </span>
          )}
        </footer>
      </div>
    </main>
  );
}
