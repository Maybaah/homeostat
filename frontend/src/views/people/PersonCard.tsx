import type { DataSource, Person } from "@hackathon418/shared";
import { Smartphone, Tag, Watch, type LucideIcon } from "lucide-react";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { engine, useBelief } from "@/data";
import { personColor } from "@/design/tokens";
import { PersonChip, SourceBadge } from "@/primitives";
import { REPLAY_REASON, useEngineAction, useSupports } from "../home/engineAction";
import { CLOTHES, percent } from "./comfortData";
import { VectorGlyph } from "./VectorGlyph";

const CARRY_ICON: Record<string, LucideIcon> = { phone: Smartphone, watch: Watch, beacon: Tag };

function Pref({ label, value, unit }: { label: string; value: string; unit: string }) {
  return (
    <div className="min-w-0">
      <p className="text-meta text-ink-2">{label}</p>
      <p className="readout text-readout-sm text-ink">
        {value}
        <span className="pl-0.5 text-meta text-ink-3">{unit}</span>
      </p>
    </div>
  );
}

export function PersonCard({ person, roomName, source, previousLatent, onChanged }: { person: Person; roomName: (id: string) => string; source: DataSource | null; previousLatent?: number[]; onChanged: () => void }) {
  const belief = useBelief(person.id);
  const canEdit = useSupports("PATCH", `/people/${person.id}`);
  const { run, error } = useEngineAction();
  const worn = CLOTHES.find((c) => c.label.toLowerCase() === person.clothing.label.toLowerCase());
  const options = worn ? CLOTHES : [...CLOTHES, person.clothing];
  const where = belief && belief.room !== "unknown" ? roomName(belief.room) : "not located";

  return (
    <article className="flex min-h-0 min-w-0 flex-col justify-between gap-2 rounded-panel border border-line bg-well px-4 py-3 [@media(max-height:800px)]:gap-1 [@media(max-height:800px)]:py-2" data-tour={`people-card-${person.id}`}>
      <header className="flex items-center gap-3">
        <PersonChip person={person} size="lg" showName={false} />
        <div className="min-w-0 flex-1 leading-tight">
          <h2 className="truncate text-title font-semibold text-ink">{person.name}</h2>
          <p className="flex items-center gap-1.5 truncate text-meta text-ink-2" title={person.bio}>
            {person.carries.map((item) => {
              const Icon = CARRY_ICON[item] ?? Tag;
              return <Icon key={item} className="size-3.5 shrink-0" aria-label={`carries a ${item}`} />;
            })}
            <span className="truncate">{where}</span>
          </p>
        </div>
        <div className="flex flex-col items-end" title="The preference vector the comfort model learns for this person">
          <VectorGlyph values={person.prefs.latent} before={previousLatent} color={personColor(person)} label={`${person.name}'s preference vector`} className="h-12 w-auto [@media(max-height:800px)]:h-8" />
          <span className="text-meta text-ink-3 [@media(max-height:800px)]:hidden">preference vector</span>
        </div>
      </header>

      {person.traits?.[0] && <p className="text-label text-ink-2">{person.traits.slice(0, 2).join(", ")}</p>}

      <div className="flex items-end justify-between gap-3">
        <Pref label="Likes" value={person.prefs.summary.tempC.toFixed(1)} unit="°C" />
        <Pref label="Light" value={Math.round(percent(person.prefs.summary.light)).toString()} unit="%" />
        <Pref label="Volume" value={Math.round(percent(person.prefs.summary.volume)).toString()} unit="%" />
        <div className="min-w-0 text-right">
          <p className="text-meta text-ink-2">Sure</p>
          <p className="readout text-readout-sm text-ink">
            {Math.round(person.prefs.confidence * 100)}
            <span className="pl-0.5 text-meta text-ink-3">%</span>
          </p>
        </div>
        {source && <SourceBadge source={source} size="dot" className="mb-0.5" />}
      </div>

      <div className="flex items-center gap-2" data-tour={`people-clothing-${person.id}`} title={canEdit ? undefined : REPLAY_REASON}>
        <ToggleGroup
          type="single"
          value={person.clothing.label}
          disabled={!canEdit}
          aria-label={`What ${person.name} is wearing`}
          className="h-9 min-w-0 flex-1 justify-between px-1.5 whitespace-nowrap [@media(max-height:800px)]:h-8"
          onValueChange={(label) => {
            const next = options.find((c) => c.label === label);
            if (next) void run(() => engine.patch(`/people/${person.id}`, { clothing: { label: next.label, clo: next.clo } })).then(onChanged);
          }}
        >
          {options.map((c) => (
            <ToggleGroupItem key={c.label} value={c.label} className="px-1.5 text-meta" data-clothing={c.label}>
              {c.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <span className="readout shrink-0 text-right text-label whitespace-nowrap text-ink">{person.clothing.clo.toFixed(2)} clo</span>
      </div>
      {error && (
        <p role="alert" className="text-meta text-crit">
          The engine refused: {error}
        </p>
      )}
    </article>
  );
}
