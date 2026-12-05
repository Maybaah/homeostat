import { Info, Mic, MicOff, Play, ShieldCheck, TriangleAlert, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ViewFrame } from "@/app/ViewFrame";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useMode, useModules, useRooms } from "@/data";
import { cn } from "@/lib/utils";
import { Panel, SourceBadge } from "@/primitives";
import { audioSession, useAudioSession, type Heard } from "./audioSession";
import { HomeEvents, MicNodes, SensorGrid, TeachSound, useHearsPick } from "./HearsSide";
import { BROWSER_SOURCE, melSource, MIC_PROBLEM, prettyClass, SEVERITY_WORD } from "./labels";
import { MelSpectrogram } from "./MelSpectrogram";

const CURRENT_MS = 12000;

function megabytes(bytes: number): string {
  return (bytes / 1_000_000).toFixed(1);
}

function Privacy({ className }: { className?: string }) {
  return (
    <p data-tour="hears-privacy" className={cn("flex items-start gap-2 text-label text-ink-2", className)}>
      <ShieldCheck className="mt-0.5 size-4 shrink-0 text-ink" aria-hidden />
      <span>Audio never leaves this tab. No speech recognition: speech frames are detected only to be dropped. The home gets a label and a confidence, nothing else.</span>
    </p>
  );
}

function ListenPanel() {
  const status = useAudioSession((s) => s.status);
  const error = useAudioSession((s) => s.error);
  const listening = useAudioSession((s) => s.listening);
  const starting = useAudioSession((s) => s.starting);
  const micProblem = useAudioSession((s) => s.micProblem);
  const playing = useAudioSession((s) => s.playing);
  const mel = useAudioSession((s) => s.mel ?? s.melLast);
  const drawn = useAudioSession((s) => s.melLast !== null);
  const loaded = useAudioSession((s) => s.loadedBytes);
  const total = useAudioSession((s) => s.totalBytes);
  const loading = status === "loading";
  const firstSample = useAudioSession((s) => (Array.isArray(s.samples) ? (s.samples.find((c) => c.classId === "running_water") ?? s.samples[0])?.file : undefined));
  const problem = micProblem ? MIC_PROBLEM[micProblem] : null;
  const idle = !listening && !playing && (!drawn || status === "error" || problem !== null);

  return (
    <Panel
      title="Live spectrogram"
      note={playing ? `playing ${playing}` : undefined}
      source={melSource(mel)}
      actions={
        listening ? (
          <Button size="sm" onClick={() => audioSession.disableMicrophone()} data-tour="hears-mic-stop">
            <MicOff aria-hidden />
            Stop listening
          </Button>
        ) : (
          !idle && (
            <Button size="sm" variant="primary" disabled={starting} onClick={() => void audioSession.enableMicrophone()} data-tour="hears-mic">
              <Mic aria-hidden />
              Enable microphone
            </Button>
          )
        )
      }
      className="min-h-0 flex-1"
      bodyClassName="flex flex-col gap-2"
    >
      <div data-tour="hears-spectrogram" className="relative min-h-0 flex-1">
        <MelSpectrogram seconds={10} />
        {(idle || loading) && (
          <div className="absolute inset-x-0 top-0 bottom-6 flex flex-col items-start justify-center gap-3 rounded-[3px] bg-well/90 px-6 [@media(max-height:800px)]:bottom-0 [@media(max-height:800px)]:gap-2">
            {loading ? (
              <div className="w-full max-w-md" role="status">
                <p className="text-title font-semibold text-ink">Loading the sound model into this tab</p>
                <div className="mt-2 h-2 rounded-control bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={total || 1} aria-valuenow={loaded}>
                  <div className="h-full rounded-control bg-ink transition-[width] duration-200" style={{ width: `${total ? Math.min(100, (loaded / total) * 100) : 4}%` }} />
                </div>
                <p className="readout mt-1 text-meta text-ink-2">{total ? `${megabytes(loaded)} of ${megabytes(total)} MB` : "starting"}</p>
              </div>
            ) : (
              <>
                {status === "error" ? (
                  <div role="alert">
                    <p className="flex items-center gap-2 text-title font-semibold text-ink">
                      <TriangleAlert className="size-5 text-warn" aria-hidden />
                      The sound model did not load
                    </p>
                    <p className="text-label text-ink-2">{error} Check that the model files are served from /models/audio, then try again.</p>
                  </div>
                ) : problem ? (
                  <div role="alert">
                    <p className="flex items-center gap-2 text-title font-semibold text-ink">
                      <TriangleAlert className="size-5 text-warn" aria-hidden />
                      {problem.title}
                    </p>
                    <p className="max-w-[52ch] text-label text-ink-2">{problem.body}</p>
                  </div>
                ) : (
                  <p className="text-title font-semibold text-ink [@media(max-height:800px)]:hidden">Let the home hear this room</p>
                )}
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="primary" size="lg" disabled={starting} onClick={() => void audioSession.enableMicrophone()} data-tour="hears-mic">
                    <Mic aria-hidden />
                    {starting ? "Starting the microphone" : status === "error" || problem ? "Try again" : "Enable microphone"}
                  </Button>
                  {firstSample && status !== "error" && (
                    <Button size="lg" onClick={() => void audioSession.playSample(firstSample)} data-tour="hears-play-first">
                      <Play aria-hidden />
                      Or play running water
                    </Button>
                  )}
                </div>
                <Privacy className="max-w-[62ch] [@media(max-height:800px)]:max-w-none [@media(max-height:800px)]:text-meta" />
              </>
            )}
          </div>
        )}
      </div>
      {!idle && !loading && <Privacy />}
    </Panel>
  );
}

function useNow(ms: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(timer);
  }, [ms]);
  return now;
}

function deliveryText(heard: Heard, roomName: string): string {
  if (heard.delivery === "sent") return `The home was told: ${roomName}`;
  if (heard.delivery === "sending") return "Telling the home";
  if (heard.delivery === "failed") return "The engine did not answer, so the home was not told";
  return "This is a recording, so the home cannot react";
}

function DetectionCard() {
  const rooms = useRooms();
  const latest = useAudioSession((s) => s.heard[0]);
  const frame = useAudioSession((s) => s.frame);
  const listening = useAudioSession((s) => s.listening);
  const playing = useAudioSession((s) => s.playing);
  const now = useNow(1000);
  const roomName = (id: string | null) => (id ? (rooms.find((r) => r.id === id)?.name ?? id) : "this room");
  const age = latest ? now - Date.parse(latest.at) : Infinity;
  const current = latest && age < CURRENT_MS && !(frame?.speech && age > 2500) ? latest : null;
  const active = listening || !!playing;
  const pick = useHearsPick((s) => s.pick);
  const setPick = useHearsPick((s) => s.setPick);

  useEffect(() => {
    if (!pick) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPick(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pick, setPick]);

  let body;
  if (pick) {
    const Icon = pick.severity === "info" ? Info : TriangleAlert;
    const top = (pick.topk ?? []).slice(0, 4);
    body = (
      <div data-hears-pick={pick.id} className="fade-enter grid min-h-0 grid-cols-[minmax(0,1fr)_minmax(0,11rem)] gap-x-4">
        <div className="flex min-w-0 flex-col justify-center gap-1">
          <p className="flex items-center gap-2 text-label text-ink-2">
            <Icon className={cn("size-4 shrink-0", pick.severity === "alert" ? "text-crit" : pick.severity === "warning" ? "text-warn" : "text-ink-3")} aria-hidden />
            <span className="truncate">
              Picked, <span className="readout">{pick.time}</span>
            </span>
          </p>
          <p className="truncate text-readout leading-tight font-semibold text-ink">{pick.label}</p>
          <p className="readout text-readout-sm text-ink">
            <span className="font-sans">{pick.room}</span> · {pick.confidence.toFixed(2)}
          </p>
          <p className="line-clamp-2 text-meta text-ink-2">
            Heard by{" "}
            {pick.sources?.length
              ? pick.sources.map((s, i) => (
                  <span key={s.nodeId}>
                    {i > 0 && ", "}
                    <span className="text-ink">{s.nodeName}</span>
                    <span className="readout">
                      {" "}
                      {s.confidence.toFixed(2)}
                      {s.levelDb === undefined || s.levelDb === null ? "" : ` ${Math.round(s.levelDb)} dB`}
                    </span>
                  </span>
                ))
              : pick.origin === "twin"
                ? "the twin's simulated microphone"
                : pick.origin}
          </p>
        </div>
        <div className="flex min-w-0 flex-col justify-center gap-1 border-l border-line-soft pl-4">
          <p className="text-meta text-ink-3">Top classes at that moment</p>
          {top.length === 0 ? (
            <p className="text-meta text-ink-2">Not kept for this event.</p>
          ) : (
            <div className="grid grid-cols-[minmax(0,1fr)_2.5rem_max-content] items-center gap-x-2 gap-y-0.5">
              {top.map((row, i) => (
                <div key={row.label} className="contents">
                  <span className={cn("truncate text-meta", i === 0 ? "font-semibold text-ink" : "text-ink-2")}>{prettyClass(row.label)}</span>
                  <span className="h-2 rounded-[2px] bg-line-soft">
                    <span className="block h-full rounded-[2px] bg-sound" style={{ width: `${Math.max(2, row.confidence * 100)}%`, opacity: i === 0 ? 1 : 0.55 }} />
                  </span>
                  <span className={cn("readout text-meta", i === 0 ? "text-ink" : "text-ink-3")}>{row.confidence.toFixed(2)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    );
  } else if (current) {
    const severity = current.severity ?? "info";
    const Icon = severity === "info" ? Info : TriangleAlert;
    const headline = current.message?.split(" · ")[0] ?? current.label;
    body = (
      <>
        <p className="flex items-center gap-2 text-label text-ink-2">
          <Icon className={cn("size-4", severity === "alert" ? "text-crit" : severity === "warning" ? "text-warn" : "text-ink-3")} aria-hidden />
          {current.fewShot ? "A sound you taught" : SEVERITY_WORD[severity]}
          {current.experimental && " (experimental)"}
        </p>
        <p className="text-readout-lg leading-none font-semibold text-ink [overflow-wrap:anywhere]">{headline}</p>
        <p className="readout text-readout-sm text-ink">
          <span className="font-sans">{roomName(current.room)}</span> · {current.confidence.toFixed(2)}
        </p>
        <p className="text-meta text-ink-2">{deliveryText(current, roomName(current.room))}</p>
      </>
    );
  } else if (active && frame?.speech) {
    body = (
      <>
        <p className="text-readout leading-tight font-semibold text-ink-2">Speech (ignored)</p>
        <p className="text-label text-ink-2">This second was dropped before classification. Nothing was kept or sent.</p>
      </>
    );
  } else if (active) {
    body = (
      <>
        <p className="text-readout leading-tight font-semibold text-ink-2">Listening</p>
        <p className="text-label text-ink-2">
          {frame ? (
            <>
              Closest right now: {frame.label} <span className="readout">{frame.confidence.toFixed(2)}</span>, below its threshold.
            </>
          ) : (
            "Waiting for the first second of sound."
          )}
        </p>
      </>
    );
  } else {
    body = (
      <>
        <p className="text-readout leading-tight font-semibold text-ink-3">Nothing heard</p>
        <p className="text-label text-ink-2">Enable the microphone or play a clip. A detection shows here as sound, room and confidence.</p>
      </>
    );
  }

  return (
    <section
      data-tour="hears-detection"
      aria-live="polite"
      aria-label="Current detection"
      className={cn(
        "relative flex min-h-0 min-w-0 flex-col justify-center gap-1.5 rounded-panel border bg-well px-5 py-3",
        pick ? "border-line-strong" : current ? "border-l-4 border-ink border-l-sound" : "border-line",
      )}
    >
      {pick && (
        <Tooltip content="Back to the live detection (Esc)">
          <button
            type="button"
            data-tour="hears-pick-dismiss"
            aria-label="Dismiss the picked event"
            onClick={() => setPick(null)}
            className="pressable absolute top-2 right-2 grid size-7 place-items-center rounded-control text-ink-2 hover:bg-hover hover:text-ink"
          >
            <X className="size-4" aria-hidden />
          </button>
        </Tooltip>
      )}
      {body}
    </section>
  );
}

function TopK() {
  const frame = useAudioSession((s) => s.frame);
  const mel = useAudioSession((s) => s.mel);
  const rows = frame?.topK ?? [];
  return (
    <Panel title="AudioSet top 5" source={mel?.kind === "sample" ? melSource(mel) : mel?.kind === "microphone" ? BROWSER_SOURCE : undefined} className="min-h-0 min-w-0">
      <div data-tour="hears-topk" className="grid grid-cols-[minmax(0,1fr)_4.5rem_max-content] items-center gap-x-2 gap-y-1">
        {frame?.speech ? (
          <p className="col-span-3 text-label text-ink-2">Speech frame: no classes are computed for it.</p>
        ) : rows.length === 0 ? (
          <p className="col-span-3 text-label text-ink-2">What YAMNet hears each half second, out of 521 everyday sound classes.</p>
        ) : (
          rows.map((row, i) => (
            <div key={row.label} className="contents">
              <span className={cn("truncate text-label", i === 0 ? "font-semibold text-ink" : "text-ink-2")}>{row.label}</span>
              <span className="h-2.5 rounded-[2px] bg-line-soft">
                <span className="block h-full rounded-r-[3px] rounded-l-[1px] bg-sound" style={{ width: `${Math.max(1, row.confidence * 100)}%`, opacity: i === 0 ? 1 : 0.55 }} />
              </span>
              <span className={cn("readout text-label", i === 0 ? "text-ink" : "text-ink-3")}>{row.confidence.toFixed(2)}</span>
            </div>
          ))
        )}
      </div>
    </Panel>
  );
}

function Samples() {
  const samples = useAudioSession((s) => s.samples);
  const playing = useAudioSession((s) => s.playing);
  const loading = useAudioSession((s) => s.status === "loading");
  const modules = useModules();
  const [turn, setTurn] = useState<Record<string, number>>({});
  const head = modules.find((m) => m.id === "audio.home-head");
  const macroF1 = head?.card?.metrics.clipMacroF1;

  const groups = useMemo(() => {
    if (!Array.isArray(samples)) return [];
    const byClass = new Map<string, string[]>();
    for (const clip of samples) byClass.set(clip.classId, [...(byClass.get(clip.classId) ?? []), clip.file]);
    return [...byClass.entries()];
  }, [samples]);

  useEffect(() => void audioSession.loadSamples(), []);

  return (
    <Panel title="Play a sample" note="for a room with no usable microphone" source={groups.length > 0 ? { kind: "dataset", name: "FSD50K eval clips", note: "Held-out Freesound clips under CC0 or CC BY, listed in /audio-samples/LICENSES.md." } : undefined} className="shrink-0">
      {samples === "missing" ? (
        <p className="text-label text-ink-2">The bundled clips are not on this server (/audio-samples/manifest.json is missing).</p>
      ) : (
        <div data-tour="hears-samples" className="flex flex-col gap-2">
          <div className="flex flex-wrap gap-1.5">
            {groups.map(([classId, files]) => {
              const file = files[(turn[classId] ?? 0) % files.length];
              const isPlaying = playing !== null && files.includes(playing);
              return (
                <Button
                  key={classId}
                  size="sm"
                  data-sample={classId}
                  disabled={(playing !== null && !isPlaying) || loading}
                  aria-pressed={isPlaying}
                  className={cn(isPlaying && "border-ink bg-raised")}
                  title={`Plays ${file} through the same path as the microphone`}
                  onClick={() => {
                    setTurn((t) => ({ ...t, [classId]: (t[classId] ?? 0) + 1 }));
                    void audioSession.playSample(file);
                  }}
                >
                  <Play aria-hidden />
                  {classId === "speech" ? "Speech (must be ignored)" : prettyClass(classId)}
                </Button>
              );
            })}
          </div>
          <p className="text-meta text-ink-3">
            These clips were picked among held-out clips the model gets right.
            {macroF1 !== undefined ? ` Its measured clip macro-F1 on the whole held-out set is ${macroF1.toFixed(2)}.` : " The measured held-out metrics are on its model card."}
          </p>
        </div>
      )}
    </Panel>
  );
}

function RoomPicker() {
  const rooms = useRooms();
  const room = useAudioSession((s) => s.room);
  useEffect(() => {
    if (rooms.length === 0 || rooms.some((r) => r.id === room)) return;
    audioSession.setRoom((rooms.find((r) => r.id === "kitchen") ?? rooms[0]).id);
  }, [rooms, room]);
  return (
    <label className="flex items-center gap-2 text-label text-ink-2" data-tour="hears-room">
      This laptop is in
      <Select value={room ?? ""} onValueChange={(next) => audioSession.setRoom(next)} disabled={rooms.length === 0}>
        <SelectTrigger className="min-w-40" aria-label="Room this laptop is in">
          <SelectValue placeholder="a room" />
        </SelectTrigger>
        <SelectContent>
          {rooms.map((r) => (
            <SelectItem key={r.id} value={r.id}>
              {r.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  );
}

export function HearsView() {
  const mode = useMode();
  return (
    <ViewFrame
      view="hears"
      actions={
        <>
          {mode === "replay" && <SourceBadge source={{ kind: "cache", name: "recording: detections stay on this page" }} size="full" />}
          <RoomPicker />
        </>
      }
      className="grid grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)] gap-3"
    >
      <div className="flex min-h-0 min-w-0 flex-col gap-3">
        <ListenPanel />
        <div className="grid h-48 shrink-0 grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] gap-3">
          <DetectionCard />
          <TopK />
        </div>
        <Samples />
      </div>
      <div className="scroll-quiet flex min-h-0 min-w-0 flex-col gap-3 overflow-y-auto">
        <SensorGrid />
        <MicNodes />
        <HomeEvents />
        <TeachSound />
      </div>
    </ViewFrame>
  );
}
