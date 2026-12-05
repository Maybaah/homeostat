import type { AudioEventSource, DataSource, Severity } from "@hackathon418/shared";
import { CircleDot, Info, Smartphone, Trash2, TriangleAlert } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useAudioEvents, useMode, useRooms } from "@/data";
import { formatClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Panel, SourceBadge } from "@/primitives";
import { audioSession, useAudioSession } from "./audioSession";
import { BROWSER_SOURCE, prettyClass, REPLACED_SENSORS } from "./labels";
import { useAudioNodes } from "./useAudioNodes";

const EXAMPLES = 5;
const CLIP_MS = 3000;

type Row = {
  id: string;
  time: string;
  message: string;
  confidence: number;
  severity: Severity;
  kind: string;
  room: string;
  origin: string;
  source: DataSource;
  sources?: AudioEventSource[];
};

const dbText = (db: number | undefined | null) => (db === undefined || db === null ? "" : ` ${Math.round(db)} dB`);

function useHomeEventRows(): Row[] {
  const events = useAudioEvents();
  const heard = useAudioSession((s) => s.heard);
  const rooms = useRooms();
  return useMemo(() => {
    const roomName = (id: string | null) => (id ? (rooms.find((r) => r.id === id)?.name ?? id) : "this room");
    const fromEngine = events
      .slice(-40)
      .reverse()
      .map<Row>((event) => ({
        id: event.id,
        time: formatClock(event.t),
        message: event.homeEvent?.message ?? `${prettyClass(event.label)} · ${roomName(event.room)}`,
        confidence: event.confidence,
        severity: event.homeEvent?.severity ?? "info",
        kind: event.fewShot ? "custom" : (event.homeEvent?.kind ?? "other"),
        room: roomName(event.room),
        origin: event.origin === "twin" ? "twin" : event.sources?.length ? `${event.sources.length} mic${event.sources.length === 1 ? "" : "s"}` : event.origin === "browser" ? "this tab" : "device",
        source: event.source,
        sources: event.sources,
      }));
    const local = heard
      .filter((h) => h.delivery === "local" || h.delivery === "failed")
      .map<Row>((h) => ({
        id: h.id,
        time: new Date(h.at).toLocaleTimeString("en-GB"),
        message: `${h.label} · ${roomName(h.room)}`,
        confidence: h.confidence,
        severity: "info",
        kind: h.homeEvent,
        room: roomName(h.room),
        origin: "this tab, not sent",
        source: BROWSER_SOURCE,
      }));
    return [...local, ...fromEngine];
  }, [events, heard, rooms]);
}

export function SensorGrid() {
  const rows = useHomeEventRows();
  const count = REPLACED_SENSORS.length - 1;
  return (
    <Panel title={`One microphone instead of ${count} sensors`} className="shrink-0">
      <ul data-tour="hears-sensors" className="grid grid-cols-2 gap-1.5 xl:grid-cols-3">
        {REPLACED_SENSORS.map((sensor) => {
          const index = rows.findIndex((row) => (sensor.events as string[]).includes(row.kind));
          const hit = index >= 0 ? rows[index] : undefined;
          return (
            <li
              key={sensor.id}
              data-sensor={sensor.id}
              data-lit={hit ? "true" : "false"}
              className={cn("flex min-w-0 items-center gap-2 rounded-tag border px-2 py-1.5 transition-colors duration-200", hit ? (index === 0 ? "border-ink bg-raised" : "border-line-strong") : "border-line-soft")}
            >
              <sensor.icon className={cn("size-5 shrink-0", hit ? "text-sound" : "text-ink-3")} aria-hidden />
              <span className="flex min-w-0 flex-col leading-tight">
                <span className={cn("truncate text-meta", hit ? "font-semibold text-ink" : "text-ink-2")}>{sensor.label}</span>
                <span className="readout truncate text-meta text-ink-3">{hit ? `${hit.confidence.toFixed(2)} · ${hit.room}` : "not heard yet"}</span>
              </span>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

export function MicNodes() {
  const nodes = useAudioNodes();
  const rooms = useRooms();
  if (nodes.length === 0) return null;
  const roomName = (id: string) => rooms.find((r) => r.id === id)?.name ?? id;
  return (
    <Panel title="Microphone nodes" note="phones running /node; same sound merged into one event" className="shrink-0">
      <ul data-tour="hears-nodes" className="flex flex-col">
        {nodes.map((n) => (
          <li key={n.nodeId} data-mic-node={n.nodeId} className="flex items-center gap-2 border-t border-line-soft py-1 first:border-t-0">
            <Smartphone className="size-4 shrink-0 text-sound" aria-hidden />
            <span className="min-w-0 flex-1 truncate text-label text-ink">
              {n.nodeName} <span className="text-ink-2">· {roomName(n.room)}</span>
            </span>
            <span className="readout shrink-0 text-meta text-ink-2">{n.levelDb === undefined ? "–" : `${Math.round(n.levelDb)} dBFS`}</span>
            <span className="readout w-40 shrink-0 truncate text-right text-meta text-ink-3">
              {n.lastLabel ? `${prettyClass(n.lastLabel)} ${formatClock(n.lastHeard ?? n.lastSeen)}` : "nothing heard yet"}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export function HomeEvents() {
  const rows = useHomeEventRows();
  const mode = useMode();
  return (
    <Panel title="Home events" note={mode === "replay" ? "recording: nothing is sent" : "what the home was told"} className="min-h-40 flex-1" bodyClassName="scroll-quiet overflow-y-auto">
      {rows.length === 0 ? (
        <p className="text-label text-ink-2">No events yet. Sounds the microphone, a sample or the twin produce are listed here, newest first.</p>
      ) : (
        <ol data-tour="hears-timeline">
          {rows.map((row) => {
            const Icon = row.severity === "info" ? Info : TriangleAlert;
            const hasConfidence = /\d\.\d\d$/.test(row.message);
            return (
              <li key={row.id} data-event-sources={row.sources?.map((s) => s.nodeId).join(",")} className="flex flex-wrap items-center gap-x-2 border-t border-line-soft py-1 first:border-t-0">
                <span className="readout shrink-0 text-meta text-ink-3">{row.time}</span>
                <Icon className={cn("size-4 shrink-0", row.severity === "alert" ? "text-crit" : row.severity === "warning" ? "text-warn" : "text-ink-3")} aria-hidden />
                <span className="min-w-0 flex-1 truncate text-label text-ink">
                  {row.message}
                  {!hasConfidence && <span className="readout text-ink-2"> · {row.confidence.toFixed(2)}</span>}
                </span>
                <span className="shrink-0 text-meta text-ink-3">{row.origin}</span>
                <SourceBadge source={row.source} size="dot" />
                {row.sources && row.sources.length > 1 && (
                  <span className="w-full truncate pl-[4.25rem] text-meta text-ink-3">
                    heard by{" "}
                    {row.sources.map((s, i) => (
                      <span key={s.nodeId}>
                        {i > 0 && ", "}
                        <span className={i === 0 ? "text-ink-2" : undefined}>{s.nodeName}</span>
                        <span className="readout">
                          {" "}
                          {s.room} {s.confidence.toFixed(2)}
                          {dbText(s.levelDb)}
                        </span>
                      </span>
                    ))}
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}

export function TeachSound() {
  const listening = useAudioSession((s) => s.listening);
  const prototypes = useAudioSession((s) => s.prototypes);
  const heard = useAudioSession((s) => s.heard);
  const [name, setName] = useState("");
  const [clips, setClips] = useState<Float32Array[]>([]);
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const barRef = useRef<HTMLSpanElement | null>(null);
  const label = name.trim();

  const record = async () => {
    if (!label || recording || busy) return;
    setRecording(true);
    setNote(null);
    barRef.current?.animate([{ width: "0%" }, { width: "100%" }], { duration: CLIP_MS, easing: "linear" });
    try {
      const clip = await audioSession.recordClip(CLIP_MS);
      const next = [...clips, clip];
      setClips(next);
      if (next.length >= EXAMPLES) {
        setBusy(true);
        await audioSession.teach(label, next);
        setNote({ text: `Learned "${label}" from ${next.length} examples. Make the sound again to see it detected.`, bad: false });
        setClips([]);
        setName("");
      }
    } catch (cause) {
      setNote({ text: cause instanceof Error ? cause.message : "Recording failed.", bad: true });
      setClips([]);
    } finally {
      setRecording(false);
      setBusy(false);
    }
  };

  return (
    <Panel title="Teach a sound" note={`${EXAMPLES} examples`} source={BROWSER_SOURCE} className="shrink-0" bodyClassName="flex flex-col gap-2">
      <div data-tour="hears-teach" className="flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Name it, for example cat flap"
            aria-label="Name of the new sound"
            maxLength={32}
            disabled={recording || busy || clips.length > 0}
            className="h-10 min-w-0 flex-1 rounded-control border border-line-strong bg-well px-4 text-label text-ink placeholder:text-ink-3 disabled:opacity-60"
          />
          <Button
            variant={label && listening ? "primary" : "outline"}
            disabled={!listening || !label || recording || busy}
            title={!listening ? "Enable the microphone first" : !label ? "Give the sound a name first" : undefined}
            onClick={() => void record()}
            data-tour="hears-teach-record"
          >
            <CircleDot aria-hidden />
            {busy ? "Learning" : recording ? "Recording" : `Record example ${Math.min(EXAMPLES, clips.length + 1)} of ${EXAMPLES}`}
          </Button>
        </div>
        <div className="flex items-center gap-1.5" role="progressbar" aria-label="Examples recorded" aria-valuemin={0} aria-valuemax={EXAMPLES} aria-valuenow={clips.length}>
          {Array.from({ length: EXAMPLES }, (_, i) => (
            <span key={i} className="h-2 flex-1 overflow-hidden rounded-control bg-line">
              {i < clips.length && <span className="block size-full bg-ink" />}
              {i === clips.length && <span ref={barRef} className={cn("block h-full bg-ink-2", recording ? "" : "w-0")} style={{ width: recording ? undefined : 0 }} />}
            </span>
          ))}
        </div>
        <p className={cn("text-meta", note?.bad ? "text-crit" : "text-ink-2")} role="status">
          {note?.text ?? (listening ? "Each example is turned into a fingerprint in this tab. The recordings are not kept." : "Enable the microphone to record examples.")}
        </p>
        {prototypes.length > 0 && (
          <ul data-tour="hears-taught" className="flex flex-col">
            {prototypes.map((proto) => {
              const last = heard.find((h) => h.fewShot && h.label === proto.label);
              return (
                <li key={proto.label} data-taught={proto.label} className="flex items-center gap-2 border-t border-line-soft py-1">
                  <span className="min-w-0 flex-1 truncate text-label font-semibold text-ink">{proto.label}</span>
                  <span className="readout shrink-0 text-meta text-ink-2">{last ? `heard ${last.confidence.toFixed(2)}` : `${proto.examples} examples`}</span>
                  <Button size="sm" variant="quiet" onClick={() => void audioSession.forget(proto.label)} aria-label={`Forget ${proto.label}`}>
                    <Trash2 aria-hidden />
                    Forget
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Panel>
  );
}
