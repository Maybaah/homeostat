import type { AudioEventSource, DataSource, Severity } from "@hackathon418/shared";
import { CircleDot, Info, Smartphone, Trash2, TriangleAlert } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { create } from "zustand";
import { Button } from "@/components/ui/button";
import { useAudioEvents, useMode, useRooms } from "@/data";
import { formatClock, formatClockShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { listItem } from "@/motion";
import { Panel, SourceBadge } from "@/primitives";
import { audioSession, useAudioSession } from "./audioSession";
import { BROWSER_SOURCE, prettyClass, REPLACED_SENSORS } from "./labels";
import { useAudioNodes } from "./useAudioNodes";

const EXAMPLES = 5;
const CLIP_MS = 3000;

export type Row = {
  id: string;
  label: string;
  topk?: { label: string; confidence: number }[];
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

/** The event picked from the timeline; the detection card shows it until it is dismissed. */
export const useHearsPick = create<{ pick: Row | null; setPick: (pick: Row | null) => void }>((set) => ({
  pick: null,
  setPick: (pick) => set({ pick }),
}));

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
        label: prettyClass(event.label),
        topk: event.topk,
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
        label: h.label,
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
    <Panel title="Microphone nodes" note="phones running /node" className="shrink-0">
      <ul data-tour="hears-nodes" className="flex flex-col">
        {nodes.map((n) => (
          <li key={n.nodeId} data-mic-node={n.nodeId} className="flex items-center gap-2 border-t border-line-soft py-1 first:border-t-0">
            <Smartphone className="size-4 shrink-0 text-sound" aria-hidden />
            <span className="min-w-0 flex-1 truncate text-label text-ink">
              {n.nodeName} <span className="text-ink-2">· {roomName(n.room)}</span>
            </span>
            <span className="readout shrink-0 text-meta text-ink-2">{n.levelDb === undefined ? "–" : `${Math.round(n.levelDb)} dBFS`}</span>
            <span className="readout w-40 shrink-0 truncate text-right text-meta text-ink-3">
              {n.lastLabel ? `${prettyClass(n.lastLabel)} ${formatClockShort(n.lastHeard ?? n.lastSeen)}` : "nothing heard yet"}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

const TONE: Record<Severity, string> = { info: "bg-sound", warning: "bg-warn", alert: "bg-crit" };

function ScrubStrip({ rows, scrub, picked, onScrub, onPick }: { rows: Row[]; scrub: string | null; picked: string | null; onScrub: (id: string | null) => void; onPick: (row: Row) => void }) {
  const ordered = useMemo(() => [...rows].reverse(), [rows]);
  const strip = useRef<HTMLDivElement | null>(null);
  const index = scrub ? ordered.findIndex((row) => row.id === scrub) : -1;
  const at = index >= 0 ? ordered[index] : null;
  const nearest = (clientX: number): Row | null => {
    const rect = strip.current?.getBoundingClientRect();
    if (!rect || ordered.length === 0) return null;
    const f = Math.min(0.9999, Math.max(0, (clientX - rect.left) / rect.width));
    return ordered[Math.floor(f * ordered.length)];
  };
  const step = (delta: number) => {
    const next = ordered[Math.min(ordered.length - 1, Math.max(0, (index < 0 ? ordered.length - 1 : index) + delta))];
    if (next) onScrub(next.id);
  };
  return (
    <div className="sticky top-0 z-10 -mt-1 bg-well pt-1 pb-2">
      <div
        ref={strip}
        data-tour="hears-scrub"
        role="slider"
        tabIndex={0}
        aria-label="Scrub through home events, oldest on the left"
        aria-valuemin={1}
        aria-valuemax={ordered.length}
        aria-valuenow={index >= 0 ? index + 1 : ordered.length}
        aria-valuetext={at ? `${at.time}, ${at.label}, ${at.confidence.toFixed(2)}` : "newest event"}
        className="relative flex h-8 cursor-ew-resize touch-none items-end gap-px rounded-tag border-b border-line-strong"
        onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
        onPointerMove={(event) => onScrub(nearest(event.clientX)?.id ?? null)}
        onPointerLeave={() => onScrub(null)}
        onClick={(event) => {
          const row = nearest(event.clientX);
          if (row) onPick(row);
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowLeft") step(-1);
          else if (event.key === "ArrowRight") step(1);
          else if (event.key === "Enter" && at) onPick(at);
          else return;
          event.preventDefault();
        }}
        onBlur={() => onScrub(null)}
      >
        {ordered.map((row) => (
          <span key={row.id} className="flex h-full min-w-0 flex-1 items-end justify-center">
            <span
              className={cn(
                "grow-enter w-full max-w-2 rounded-t-[2px] transition-opacity duration-[120ms] ease-instrument",
                TONE[row.severity],
                row.id === scrub || row.id === picked ? "opacity-100" : scrub || picked ? "opacity-35" : "opacity-70",
                row.id === picked && "outline-1 outline-offset-1 outline-ink",
              )}
              style={{ height: `${Math.round(25 + 75 * Math.min(1, Math.max(0, row.confidence)))}%` }}
            />
          </span>
        ))}
        {at && (
          <span
            data-scrub-tip
            className="readout pointer-events-none absolute bottom-full z-20 mb-1 rounded-panel border border-line-strong bg-raised px-3 py-2 text-meta whitespace-nowrap text-ink shadow-float"
            style={index / ordered.length > 0.5 ? { right: `${100 - ((index + 1) / ordered.length) * 100}%` } : { left: `${(index / ordered.length) * 100}%` }}
          >
            {at.time} <span className="font-sans font-semibold">{at.label}</span> {at.confidence.toFixed(2)}
          </span>
        )}
      </div>
      <p className="flex justify-between pt-0.5 text-meta text-ink-3">
        <span className="readout">{ordered[0]?.time}</span>
        <span>{ordered.length === 1 ? "1 event" : `${ordered.length} events in order`}, bar height is confidence</span>
        <span className="readout">{ordered[ordered.length - 1]?.time}</span>
      </p>
    </div>
  );
}

export function HomeEvents() {
  const rows = useHomeEventRows();
  const mode = useMode();
  const pick = useHearsPick((s) => s.pick);
  const setPick = useHearsPick((s) => s.setPick);
  const [scrub, setScrub] = useState<string | null>(null);
  const list = useRef<HTMLOListElement | null>(null);

  useEffect(() => {
    if (!scrub) return;
    const el = [...(list.current?.children ?? [])].find((child) => (child as HTMLElement).dataset.eventId === scrub);
    el?.scrollIntoView({ block: "nearest" });
  }, [scrub]);

  const toggle = (row: Row) => setPick(pick?.id === row.id ? null : row);

  return (
    <Panel title="Home events" note={mode === "replay" ? "recording: nothing is sent" : "what the home was told"} className="min-h-40 flex-1" bodyClassName="scroll-quiet overflow-y-auto">
      {rows.length === 0 ? (
        <p className="text-label text-ink-2">No events yet. Sounds the microphone, a sample or the twin produce are listed here, newest first.</p>
      ) : (
        <>
          <ScrubStrip rows={rows} scrub={scrub} picked={pick?.id ?? null} onScrub={setScrub} onPick={toggle} />
          <ol ref={list} data-tour="hears-timeline">
            <AnimatePresence initial={false}>
              {rows.map((row) => {
                const Icon = row.severity === "info" ? Info : TriangleAlert;
                const hasConfidence = /\d\.\d\d$/.test(row.message);
                const picked = pick?.id === row.id;
                return (
                  <motion.li
                    key={row.id}
                    layout="position"
                    {...listItem}
                    data-event-id={row.id}
                    data-event-sources={row.sources?.map((s) => s.nodeId).join(",")}
                    className="border-t border-line-soft first:border-t-0"
                  >
                    <button
                      type="button"
                      aria-pressed={picked}
                      title={picked ? "Shown in the detection card. Click to dismiss." : "Show this event in the detection card"}
                      onClick={() => toggle(row)}
                      className={cn(
                        "flex w-full flex-wrap items-center gap-x-2 border-l-2 py-1 pr-1 pl-1.5 text-left hover:bg-hover",
                        picked ? "border-ink bg-raised" : row.id === scrub ? "border-transparent bg-hover" : "border-transparent",
                      )}
                    >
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
                    </button>
                  </motion.li>
                );
              })}
            </AnimatePresence>
          </ol>
        </>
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
