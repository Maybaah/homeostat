import type { DataSource, DataSourceKind, ModuleInfo } from "@hackathon418/shared";
import { Radio } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useApplianceSeries,
  useBelief,
  useCsiWindow,
  useLatestPowerFrame,
  useLatestTrace,
  useModules,
  usePeople,
  usePowerSeries,
  useRoomSeries,
  useRooms,
  useTraceChain,
} from "@/data";
import { DOMAINS, personColor, personDash, SOURCE_KINDS, type Domain } from "@/design/tokens";
import { useCurrency } from "@/data/currency";
import { formatPower, unitPriceParts } from "@/lib/format";
import {
  CausalChain,
  ConfidenceBar,
  EmptyState,
  Heatmap,
  LiveSlider,
  ModelCard,
  Panel,
  PersonChip,
  Pipeline,
  PipelineStage,
  ProbabilityBars,
  SourceBadge,
  Sparkline,
  StatStrip,
  StatTile,
  TimeSeries,
  TraceItem,
  TruthLegend,
} from "@/primitives";

const SOURCES: Record<DataSourceKind, DataSource> = {
  dataset: { kind: "dataset", name: "UK-DALE house 1" },
  "live-hardware": { kind: "live-hardware", name: "ESP32 CSI node" },
  browser: { kind: "browser", name: "Laptop microphone, YAMNet" },
  api: { kind: "api", name: "Octopus Agile" },
  cache: { kind: "cache", name: "Carbon Intensity, saved 12 Mar" },
  synthetic: { kind: "synthetic", name: "Twin simulator", note: "Used until the real plugin is ready." },
};

const SAMPLE_PEOPLE: { id: string; name: string; clothing?: { label: string } }[] = [
  { id: "ava", name: "Ava" },
  { id: "ben", name: "Ben" },
  { id: "cleo", name: "Cleo" },
];

const SAMPLE_CARD: ModuleInfo = {
  id: "example.card",
  area: "kit",
  label: "Example of a full model card",
  kind: "model",
  description: "Layout sample only. The figures below are placeholders for the kit page and describe no real model.",
  status: "degraded",
  source: { kind: "synthetic", name: "Kit sample", note: "Not a measured result." },
  card: { architecture: "seq2point CNN, 5 conv + 2 dense", params: 30_708_249, trainedOn: "sample text", split: "sample text", metrics: { "MAE (W)": 0, "SAE": 0 } },
  stats: { calls: 0, avgLatencyMs: 0 },
};

type SpecimenProps = { name: string; note?: string; actions?: ReactNode; flush?: boolean; children: ReactNode; className?: string };

function Specimen({ name, note, actions, flush, children, className }: SpecimenProps) {
  return (
    <Panel title={name} note={note} actions={actions} flush={flush} className={className}>
      {children}
    </Panel>
  );
}

function Swatch({ name, cssVar }: { name: string; cssVar: string }) {
  return (
    <div className="flex items-center gap-2">
      <span className="size-7 shrink-0 rounded-[3px] border border-line" style={{ background: `var(${cssVar})` }} />
      <span className="min-w-0">
        <span className="block truncate text-label text-ink">{name}</span>
        <span className="readout block truncate text-meta text-ink-3">{cssVar}</span>
      </span>
    </div>
  );
}

function SpectrogramSample() {
  const matrix = useMemo(() => {
    const rows = 40;
    const cols = 96;
    return Array.from({ length: rows }, (_, r) =>
      Array.from({ length: cols }, (_, c) => {
        const pour = c > 30 && c < 70 ? Math.exp(-((r - 26) ** 2) / 60) * (0.6 + 0.3 * Math.sin(c / 2 + r)) : 0;
        const hum = Math.exp(-((r - 4) ** 2) / 4) * 0.5;
        const impact = Math.abs(c - 82) < 2 ? 0.9 * Math.exp(-r / 14) : 0;
        return -80 + 60 * Math.min(1, pour + hum + impact + 0.06 * Math.abs(Math.sin(r * 12.9898 + c * 78.233)));
      }),
    );
  }, []);
  return <Heatmap matrix={matrix} domain="sound" xLabel="time" yLabel="mel band" unit="dB" format={(v) => v.toFixed(0)} label="Sample log-mel spectrogram" />;
}

export function KitPage() {
  const rooms = useRooms();
  const people = usePeople();
  const ava = useBelief("ava");
  const ben = useBelief("ben");
  const csi = useCsiWindow("kitchen");
  const frame = useLatestPowerFrame();
  const total = usePowerSeries();
  const kettle = useApplianceSeries("kettle");
  const kettleTruth = useApplianceSeries("kettle", "truth");
  const kitchenTemp = useRoomSeries("kitchen", "tempC");
  const livingTemp = useRoomSeries("living", "tempC");
  const bathroomTemp = useRoomSeries("bathroom", "tempC");
  const trace = useLatestTrace(40);
  const modules = useModules();
  const lastAct = trace.find((event) => event.stage === "act");
  const chain = useTraceChain(lastAct?.id);
  const [eco, setEco] = useState(0.5);
  const [selected, setSelected] = useState<string | null>(null);
  const roomItems = useMemo(() => rooms.map((room) => ({ id: room.id, label: room.name })), [rooms]);
  const power = frame ? formatPower(frame.aggregateW) : null;
  const unitPrice = unitPriceParts(0.243, useCurrency().currency);
  const fixture = frame?.source ?? SOURCES.synthetic;

  return (
    <div className="flex flex-col gap-3 p-4">
      <header className="flex items-baseline gap-4">
        <h1 className="text-view font-[650] tracking-[-0.01em]">Kit</h1>
        <p className="text-body text-ink-2">Every shared primitive with sample data. Import from @/primitives. Rules are in docs/DESIGN.md.</p>
      </header>

      <div className="grid grid-cols-12 gap-3">
        <Specimen name="Colour" note="Chrome has no hue. A hue is a domain, a person or a status." className="col-span-7">
          <div className="grid grid-cols-5 gap-x-4 gap-y-3">
            {(Object.keys(DOMAINS) as Domain[]).map((d) => (
              <Swatch key={d} name={DOMAINS[d].label} cssVar={DOMAINS[d].cssVar} />
            ))}
            <Swatch name="Ava" cssVar="--ava" />
            <Swatch name="Ben" cssVar="--ben" />
            <Swatch name="Cleo" cssVar="--cleo" />
            <Swatch name="Good" cssVar="--good" />
            <Swatch name="Warning" cssVar="--warn" />
            <Swatch name="Critical" cssVar="--crit" />
            <Swatch name="Ground" cssVar="--ground" />
            <Swatch name="Well" cssVar="--well" />
            <Swatch name="Raised" cssVar="--raised" />
            <Swatch name="Line" cssVar="--line-strong" />
          </div>
        </Specimen>
        <Specimen name="Type" note="Atkinson Hyperlegible Next and Mono" className="col-span-5">
          <div className="flex flex-col gap-1">
            <p className="text-view font-[650]">View title 30</p>
            <p className="text-title font-semibold">Panel title 20</p>
            <p className="text-body">Body 17. Ava likes it cool but wears a hoodie today.</p>
            <p className="text-label font-medium text-ink-2">Label 15, secondary ink</p>
            <p className="text-meta text-ink-3">Meta 13, the floor. Units, ticks, timestamps.</p>
            <p className="flex items-baseline gap-4">
              <span className="readout text-readout-lg font-medium">2.94</span>
              <span className="readout text-readout font-medium">07:42:10</span>
              <span className="readout text-readout-sm font-medium">0.94</span>
            </p>
          </div>
        </Specimen>

        <Specimen name="SourceBadge" note="Required next to every signal, model output and number" className="col-span-7">
          <div className="grid grid-cols-[max-content_max-content_minmax(0,1fr)] items-center gap-x-4 gap-y-2">
            {(Object.keys(SOURCE_KINDS) as DataSourceKind[]).map((kind) => (
              <div key={kind} className="contents">
                <SourceBadge source={SOURCES[kind]} size="dot" />
                <SourceBadge source={SOURCES[kind]} size="tag" />
                <div className="flex min-w-0 items-center gap-3">
                  <SourceBadge source={SOURCES[kind]} size="full" />
                  <span className="truncate text-meta text-ink-3">{SOURCE_KINDS[kind].meaning}</span>
                </div>
              </div>
            ))}
          </div>
        </Specimen>
        <Specimen name="Controls" note="Round is pressable" className="col-span-5">
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary">Apply plan</Button>
              <Button variant="outline">Boil the kettle</Button>
              <Button variant="quiet">Reset</Button>
              <label className="ml-2 flex items-center gap-2 text-label text-ink-2">
                <Switch defaultChecked aria-label="Wi-Fi CSI" /> Wi-Fi CSI
              </label>
            </div>
            <Tabs defaultValue="temperature">
              <TabsList>
                <TabsTrigger value="temperature">Temperature</TabsTrigger>
                <TabsTrigger value="light">Light</TabsTrigger>
                <TabsTrigger value="volume">Volume</TabsTrigger>
              </TabsList>
            </Tabs>
            <LiveSlider
              label="Eco preference"
              value={eco}
              onChange={setEco}
              step={0.1}
              format={(v) => v.toFixed(1)}
              minLabel="Cheapest"
              maxLabel="Cleanest"
            />
          </div>
        </Specimen>

        <div className="col-span-12">
          <StatStrip>
            <StatTile label="Mains now" value={power?.value ?? "--"} unit={power?.unit} source={fixture} domain="electricity" hint="Aggregate at the meter" />
            <StatTile label="Kitchen" value={kitchenTemp.at(-1)?.v.toFixed(1) ?? "--"} unit="°C" source={fixture} domain="heat" hint="Target 20.9 °C" />
            <StatTile label="Hot water" value="8.5" unit="l/min" source={SOURCES.dataset} domain="water" hint="Shower running" />
            <StatTile label="Unit price" value={unitPrice.value} unit={unitPrice.unit} source={SOURCES.api} hint="Half-hour starting 07:30" />
            <StatTile label="Grid carbon" value="182" unit="g/kWh" source={SOURCES.cache} hint="London" />
          </StatStrip>
        </div>

        <Specimen name="TimeSeries" note="Canvas, streaming. Estimate solid, truth dashed" className="col-span-7 h-[19rem]" >
          <TimeSeries
            label="Mains power and kettle estimate"
            unit="W"
            windowMs={90_000}
            series={[
              { id: "total", label: "Mains total", color: "var(--chart-neutral)", points: total },
              { id: "kettle", label: "Kettle, estimated", color: "var(--electricity)", points: kettle, area: true },
              { id: "kettle-truth", label: "Kettle, actual", color: "var(--chart-truth)", points: kettleTruth, truth: true },
            ]}
          />
        </Specimen>
        <Specimen name="Heatmap" note="CSI amplitude, subcarrier by time" className="col-span-5 h-[19rem]">
          {csi ? (
            <Heatmap matrix={csi.amplitude} domain="radio" xLabel="sample" yLabel="subcarrier" label="CSI amplitude" />
          ) : (
            <EmptyState icon={Radio} title="No CSI window yet" body="The first window arrives about two seconds after the clock starts." />
          )}
        </Specimen>

        <Specimen name="TimeSeries by person or room" note="Each line has its own dash" className="col-span-4 h-[17rem]">
          <TimeSeries
            label="Room temperature"
            unit="°C"
            windowMs={90_000}
            series={[
              { id: "kitchen", label: "Kitchen", color: personColor("ava"), dash: personDash("ava"), points: kitchenTemp },
              { id: "living", label: "Living room", color: personColor("ben"), dash: personDash("ben"), points: livingTemp },
              { id: "bathroom", label: "Bathroom", color: personColor("cleo"), dash: personDash("cleo"), points: bathroomTemp },
            ]}
          />
        </Specimen>
        <Specimen name="Heatmap, spectrogram" note="Sound ramp" className="col-span-4 h-[17rem]">
          <SpectrogramSample />
        </Specimen>
        <Specimen name="ProbabilityBars" note="Room posterior" actions={<TruthLegend />} className="col-span-4">
          {ava && ben ? (
            <div className="flex flex-col gap-3">
              <PersonChip person={SAMPLE_PEOPLE[0]} size="sm" detail={ava.activity?.label} />
              <ProbabilityBars probs={ava.probs} items={roomItems} believed={ava.room} truth={ava.truthRoom} person={{ id: "ava" }} dense />
            </div>
          ) : (
            <EmptyState title="No belief yet" body="Beliefs arrive with the first tick." />
          )}
        </Specimen>

        <Specimen name="PersonChip" note="Belief filled, truth hollow" className="col-span-4">
          <div className="flex flex-col gap-4">
            <div className="flex items-center gap-5">
              {(people.length > 0 ? people : SAMPLE_PEOPLE).map((p) => (
                <PersonChip key={p.id} person={p} size="lg" detail={p.clothing?.label} />
              ))}
            </div>
            <div className="flex items-center gap-5">
              {SAMPLE_PEOPLE.map((p) => (
                <PersonChip key={p.id} person={p} />
              ))}
              <PersonChip person={SAMPLE_PEOPLE[0]} variant="truth" detail="Actual" />
            </div>
            <div className="flex items-center gap-2">
              {SAMPLE_PEOPLE.map((p) => (
                <PersonChip key={p.id} person={p} size="sm" showName={false} />
              ))}
              <PersonChip person={SAMPLE_PEOPLE[1]} size="sm" variant="truth" showName={false} />
            </div>
          </div>
        </Specimen>
        <Specimen name="ConfidenceBar and Sparkline" className="col-span-4">
          <div className="flex flex-col gap-3">
            <ConfidenceBar label="Walking" value={csi?.inference.activity.confidence ?? 0.88} color="var(--radio)" threshold={0.5} />
            <ConfidenceBar label="Water leak" value={0.94} color="var(--sound)" threshold={0.8} />
            <ConfidenceBar label="Fused belief" value={ava?.probs[ava.room] ?? 0.9} />
            <div className="flex items-center justify-between gap-3 border-t border-line-soft pt-3">
              <span className="text-label text-ink-2">Kitchen power, last 2 minutes</span>
              <Sparkline label="Kitchen power" values={total.slice(-60).map((p) => p.v)} color="var(--electricity)" />
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-label text-ink-2">Kitchen temperature</span>
              <Sparkline label="Kitchen temperature" values={kitchenTemp.slice(-60).map((p) => p.v)} color="var(--heat)" />
            </div>
          </div>
        </Specimen>
        <Specimen name="EmptyState" note="Keeps the frame, says what will appear" className="col-span-4">
          <EmptyState
            title="No devices yet"
            body="Flash an ESP32 or start a simulator from tools/sim-devices. A device shows up here when it first posts."
            action={<Button variant="outline">Add a device</Button>}
          />
        </Specimen>

        <Specimen name="Pipeline and PipelineStage" note="Raw signal, model, inference, effect" className="col-span-12">
          <Pipeline className="h-[12rem]">
            <PipelineStage step="raw" title="Wi-Fi link, router to kitchen plug" source={csi?.source ?? SOURCES.synthetic}>
              {csi && <Heatmap matrix={csi.amplitude} domain="radio" xLabel="sample" yLabel="subcarrier" label="CSI amplitude" />}
            </PipelineStage>
            <PipelineStage step="model" latencyMs={csi?.inference.latencyMs}>
              <div className="flex h-full flex-col justify-center gap-1 rounded-panel border border-line bg-raised px-3">
                <p className="text-label font-semibold text-ink">CSI activity classifier</p>
                <p className="readout text-meta text-ink-3">{csi?.inference.model ?? "csi.activity"}</p>
              </div>
            </PipelineStage>
            <PipelineStage step="inference">
              <ProbabilityBars
                dense
                color="var(--radio)"
                probs={csi?.inference.activity.probs ?? {}}
                items={Object.keys(csi?.inference.activity.probs ?? {}).map((id) => ({ id, label: id }))}
              />
            </PipelineStage>
            <PipelineStage step="effect">
              <p className="text-body text-ink">Someone is {csi?.inference.activity.label ?? "walking"} in the kitchen, so the kitchen belief rises.</p>
            </PipelineStage>
          </Pipeline>
        </Specimen>

        <Specimen name="TraceItem" note="Click to select" flush className="col-span-6">
          <div className="scroll-quiet max-h-[20rem] overflow-auto">
            {trace.slice(0, 8).map((event) => (
              <TraceItem key={event.id} event={event} dense selected={event.id === selected} onSelect={(e) => setSelected(e.id)} />
            ))}
            {trace.length === 0 && <p className="px-4 pb-4 text-label text-ink-3">Waiting for the first event.</p>}
          </div>
        </Specimen>
        <Specimen name="CausalChain" note="From the action back to the raw signal" className="col-span-6">
          {chain.length > 0 ? <CausalChain events={chain} /> : <EmptyState title="No action yet" body="The chain appears after the first actuation." />}
        </Specimen>

        <div className="col-span-12 grid grid-cols-3 gap-3">
          {modules.slice(0, 2).map((module) => (
            <ModelCard key={module.id} module={module} />
          ))}
          <ModelCard module={SAMPLE_CARD} />
        </div>
      </div>
    </div>
  );
}
