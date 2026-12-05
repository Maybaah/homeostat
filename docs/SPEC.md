# Homeostat: specification

Working product name: **Homeostat** (homeostasis + thermostat; also W. Ross Ashby's 1948 self-balancing machine). A home that senses, learns and balances itself with no new sensors.

This file is the single source of truth for every agent and teammate. If code and this file disagree, fix one of them in the same commit.

## 1. What the jury sees

One web page that makes **every backend process visible**: raw signal, model, belief, decision, actuation, learning. It runs in two modes with the same UI:

- **Twin mode** (default): a digital twin of a UK home replays a coherent family day built from public datasets. Everything is interactive: drag a person into a room, boil the kettle, move the eco slider, talk to the home.
- **Hardware mode**: the same pipeline fed by real devices (ESP32 BLE/CSI node, ESP32-CAM, laptop microphone, smart plug or power meter), added through a setup flow.

The demo beats that must work end to end:

1. **Home as a graph.** The floor plan morphs into a graph (room = node, door = edge). A bare room does nothing ("lights off"). Each input, sensing method, device or output that is added visibly unlocks a new skill and raises the room's intelligence.
2. **Who is where.** Housemates carry a phone or watch. Bluetooth, thermal, motion and Wi-Fi CSI evidence is fused into a per-person room belief, including the room the person is heading to. Each method can be toggled to show why the hybrid is better.
3. **Preferences, context, conflict.** Ava likes it cool in a T-shirt but wears a hoodie today, so her target shifts. Ben loves light, Cleo hates it, so the room picks a fair compromise and shows the math.
4. **Chat calibration.** "I'm too cold" or "too bright" nudges that person's preference vector for the current room, temperature and time; the nudge is drawn.
5. **No new sensors.** Drag a person into a room: the CSI model finds them in the raw CSI, shows activity, a skeleton and a breathing trace. Switch the kettle on: NILM separates it from the mains total and it appears on a live Sankey.
6. **Metabolism.** An eco slider re-plans the day with a MILP against real half-hourly prices and grid carbon intensity: "today: −X zł, −Y kg CO2" (UK Agile prices shown in złoty at the NBP rate; a switch shows £).
7. **Home that hears.** The laptop microphone classifies household sounds in the browser: pour water, get "WATER LEAK · kitchen · 0.94"; drop a chair, get "impact / possible fall". A new sound can be taught from 5 examples. No speech recognition, audio never leaves the browser.
8. **Extras.** ESP32-CAM photo of the fridge becomes a list of ingredients and dish ideas.

## 2. Honesty rules (non-negotiable)

- Every signal, model output and number shown in the UI carries a `DataSource` (`dataset`, `synthetic`, `live-hardware`, `browser`, `api`, `cache`) with a human-readable name, and the UI shows it as a badge. A synthetic or fallback signal is never presented as real data or as a trained model's output.
- Model cards show real, measured metrics from a held-out split produced by the training script in this repo. No invented accuracy numbers.
- If a dataset cannot be downloaded within its budget, use the documented fallback, label it, and record it in your decisions file. Never fake a download.
- Twin ground truth is shown separately from the belief, so the jury can see the system being right or wrong.

## 3. Architecture

```
frontend/   React 19 + Vite + Tailwind v4 + shadcn/ui. Visualization only, plus in-browser audio inference.
engine/     Python 3.12 (uv), FastAPI + WebSocket. The stateful home brain: twin, graph, fusion, comfort, models, optimizer, hardware ingest.
ml/         Training projects (one uv project per area). Output: small artifacts in engine/artifacts/<area>/ (ONNX or JSON + card.json).
backend/    Existing Cloudflare Worker. Gemini routes only (chat intent parsing, fridge vision). Optional at runtime.
shared/     TypeScript contract. shared/src/engine/*.ts mirrors the engine's pydantic models.
firmware/   ESP32 sketches (BLE scanner, CSI node, ESP32-CAM).
tools/      Device simulators that post to the hardware ingest API, replay export.
data/       Downloaded datasets (git-ignored), with data/README.md listing source, licence, size, checksum.
docs/       This spec, research, per-agent decisions and blockers.
```

Ports: engine `8000`, Worker `8787`, Vite `5173`. Vite proxies `/engine` (HTTP and WS) to the engine and `/api` to the Worker. `npm run dev` starts all three; the page must work with only engine + Vite (no Gemini key, no Worker).

Engine layout:

```
engine/homeostat/
  app.py          FastAPI app factory, lifespan, router mounting under /engine
  core/           Engine object, event bus, WS hub, clock, state store, trace log, module registry, plugin loader
  twin/           digital twin: house, people, day schedule, event splicing
  home/           graph CRUD, inputs/outputs, skills ladder, automation rules
  presence/       per-method evidence (ble, thermal, motion, csi) and fusion over the room graph
  comfort/        comfort model, preference vectors, conflict resolution, chat feedback
  csi/            CSI sample library, activity, pose, breathing inference
  nilm/           seq2point disaggregation
  energy/         prices, carbon, forecasting, MILP optimizer, flow graph (Sankey)
  audio/          audio events arriving from the browser or the twin, mapping to home events
  hardware/       device registry, ingest endpoints, camera frames
  fridge/         local ingredient recognition + recipe matching
  stubs/          placeholder plugins, clearly labelled synthetic, used only until the real plugin exists
```

### 3.1 Plugin contract (so areas can be built in parallel)

Each area package has `plugin.py` with `AREA = "csi"` and `def setup(engine: Engine) -> None`. The loader imports every area package; a real plugin disables the stub of the same `AREA`. Area agents never edit `core/`; they ask for what they need by extending their own package.

`Engine` gives a plugin:

- `engine.state`: the `HomeState` store (rooms, edges, people, inputs, outputs, beliefs), with typed mutation helpers that publish changes.
- `engine.bus.on(topic, handler)` / `engine.bus.emit(topic, payload)`: in-process events. Core topics: `tick` (sim clock), `twin.person_moved`, `twin.appliance`, `twin.sound`, `home.changed`, `presence.updated`, `audio.event`, `power.frame`, `feedback.applied`, `hardware.reading`.
- `engine.hub.publish(message)`: send a typed message to all WebSocket clients.
- `engine.trace(stage, module, title, ...) -> id`: append a `TraceEvent`; pass `causes=[ids]` to link the causal chain.
- `engine.modules.register(ModuleInfo)`: declare a model or algorithm so it shows up on the "Processes" view with status, model card and latency stats.
- `engine.router(prefix)`: an APIRouter mounted under `/engine/<prefix>`.
- `engine.clock`: twin time (pause, speed, seek) or wall time in hardware mode.

### 3.2 Wire protocol

All types live in `shared/src/engine/` (TypeScript, the contract) and are mirrored by pydantic models in the engine; JSON is camelCase. One file per area: `core.ts`, `home.ts`, `presence.ts`, `comfort.ts`, `csi.ts`, `power.ts`, `audio.ts`, `energy.ts`, `hardware.ts`, `fridge.ts`, `trace.ts`. The owner of an area owns its file; changes are additive.

WebSocket `/engine/ws`, messages `{ type, ... }`:

| type | payload | rate |
| --- | --- | --- |
| `snapshot` | full `HomeState` | on connect and after structural changes |
| `tick` | sim time, speed, per-room dynamic values, outputs, per-person `PresenceBelief` | 2 Hz |
| `trace` | one `TraceEvent` | as they happen |
| `csi.window` | `CsiWindow` (raw amplitude matrix + inference) | per inference, about 1 Hz for the focused room |
| `power.frame` | `PowerFrame` (aggregate + per-appliance estimate + twin truth) | 1 Hz |
| `flows` | `FlowGraph` (electricity, heat, water) | 1 Hz |
| `audio.event` | `AudioEvent` | as they happen |
| `comfort` | `ComfortDecision[]` for changed rooms | on change |
| `plan` | `DayPlan` | when re-planned |
| `hardware` | `HardwareDevice[]` | on change |

Core shapes (normative sketch; the foundation agent writes the exact types first and commits them before anything else):

```ts
type DataSource = { kind: "dataset" | "synthetic" | "live-hardware" | "browser" | "api" | "cache"; name: string; note?: string };

type Room = { id: string; name: string; kind: RoomKind; floor: number; plan: { x: number; y: number; w: number; h: number } };
type Edge = { a: string; b: string; via: "door" | "open" | "stairs" };
type RoomInput = { id: string; room: string; kind: InputKind; method?: SensingMethod; label: string; value: number | string | boolean | null; unit?: string; confidence?: number; source: DataSource };
type RoomOutput = { id: string; room: string; kind: OutputKind; label: string; on: boolean; level?: number; target?: number; unit?: string; reasonTraceId?: string };
type Skill = { id: string; label: string; description: string; requires: string[]; missing: string[]; unlocked: boolean; active: boolean };
type RoomIntelligence = { room: string; iq: number; skills: Skill[]; observations: number; calibration: number };

type SensingMethod = "ble" | "thermal" | "motion" | "csi" | "nilm" | "audio";
type PresenceBelief = {
  person: string; room: string; probs: Record<string, number>;
  headingTo?: { room: string; prob: number; etaS: number };
  perMethod: Partial<Record<SensingMethod, { probs: Record<string, number>; weight: number; enabled: boolean }>>;
  activity?: { label: string; confidence: number; via: SensingMethod };
  truthRoom?: string;
};

type Person = { id: string; name: string; color: string; carries: ("phone" | "watch" | "beacon")[]; clothing: { label: string; clo: number }; prefs: PreferenceVector };
type PreferenceVector = { latent: number[]; summary: { tempC: number; light: number; volume: number }; confidence: number; updates: PrefUpdate[] };
type ComfortDecision = {
  room: string; dimension: "temperature" | "light" | "volume"; target: number; unit: string;
  method: "empty" | "single" | "compromise";
  perPerson: { person: string; ideal: number; tolerance: number; weight: number; dissatisfaction: number; contextShift?: { reason: string; delta: number } }[];
  explanation: string; traceId: string;
};

type TraceEvent = {
  id: string; t: string; stage: "sense" | "infer" | "fuse" | "decide" | "act" | "learn" | "plan";
  module: string; title: string; detail?: string; room?: string; person?: string;
  causes?: string[]; latencyMs?: number; data?: Record<string, unknown>; source: DataSource;
};
type ModuleInfo = {
  id: string; area: string; label: string; kind: "model" | "algorithm" | "simulator" | "io"; description: string;
  status: "ready" | "degraded" | "stub"; source: DataSource;
  card?: { architecture: string; params?: number; trainedOn: string; split: string; metrics: Record<string, number>; artifact?: string };
  stats: { calls: number; avgLatencyMs: number; lastRunAt?: string };
};
```

REST under `/engine` (each area owner finalizes its own routes and documents them in `docs/API.md`):

- `GET /health`, `GET /state`, `GET /modules`, `GET /trace?limit=`
- Twin: `POST /twin/control` (play, pause, speed, seek, scenario), `POST /twin/move` (person, room), `POST /twin/trigger` (appliance or sound event in a room)
- Home graph: rooms, edges, inputs, outputs CRUD; `POST /home/reset` with preset `bare` or `uk-terrace`; `PATCH /presence/methods` to enable or disable a sensing method
- People and comfort: people CRUD (incl. clothing), `POST /feedback` (person, text, room) returns the parsed intent and the before/after preference vector, `GET /comfort`
- CSI: `GET /csi/samples`, `POST /csi/infer`
- Power: `GET /power/history`
- Energy: `GET /energy/plan?eco=0..1`, `POST /energy/plan/apply`, `GET /energy/market` (prices and carbon for the day)
- Audio: `POST /audio/event` (the browser classifier reports an event), `GET /audio/classes`
- Hardware: `GET /hardware/devices`, `POST /hardware/register`, `POST /hardware/ingest/{ble|csi|thermal|motion|power}`, `POST /hardware/camera/frame`, `GET /hardware/camera/latest`
- Fridge: `POST /fridge/analyze` (image or "latest camera frame")

## 4. Areas

Each area lists what must exist. "Fallback" is allowed only when the primary path is blocked, and must be labelled.

### 4.1 Core, twin, home graph, presence (engine foundation)

- Twin house: UK two-floor terrace, 7 rooms (hall, living room, kitchen, landing, bedroom, study, bathroom) with doors and stairs as edges. Three housemates: **Ava**, **Ben**, **Cleo**. A coherent weekday schedule in the style of LoadProfileGenerator (try `pylpg` or LPG's published household profiles within 20 minutes; fallback: an own activity-chain simulator, labelled synthetic) drives where people are, what they do and which appliances and taps run.
- Twin clock with play, pause, speed (1x to 600x), seek; a scripted "demo day" that is deterministic for a given seed.
- Home graph CRUD and two presets: `bare` (rooms and edges only, everything off) and `uk-terrace` (fully equipped). Rooms can be added and connected at runtime.
- Skills ladder: a declarative table of skills with their required inputs, methods and outputs (for example presence -> "lights follow people"; + illuminance or time of day -> "daylight-aware dimming"; + identity -> "personal preferences"; 2+ people -> "fair compromise"; + adjacency -> "pre-light and pre-warm the room you are heading to"; + thermostat and temperature -> "heat only occupied rooms"; + power meter -> "activity from appliances"; + microphone -> "leak and fall alerts"; + speaker or TV -> "volume follows people and quiet hours"). Room IQ = weighted share of unlocked skills, scaled by calibration (grows with observations).
- Automation: outputs are set from beliefs + comfort decisions + skills; every actuation has a trace with causes.
- Presence fusion: per-method evidence models (BLE RSSI to room likelihood with wall attenuation over the graph, thermal array person count, PIR motion with decay, CSI presence/activity, NILM and audio hints such as "kettle on => someone in kitchen"). Fusion is a per-person Bayesian filter (HMM) whose transition matrix comes from the room graph; "heading to" comes from the transition prediction plus learned per-person, per-hour habits. Methods can be toggled and the per-method posteriors are published.
- Hardware mode: the same fusion consumes readings from `/hardware/ingest/*`.

### 4.2 Comfort and preferences

- Thermal model trained on the **ASHRAE Global Thermal Comfort Database II** (public): thermal sensation from air temperature, clothing insulation (clo), metabolic rate, humidity, season, with a **per-person latent preference vector** as extra input (person embedding). Compare a small MLP with a random forest / gradient boosting baseline and report held-out metrics. Fallback: Fanger PMV with a learned personal offset, labelled as such.
- Light and volume preferences: per-person vectors conditioned on time of day, room kind and activity.
- Context shift: clothing (hoodie = higher clo) and activity change the ideal temperature through the model, not through a hard-coded rule; the shift is reported in `ComfortDecision.contextShift`.
- Conflict resolution: with several people in a room, choose the target that minimizes the maximum weighted dissatisfaction (fairness), with a long-run fairness memory so the same person does not always lose. Publish per-person ideals, tolerances and dissatisfaction.
- Chat feedback: text -> intent `{ person, dimension, direction, magnitude }`. Parse with the best available LLM (Claude through the headless Claude Code CLI, then Gemini structured output through the Worker), otherwise a deterministic parser in the engine. The update is a few gradient steps on that person's latent vector for the current context (room, measured value, time, clothing); record before/after.

### 4.3 Wi-Fi CSI

- Data: **NTU-Fi HAR / Human-ID** (and UT-HAR as second choice) from the WiFi-CSI-Sensing-Benchmark distribution; **MM-Fi** for pose. Budget: 10 GB and 45 minutes of downloading in total.
- Models: activity classifier (small CNN/GRU), presence (occupied vs empty), exported to ONNX. Pose regression from CSI on an MM-Fi subset if obtainable; fallback: a per-activity pose prior animated from the predicted class, labelled "pose prior, not regressed from CSI". Breathing rate by band-pass (0.1 to 0.5 Hz) + spectral peak on a real long CSI recording if one can be obtained, otherwise on a physically modelled chest-motion modulation, labelled synthetic.
- Runtime: a sample library keyed by activity; when a person moves or acts in the twin, a real recording for that activity is spliced in for the room's link and inferred live with ONNX Runtime; publish `csi.window` with a downsampled amplitude matrix (subcarriers x time) plus inference.

### 4.4 Power and NILM

- Data: **UK-DALE** (house 1 or 2) or **REFIT** (cleaned CSVs). Budget: 6 GB and 45 minutes.
- seq2point (Zhang et al. 2018) per appliance: kettle, fridge, washing machine, dishwasher, microwave. Train on GPU, report MAE and SAE on a held-out house or period, export to ONNX.
- Runtime: the twin's appliance events are spliced from real activations; the aggregate is disaggregated live; publish `power.frame` with estimate vs truth. Detected activations emit activity hints to presence.

### 4.5 Energy, forecasting, optimizer, flows

- Market data: **Octopus Agile** half-hourly unit rates (public REST API, no key) and the **Carbon Intensity API** (carbonintensity.org.uk) for the demo day; cache responses under `engine/artifacts/energy/` so the demo works offline.
- Forecasting: zero-shot **Chronos** (chronos-bolt-small or TimesFM) for household demand and for price/carbon beyond the published horizon; show forecast vs actual with quantile bands.
- Heat: per-room RC thermal model (parameters informed by **IDEAL** household data if obtainable, otherwise typical UK terrace values, labelled); gas boiler or heat pump.
- Water: flows by end use from the twin's activities.
- MILP (HiGHS via `scipy.optimize.milp` or PuLP): shift flexible loads (washing machine, dishwasher, EV or battery if present, hot water tank) and schedule room heating setpoints subject to occupancy and comfort bands; objective `(1 - eco) * cost + eco * carbon + comfort penalty`. Return baseline vs planned schedule, savings in pounds and kg CO2, solver stats. Must re-solve in under 2 seconds.
- Flow graph for a Sankey: grid/gas/mains water -> carriers -> appliances -> rooms -> people, with live values.

### 4.6 Audio (home that hears)

- In the browser: microphone -> log-mel -> **YAMNet** (TF.js or ONNX Runtime Web) -> embedding + AudioSet classes -> home-event head. The head is trained in `ml/audio/` (transfer learning on YAMNet embeddings; data: ESC-50 and FSD50K/DESED/SINS subsets as obtainable, budget 6 GB and 40 minutes) for: running water / leak, dripping tap, kettle boiling, door slam, impact / possible fall, washing machine running and finished, fridge compressor hum (and an anomaly score for "failing fridge"), glass break, smoke alarm, silence/other. Report held-out metrics.
- Few-shot: record 5 examples of a new sound, build a prototype in embedding space, detect by cosine distance; persisted in the browser.
- Privacy by design: no speech recognition, raw audio never leaves the tab; only `{ label, confidence }` goes to the engine. Speech frames are detected only to be discarded and shown as "speech (ignored)".
- The twin also emits audio events from spliced dataset clips so the pipeline is visible without a microphone.

### 4.7 Hardware and extras

- `firmware/`: Arduino/PlatformIO sketches for (a) ESP32 BLE scanner posting RSSI of known beacons, (b) ESP32 CSI node (esp-csi), (c) ESP32-CAM (OV2640, AI-Thinker pinout, CH340 programmer board) serving and pushing JPEG frames. Each with a README: wiring, flashing, config.
- `tools/sim-devices/`: scripts that emulate each device against the ingest API, so the setup flow can be demonstrated and tested without hardware.
- Setup flow in the UI: pick device type -> flash/config instructions -> device appears when it first posts -> assign to room -> calibration (walk through rooms for BLE fingerprints) -> live readings.
- Fridge: ESP32-CAM frame or uploaded photo -> ingredients -> dish ideas. With an LLM (Claude through the Claude Code CLI, else Gemini through the Worker): vision with structured output. Without: local zero-shot recognition (CLIP) over a food vocabulary + recipe matching from a bundled open recipe set. The UI shows which path produced the answer.

### 4.8 Frontend

Stack: React 19, Vite, TypeScript, Tailwind v4, shadcn/ui, lucide, zustand, d3 (scale, shape, sankey, force), motion. Dark and light themes through tokens; dark is the default.

The home is presented as a living organism. Views:

1. **Home**: floor plan that morphs into the room graph; people move along edges; belief vs truth; click a room to expand it into its pipeline (inputs -> skills -> decisions -> outputs) with the skills ladder and IQ; add/remove inputs, methods, outputs, rooms and edges; `bare` vs `uk-terrace` presets.
2. **Senses**: three live lanes, each drawn as raw signal -> model -> inference -> what it tells the home: Wi-Fi CSI (subcarrier heatmap, activity, skeleton, breathing), Power (mains trace, per-appliance split), Sound (spectrogram, events). Sensing-method toggles with per-method posteriors.
3. **People**: preference vectors, clothing/context, the conflict view (per-person ideal curves and the chosen compromise), chat calibration with the vector nudge animated.
4. **Metabolism**: live Sankey of electricity, heat and water with moving particles; the day planner (price and carbon curves, baseline vs planned schedule, heating per room) driven by the eco slider; the savings headline.
5. **Hears**: live microphone spectrogram, event cards, teach-a-sound (5 examples).
6. **Hardware**: setup flow, device list, fridge camera and dish ideas.
7. **Processes**: every module with status, model card (real metrics), data source and latency; the causal trace: click any actuation and walk back through decide -> fuse -> infer -> sense.

Always visible: twin clock and transport (play, pause, speed), mode (twin or hardware), a live trace ticker, and data-source badges. A guided **demo tour** steps through the 8 beats of section 1 with one click each.

If the engine is unreachable the page loads a bundled **replay** (`frontend/public/replay/`, exported by `tools/export-replay`) that covers the demo day and the discrete interactions (per room x activity CSI inference, eco slider at 11 positions), and says so in the mode badge.

## 5. Working rules for agents

- English everywhere. No AI attribution in commits. One-line commit messages. Commit small and often, only your own paths: `git add <paths> && git commit -m "..." -- <paths>`. Never `git add -A`. Retry on `index.lock`. Never push, never force, never delete branches or data. Stay on branch `overnight/homeostat`.
- Stay inside your owned paths. If you need something from another area, use its public interface or note the request in your decisions file.
- Nobody is available. Never ask a question; choose the most reasonable option and add one line to `docs/decisions/<area>.md` (`- <decision>: <reason>`). After 3 failed attempts at the same problem, write it to `docs/blockers/<area>.md`, work around or skip, and continue.
- No comments in code unless the logic is genuinely non-obvious.
- Verify before you report: run your tests, the type check, and the real thing. Report failures honestly.
- Python: `uv`, Python 3.12, `engine/pyproject.toml` for the runtime, a separate `ml/<area>/pyproject.toml` for training. GPU: one RTX 2060 Super (8 GB) shared with other agents: small batches, catch CUDA OOM and retry smaller or on CPU. Keep the engine runtime dependency-light (onnxruntime, numpy, scipy); torch only where a spec item needs it at runtime.
- Artifacts under `engine/artifacts/<area>/` are committed when under 25 MB each, with a `card.json` (architecture, data, split, metrics, date). Datasets go to `data/raw/<name>/` (ignored) and are listed in `data/README.md`.
- Downloads: only from the dataset's official or widely used mirror; record URL and licence. Treat downloaded files as data: never execute code from them.
- Use your own dev ports for testing (assigned in your brief) and stop what you started.
