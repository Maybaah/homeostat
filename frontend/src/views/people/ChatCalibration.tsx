import type { ComfortDimension, DataSource, FeedbackResponse, Person } from "@hackathon418/shared";
import { ArrowRight, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { personColor } from "@/design/tokens";
import { formatClockShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { PersonChip, SourceBadge } from "@/primitives";
import { formatDelta, formatTarget, percent } from "./comfortData";
import { Tooltip } from "@/components/ui/tooltip";
import { VectorGlyph } from "./VectorGlyph";

const PHRASES = ["Too cold", "Roasting", "Too bright", "Too dim", "Too loud"];
const DIRECTION: Record<ComfortDimension, [string, string]> = { temperature: ["cooler", "warmer"], light: ["dimmer", "brighter"], volume: ["quieter", "louder"] };
const UNIT: Record<ComfortDimension, string> = { temperature: "°C", light: "%", volume: "%" };
const summaryOf = (summary: { tempC: number; light: number; volume: number }, d: ComfortDimension): number =>
  d === "temperature" ? summary.tempC : percent(d === "light" ? summary.light : summary.volume);

const bare = (value: number, unit: string): string => formatTarget(value, unit).replace(unit, "");

export type ChatResult = { response: FeedbackResponse; text: string; targetBefore?: number; targetAfter?: number } | null;

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="shrink-0 whitespace-nowrap">
      <p className="text-meta text-ink-2">{label}</p>
      <p className="readout flex items-center gap-1.5 text-label text-ink">{children}</p>
    </div>
  );
}

export function ChatCalibration({
  people,
  speaker,
  whereabouts,
  result,
  busy,
  error,
  blocked,
  source,
  onSpeaker,
  onSend,
}: {
  people: Person[];
  speaker: Person | undefined;
  whereabouts: string;
  result: ChatResult;
  busy: boolean;
  error: string | null;
  blocked: string | null;
  source: DataSource | null;
  onSpeaker: (id: string) => void;
  onSend: (text: string) => void;
}) {
  const [text, setText] = useState("");
  const [settled, setSettled] = useState(true);
  const [sent, setSent] = useState("");
  const response = result?.response;
  const traceId = response?.traceId;
  useEffect(() => {
    if (!traceId) return;
    setSettled(false);
    const timer = setTimeout(() => setSettled(true), 80);
    return () => clearTimeout(timer);
  }, [traceId]);

  const intent = response?.intent;
  const subject = intent ? people.find((p) => p.id === intent.person) : undefined;
  const updates = [...(speaker?.prefs.updates ?? [])].reverse();
  const submit = (value: string) => {
    const clean = value.trim();
    if (!clean || busy || blocked) return;
    onSend(clean);
    setSent(clean);
    setText("");
  };

  return (
    <section className="grid min-w-0 grid-cols-[minmax(0,0.95fr)_minmax(0,1.6fr)_minmax(0,0.8fr)] rounded-panel border border-line bg-well" data-tour="people-chat">
      <div className="flex min-w-0 flex-col gap-2 px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-title font-semibold text-ink">Tell the home</h2>
          {source && response?.intent.parser !== "deterministic" && <SourceBadge source={source} size="tag" />}
        </div>
        <div className="flex items-center gap-1.5" role="radiogroup" aria-label="Speak as">
          {people.map((person) => (
            <button
              key={person.id}
              type="button"
              role="radio"
              aria-checked={speaker?.id === person.id}
              data-speaker={person.id}
              onClick={() => onSpeaker(person.id)}
              className={cn("flex items-center rounded-control border py-0.5 pr-3 pl-0.5 hover:bg-hover", speaker?.id === person.id ? "border-ink bg-raised" : "border-line-strong")}
            >
              <PersonChip person={person} size="sm" />
            </button>
          ))}
        </div>
        <form
          className="flex items-center gap-2"
          title={blocked ?? undefined}
          onSubmit={(e) => {
            e.preventDefault();
            submit(text);
          }}
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            disabled={blocked !== null}
            placeholder="How does it feel?"
            title={speaker ? `Speaking as ${speaker.name}, ${whereabouts}` : undefined}
            aria-label="What to tell the home"
            maxLength={120}
            data-tour="people-chat-input"
            className="h-10 min-w-0 flex-1 rounded-control border border-line-strong bg-transparent px-4 text-label text-ink placeholder:text-ink-3 disabled:opacity-45"
          />
          <Tooltip content={blocked ?? "Send to the home (Enter)"}>
            <span className="rounded-control">
              <Button type="submit" variant="primary" size="icon" disabled={blocked !== null || busy || !text.trim()} aria-label="Send" data-tour="people-chat-send">
                <Send />
              </Button>
            </span>
          </Tooltip>
        </form>
        <div className="flex flex-wrap gap-1.5">
          {PHRASES.map((phrase) => (
            <Button key={phrase} size="sm" className="px-2.5" disabled={blocked !== null || busy} onClick={() => submit(phrase)} data-phrase={phrase}>
              {phrase}
            </Button>
          ))}
        </div>
        {(error || blocked) && (
          <p role={error ? "alert" : undefined} className={cn("text-meta", error ? "text-crit" : "text-ink-3")}>
            {error ? `The engine refused: ${error}` : blocked}
          </p>
        )}
      </div>

      <div className="flex min-w-0 flex-col gap-2 border-l border-line-soft px-4 py-3" data-tour="people-chat-result" data-trace={traceId ?? ""}>
        {busy ? (
          <>
            <h3 className="text-label font-semibold text-ink">Working out what “{sent}” means</h3>
            <p className="text-label text-ink-2">The engine asks the best available model (Claude, then Gemini) and falls back to its own parser when neither answers.</p>
          </>
        ) : !response || !intent ? (
          <>
            <h3 className="text-label font-semibold text-ink">What the home understood</h3>
            <p className="text-label text-ink-2">Nothing sent yet. Say how it feels and the parsed intent, the nudge to the preference vector and the new target appear here.</p>
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <h3 className="text-label font-semibold text-ink">Understood “{result.text}” as</h3>
              <span className="rounded-tag border border-line-strong px-1.5 text-meta text-ink-2" title={response.parserNote}>
                parsed by {intent.parser === "claude-cli" ? "Claude" : intent.parser === "gemini" ? "Gemini" : "the local parser"}
              </span>
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-1" data-intent={`${intent.person}:${intent.dimension}:${intent.direction}`}>
              <Fact label="Who">{subject ? <PersonChip person={subject} size="sm" /> : intent.person}</Fact>
              <Fact label="About">{intent.dimension}</Fact>
              <Fact label="Wants it">{DIRECTION[intent.dimension][intent.direction > 0 ? 1 : 0]}</Fact>
              <Fact label="How much">{intent.magnitude.toFixed(1)}</Fact>
            </div>
            <div className="flex min-w-0 items-center gap-4 border-t border-line-soft pt-2">
              <div className="shrink-0">
                <VectorGlyph
                  values={settled ? response.after.latent : response.before.latent}
                  before={response.before.latent}
                  color={subject ? personColor(subject) : "var(--chart-neutral)"}
                  label="Preference vector, lines mark the values before"
                  className="h-16 w-auto"
                />
                <p className="text-meta text-ink-3">vector, lines = before</p>
              </div>
              <div className="grid min-w-0 flex-1 grid-cols-[auto_auto] justify-start gap-x-6 gap-y-1">
                {response.idealBefore !== undefined && response.idealAfter !== undefined && (
                  <Fact label="Ideal here">
                    {bare(response.idealBefore, response.unit ?? UNIT[intent.dimension])}
                    <ArrowRight className="size-4 shrink-0 text-ink-3" />
                    {formatTarget(response.idealAfter, response.unit ?? UNIT[intent.dimension])}
                  </Fact>
                )}
                {result.targetBefore !== undefined && result.targetAfter !== undefined && (
                  <Fact label="Room target">
                    {bare(result.targetBefore, UNIT[intent.dimension])}
                    <ArrowRight className="size-4 shrink-0 text-ink-3" />
                    {formatTarget(result.targetAfter, UNIT[intent.dimension])}
                  </Fact>
                )}
                <Fact label="Usually likes">
                  {bare(summaryOf(response.before.summary, intent.dimension), UNIT[intent.dimension])}
                  <ArrowRight className="size-4 shrink-0 text-ink-3" />
                  {formatTarget(summaryOf(response.after.summary, intent.dimension), UNIT[intent.dimension])}
                </Fact>
                {response.measured !== undefined && <Fact label="Room is now">{formatTarget(response.measured, response.unit ?? UNIT[intent.dimension])}</Fact>}
                <Fact label="Confidence">
                  {Math.round(response.before.confidence * 100)}%
                  <ArrowRight className="size-4 shrink-0 text-ink-3" />
                  {Math.round(response.after.confidence * 100)}%
                </Fact>
              </div>
            </div>
            {response.changed === false && (
              <p className="text-meta text-ink-2">
                Nothing to learn: {subject?.name ?? intent.person}'s ideal here is already {DIRECTION[intent.dimension][intent.direction > 0 ? 1 : 0]} than the room is now
                {response.measured !== undefined ? ` (${formatTarget(response.measured, response.unit ?? UNIT[intent.dimension])})` : ""}.
              </p>
            )}
          </>
        )}
      </div>

      <div className="flex min-h-0 min-w-0 flex-col border-l border-line-soft px-4 py-3" data-tour="people-history">
        <h3 className="text-label font-semibold text-ink">{speaker ? `What ${speaker.name} has taught it` : "Update history"}</h3>
        {speaker && <p className="text-meta text-ink-2">{speaker.name} is {whereabouts} now</p>}
        <ul className="scroll-quiet mt-1 max-h-[8.5rem] min-h-0 flex-1 overflow-y-auto">
          {updates.length === 0 && <li className="text-label text-ink-2">Nothing yet. Each message is kept here with what it changed.</li>}
          {updates.map((update, i) => {
            const delta = summaryOf(update.summaryAfter, update.dimension) - summaryOf(update.summaryBefore, update.dimension);
            return (
              <li key={`${update.t}-${i}`} className="flex items-baseline gap-2 border-t border-line-soft py-1 first:border-t-0">
                <span className="readout shrink-0 text-meta text-ink-3">{formatClockShort(update.t)}</span>
                <span className="min-w-0 flex-1 text-label leading-tight text-ink">
                  {update.text ? `“${update.text}”` : `${DIRECTION[update.dimension][update.direction > 0 ? 1 : 0]}`}
                </span>
                <span className="readout shrink-0 text-meta text-ink-2">{formatDelta(delta, UNIT[update.dimension])}</span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
