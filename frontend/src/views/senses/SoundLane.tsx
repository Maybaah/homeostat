import type { AudioEvent } from "@hackathon418/shared";
import { AudioLines, Info, Mic, MicOff, TriangleAlert } from "lucide-react";
import { useEffect, useMemo } from "react";
import { useAudioEvents, useModules, useRooms } from "@/data";
import { formatClock } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ConfidenceBar, SourceBadge } from "@/primitives";
import { audioSession, useAudioSession } from "../hears/audioSession";
import { melSource, prettyClass, SEVERITY_WORD } from "../hears/labels";
import { MelSpectrogram } from "../hears/MelSpectrogram";
import { Lane, Meaning, ModelChip, Stage } from "./Lane";

function EventRow({ event, room, latest }: { event: AudioEvent; room: string; latest: boolean }) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_7.5rem_auto] items-center gap-2">
      <span className={cn("truncate text-label", latest ? "font-semibold text-ink" : "text-ink-2")}>
        {prettyClass(event.label)}
        <span className="font-normal text-ink-3"> · {room}</span>
      </span>
      <ConfidenceBar value={event.confidence} color="var(--sound)" />
      <SourceBadge source={event.source} size="dot" />
    </li>
  );
}

export function SoundLane() {
  const events = useAudioEvents();
  const modules = useModules();
  const rooms = useRooms();
  const mel = useAudioSession((s) => s.mel);
  const listening = useAudioSession((s) => s.listening);
  const starting = useAudioSession((s) => s.starting);
  const micProblem = useAudioSession((s) => s.micProblem);
  const loadError = useAudioSession((s) => (s.status === "error" ? s.error : null));

  const recent = useMemo(() => events.slice(-3).reverse(), [events]);
  const latest = recent[0];
  const roomName = (id: string) => rooms.find((r) => r.id === id)?.name ?? id;
  const module = modules.find((m) => m.id === "audio.home-head") ?? modules.find((m) => m.area === "audio" && m.kind === "model") ?? modules.find((m) => m.area === "audio");

  useEffect(() => void audioSession.loadSamples(), []);
  useEffect(() => {
    if (latest?.origin === "twin") void audioSession.showExample(latest.label);
  }, [latest?.id, latest?.origin, latest?.label]);

  const severity = latest?.homeEvent?.severity ?? "info";
  const SeverityIcon = severity === "info" ? Info : TriangleAlert;

  return (
    <Lane
      domain="sound"
      icon={AudioLines}
      name="Sound"
      tour="senses-sound"
      control={
        <button
          onClick={() => (listening ? audioSession.disableMicrophone() : void audioSession.enableMicrophone())}
          disabled={starting}
          aria-pressed={listening}
          title={listening ? "Stop listening" : "Listen through this laptop's microphone. Audio never leaves this tab."}
          className={cn(
            "inline-flex h-7 items-center gap-1.5 self-start rounded-control border px-2.5 text-meta transition-colors duration-100 disabled:opacity-45",
            listening ? "border-ink font-semibold text-ink" : "border-line-strong text-ink-2 hover:bg-hover hover:text-ink",
          )}
        >
          {listening ? <Mic className="size-3.5" aria-hidden /> : <MicOff className="size-3.5" aria-hidden />}
          {starting ? "Starting" : listening ? "Mic on" : "Mic off"}
        </button>
      }
      raw={
        <Stage
          tour="senses-spectrogram"
          caption={mel?.kind === "microphone" ? "Live microphone" : mel?.kind === "example" ? "Example clip" : mel?.kind === "sample" ? "Bundled clip" : "Mel spectrogram"}
          source={melSource(mel)}
        >
          <div className="relative h-full">
            <MelSpectrogram seconds={6} axis={false} />
            {!mel && (
              <p className="absolute inset-x-0 top-0 bottom-6 grid place-items-center px-3 text-center text-meta text-ink-2">
                {micProblem || loadError
                  ? "The microphone could not start. Open Hears to see why."
                  : "The twin sends events, not audio. Turn the mic on, or wait for a twin sound to see an example clip."}
              </p>
            )}
          </div>
        </Stage>
      }
      model={
        <Stage caption={module?.status === "stub" ? "Engine placeholder" : "YAMNet + home head"}>
          <ModelChip module={module} fallbackName="YAMNet + home-event head" tour="senses-audio-model" />
        </Stage>
      }
      inference={
        <Stage tour="senses-audio-events" caption="Latest events">
          {recent.length > 0 ? (
            <ul className="flex h-full flex-col justify-center gap-2">
              {recent.map((event, i) => (
                <EventRow key={event.id} event={event} room={roomName(event.room)} latest={i === 0} />
              ))}
            </ul>
          ) : (
            <p className="text-label text-ink-2">No sound event yet. Use the Door slam or Tap trigger above.</p>
          )}
        </Stage>
      }
      meaning={
        <Meaning
          tour="senses-sound-meaning"
          detail={
            latest && (
              <span>
                <SeverityIcon className={cn("mr-1.5 inline size-4 align-text-bottom", severity === "alert" ? "text-crit" : severity === "warning" ? "text-warn" : "text-ink-3")} aria-hidden />
                {SEVERITY_WORD[severity]} at <span className="readout">{formatClock(latest.t)}</span>, heard by {latest.origin === "twin" ? "the twin" : "this tab"}
              </span>
            )
          }
        >
          {latest ? <span>{latest.homeEvent?.message ?? `${prettyClass(latest.label)} · ${roomName(latest.room)}`}</span> : <span className="text-ink-2">Nothing heard yet.</span>}
        </Meaning>
      }
    />
  );
}
