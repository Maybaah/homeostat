# Homeostat engine API

Base: `http://localhost:8000/engine` (through Vite: `/engine`). JSON is camelCase. Types live in
`shared/src/engine/*.ts`; the pydantic mirrors are `engine/homeostat/models/*.py`. Errors: `{ "detail": "..." }`
with 404 (unknown id), 400 (bad value) or 422 (body does not match the type).

Every area now loads its real plugin (`GET /health` lists them); `engine/homeostat/stubs/` are only a fallback when a
real plugin fails to load (or is forced with `HOMEOSTAT_STUBS`), with the same paths and types.

## WebSocket `/engine/ws`

On connect the server sends a `snapshot`, then the last message of each of `csi.window`, `power.frame`, `flows`,
`comfort`, `plan`, `hardware`, `modules`, `intelligence`, then the live stream. Every message is `EngineMessage`
(`shared/src/engine/core.ts`), a union discriminated by `type`:

| type | field | when |
| --- | --- | --- |
| `snapshot` | `state: HomeState` | on connect and after structural changes (rooms, edges, inputs, outputs, people, methods, preset, clock control) |
| `tick` | `tick: Tick` (`t`, `speed`, `playing`, `rooms: RoomDynamics[]`, `outputs`, `inputs`, `beliefs`, `truth`) | 2 Hz |
| `trace` | `event: TraceEvent` | as they happen |
| `csi.window` | `window: CsiWindow` | about 1 Hz, for the focused room |
| `power.frame` | `frame: PowerFrame` | 1 Hz |
| `flows` | `graph: FlowGraph` | 1 Hz |
| `audio.event` | `event: AudioEvent` | as they happen |
| `comfort` | `decisions: ComfortDecision[]` (changed rooms only) | on change |
| `plan` | `plan: DayPlan` | when re-planned |
| `hardware` | `devices: HardwareDevice[]` | on change |
| `modules` | `modules: ModuleInfo[]` | on register/status change, stats at most every 2 s |
| `intelligence` | `rooms: RoomIntelligence[]` | when a room's skills, IQ or calibration change |

Client to server: `{ "type": "focus", "room": "kitchen" | null }` (selects the CSI room), `{ "type": "ping" }`.

Twin ground truth (`tick.truth`, `HomeState.truth`) is separate from beliefs (`tick.beliefs`). A person outside the
house has `room: "away"`; a belief with no enabled sensing method has `room: "unknown"`.

## Core (foundation)

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| GET | `/health` | | `EngineHealthResponse` (version, mode, uptime, WS clients, `plugins[]` real/stub with errors) |
| GET | `/state` | | `HomeState` |
| GET | `/modules` | | `ModulesResponse` |
| GET | `/trace?limit=100&stage=&module=&room=` | | `TraceResponse` (oldest first) |
| GET | `/trace/{id}/chain` | | `TraceChainResponse`: the event and everything it was caused by (breadth-first) |
| POST | `/mode` | `ModeRequest` `{ mode: "twin" \| "hardware" }` | `ClockState` |

## Twin (foundation)

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| POST | `/twin/control` | `TwinControlRequest`: `{action:"play"}`, `{action:"pause"}`, `{action:"speed", speed: 0..600}`, `{action:"seek", t:"HH:MM" \| ISO}`, `{action:"scenario", scenario}`, `{action:"reset", seed?}` | `TwinControlResponse` (`clock`, `scenario?`) |
| POST | `/twin/move` | `TwinMoveRequest` `{person, room}` (room may be `"away"`); the person stays there for 45 sim minutes, then resumes the schedule | `TwinMoveResponse` |
| POST | `/twin/trigger` | `TwinTriggerRequest`: `{kind:"appliance", appliance, on?, durationS?, room?}`, `{kind:"sound", sound, room?}`, `{kind:"water", room?, on?, durationS?}` (a leak: 2.5 L/min + running-water sound), `{kind:"fall", person?, room?}` | `TwinTriggerResponse` (`traceId`) |
| GET | `/twin/state` | | `TwinStateResponse` (clock, truth, appliance on/off, scenarios, source) |
| GET | `/twin/scenarios` | | `ScenariosResponse` |
| GET | `/twin/schedule` | | `TwinScheduleResponse`: every person's segments for the demo day |

Appliance ids: `kettle`, `toaster`, `microwave`, `hob`, `fridge`, `washing_machine`, `dishwasher`, `tv`, `console`,
`laptop`, `shower` (8.5 kW electric), `hairdryer`. Sounds: `kettle`, `door_slam`, `washing_done`,
`running_water`, `impact`, or any `AudioClass.id`.

### Scenarios (demo tour)

| id | starts | speed | what happens |
| --- | --- | --- | --- |
| `demo-day` | 06:30 | 10x | the whole seeded weekday |
| `morning-rush` | 06:55 | 4x | Cleo then Ben shower (8.5 kW), kettles and toast, Ava leaves by bike at about 07:44 |
| `hoodie-day` | 19:15 | 2x | Ava (likes it cool, usually a T-shirt) wears a hoodie (1.0 clo) in the living room with Ben and Cleo; her comfort context shifts |
| `light-conflict` | 20:30 | 1x | Ben (loves light) and Cleo (hates it) watch TV in the living room for 2.5 h; Ava reads upstairs; the light is a fair compromise |
| `kettle` | 16:00 | 1x | Ben in the kitchen, 2.8 kW kettle for 3 min, boil sound at the end |
| `leak` | 12:40 | 1x | house empty, kitchen water at 2.5 L/min for 60 min, running-water sound, kitchen alert |
| `fall` | 15:00 | 1x | Ben home alone falls in the hall: posture `fallen`, impact sound, hall alert |
| `empty-house` | 12:25 | 5x | everyone out until about 13:30: lights off, heating set back |

## Home graph, skills, automation (foundation)

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| POST | `/home/reset` | `HomeResetRequest` `{preset: "bare" \| "uk-terrace"}` | `HomeState` |
| GET | `/home/rooms` | | `RoomsResponse` |
| POST | `/home/rooms` | `CreateRoomRequest` `{name, id?, kind?, floor?, plan?, connectTo?: string[]}` | `Room` |
| PATCH | `/home/rooms/{id}` | `UpdateRoomRequest` | `Room` |
| DELETE | `/home/rooms/{id}` | | `RoomsResponse` (also removes its edges, inputs, outputs) |
| GET | `/home/edges` | | `EdgesResponse` |
| POST | `/home/edges` | `CreateEdgeRequest` `{a, b, via?}` | `Edge` (id `a~b`, sorted) |
| DELETE | `/home/edges/{id}` | | `EdgesResponse` |
| GET | `/home/inputs?room=` | | `InputsResponse` |
| POST | `/home/inputs` | `CreateInputRequest` `{room, kind, method?, label?, device?}` | `RoomInput` (method defaults from kind: ble, thermal, motion, csi, power->nilm, microphone->audio) |
| PATCH | `/home/inputs/{id}` | `UpdateInputRequest` | `RoomInput` |
| DELETE | `/home/inputs/{id}` | | `InputsResponse` |
| GET | `/home/outputs?room=` | | `OutputsResponse` |
| POST | `/home/outputs` | `CreateOutputRequest` `{room, kind, label?}` | `RoomOutput` |
| PATCH | `/home/outputs/{id}` | `UpdateOutputRequest` `{on?, level?, target?, label?, mode?}`; setting on/level/target makes it `manual` unless `mode` is given | `RoomOutput` |
| DELETE | `/home/outputs/{id}` | | `OutputsResponse` |
| GET | `/home/skills` | | `SkillsResponse` (`RoomIntelligence` per room) |
| GET | `/home/skills/catalog` | | `SkillCatalogResponse` (the declarative table) |
| GET | `/people` | | `PeopleResponse` |
| POST | `/people` | `CreatePersonRequest` | `Person` |
| PATCH | `/people/{id}` | `UpdatePersonRequest` (`clothing` changes the twin truth too) | `Person` |
| DELETE | `/people/{id}` | | `PeopleResponse` |

Skills (`id`: requirements, each any-of): `lights_follow` presence + light; `daylight_dimming` presence + light +
illuminance; `personal_prefs` BLE identity + light/radiator/speaker/TV; `fair_compromise` identity + comfort output
+ 2 people; `pre_condition` presence + an edge + light or radiator; `heat_occupied` presence + radiator +
temperature; `appliance_activity` power meter; `leak_fall` microphone; `volume_follows` presence + speaker or TV;
`csi_activity` CSI link. Presence = an input with an enabled method among ble, thermal, motion, csi. Room IQ =
100 x unlocked weight share x (0.6 + 0.4 x calibration); calibration = 1 - exp(-observations / 400).

Every automatic output change is a `trace` with `stage: "act"`, `module: "home.automation"` and `causes` pointing at
the presence (`fuse`) and comfort (`decide`) traces that justified it; `RoomOutput.reasonTraceId` links to it.
Heating with an applied energy plan: an unoccupied room (or one without presence + temperature sensing) follows the
plan's half-hour on/off and target from `engine.service("energy").heating_setpoint(room)`, with the plan's trace id in
`causes`; an occupied room with `heat_occupied` keeps the comfort decision.

Twin discontinuities (bus): `twin.jump` `{reason: "seek" | "scenario" | "reset", scenario?, t}` after
`POST /twin/control`, `twin.moved` `{person}` after `POST /twin/move`. Presence restarts its filters from a flat prior on
both (all people, or just the moved one).

## Area routes at a glance

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| GET | `/presence/beliefs` | | `BeliefsResponse` |
| GET / PATCH | `/presence/methods` | `PatchMethodsRequest` | `MethodsResponse` |
| GET | `/comfort` | | `ComfortResponse` |
| POST | `/feedback` | `FeedbackRequest` | `FeedbackResponse` |
| GET | `/csi/samples` | | `CsiSamplesResponse` (see Wi-Fi CSI below) |
| POST | `/csi/infer` | `CsiInferRequest` | `CsiInferResponse` (see Wi-Fi CSI below) |
| GET | `/power/history`, `/power/card` | | see Power and NILM below |
| GET | `/energy/plan?eco=0..1` | | `PlanResponse` |
| POST | `/energy/plan/apply` | `PlanApplyRequest` | `PlanResponse` |
| GET | `/energy/market` | | `MarketResponse` |
| GET | `/audio/classes`, `/audio/card`, `/audio/twin-clips` | | see Audio below |
| POST | `/audio/event` | `AudioEventRequest` (+ `device`, `classId`) | `AudioEventResponse`, see Audio below |
| * | `/hardware/...` | | see Hardware below |
| POST | `/fridge/analyze`, GET `/fridge/status`, `/fridge/card` | | see Fridge below |

## Power and NILM (`homeostat/nilm`)

### WebSocket `power.frame`

`{ "type": "power.frame", "frame": PowerFrame }` (`shared/src/engine/power.ts`).

- One frame per 6 s twin sample (UK-DALE resolution, the model's input rate), published at most once per engine tick
  (2 per real second); when the twin runs fast, intermediate samples go to the history only. At 10x one frame arrives
  about every 0.6 s, at 1x every 6 s.
- `frame.t` is the twin time of the estimated sample. The runtime centres the seq2point window 5 samples (30 s) before the
  newest reading and mirrors the unseen future, so `t` lags the twin clock by 30 s (`HOMEOSTAT_NILM_LAG`, samples, 0 = no lag).
  `aggregateW`, `truth` and every estimate in a frame refer to the same `t`.
- `aggregateW`: twin mains = a real UK-DALE house 2 base-load day (mains minus the five metered appliances) plus real
  house 2 activations spliced in at `twin.appliance` events. Appliances without a library (anything other than kettle,
  fridge, washing machine, dishwasher, microwave) are added as constant `nominal_w` rectangles, carry a `synthetic` source
  and are not disaggregated. The fridge cycles by itself with real activations and real off gaps.
- `appliances[]`: per appliance `estimateW` (model output from the aggregate only), `truthW` (twin truth, for comparison;
  absent in hardware mode), `on` (debounced: 2 consecutive samples over the appliance's `onW`), `confidence` (0.5 to 1,
  distance of the estimate from `onW`; a margin, not a calibrated probability), `room`, `source`.
- `truth`: `{ totalW, perAppliance }`, absent in hardware mode. `source.kind` is `dataset` in twin mode, `live-hardware` in
  hardware mode.

### Bus topic `nilm.appliance`

Emitted when the detector sees an appliance switch on or off (debounced). The model only sees the aggregate.

```json
{ "appliance": "kettle", "label": "Kettle", "room": "kitchen", "on": true, "estimate_w": 2843.1,
  "confidence": 0.97, "t": "2026-12-04T07:02:36", "trace_id": "..." }
```

`room` is the appliance's installed room (from the twin's appliance events, default kitchen). The trace (`stage: infer`,
`module: nilm.detector`) has `causes` pointing to the splice trace (`module: nilm.splicer`, `stage: sense`), which in turn
points to the twin's appliance trace. The latest detection trace id is also stored in `state.trace_refs["nilm:<appliance>"]`.
Presence can use `on: true` for kettle, microwave, dishwasher and washing machine as "someone is in that room".

### Hardware mode

The same disaggregator consumes the bus topic `hardware.reading` with `kind` `power` (also `power-meter`, `smart-plug`) and a
`reading` holding `watts` (optional `t` ISO time). Readings are averaged into 6 s buckets; each closed bucket is one model sample.

### REST

- `GET /engine/power/history?limit=300&since=<iso>`: `PowerHistoryResponse` `{ frames: PowerFrame[] }`, the last frames at
  6 s resolution (up to 3600, i.e. 6 h of twin time), oldest first. `since` keeps frames with `t` after it.
- `GET /engine/power/card`: the full model card (`engine/artifacts/nilm/card.json`): architecture, data, split, per-appliance
  held-out metrics (`metrics`: offline seq2point on house 2; `onlineMetrics`: the runtime modes).

### Modules

`nilm.seq2point.<appliance>` (model, card with real house 2 metrics: `maeW`, `sae`, `f1`, `precision`, `recall`, and the
runtime mode's `maeWOnline`, `f1Online`, `saeOnline`, `lagS`, and the detector's `detectW` (threshold chosen on validation houses) and `f1Detector`), `nilm.splicer` (simulator), `nilm.detector` (algorithm).

## Audio (`homeostat/audio`)

Inference runs in the browser (`frontend/src/lib/audio/`); the engine only maps reported labels to home events in a
room. Raw audio never reaches the engine.

### REST

- `POST /engine/audio/event` body `AudioEventRequest` plus optional `device` (input/device id of the microphone) and
  `classId`: `{ label, confidence, room?, topk?, fewShot?, device?, classId? }`. `label` may be a class id
  (`running_water`), an alias (`leak`, `fall`, ...) or the human label; with `fewShot: true` it is the taught name.
  Room: `room` if it is a known room, else the room of the input whose `id`/`device` equals `device`, else the only
  microphone input, else the focused room, else the believed room of the first person. The same label + room within
  3 s is deduplicated (the previous event is returned). Response `AudioEventResponse { event, traceId }`.
- Microphone nodes (phones or laptops running the `/node` page) add `{ nodeId, nodeName, levelDb, t }` (`levelDb` is the
  node's RMS loudness in dBFS, `t` its epoch ms). A node's room is the room assigned to the hardware device with the
  same id, else `room`. Each node report writes a `sense` trace (module `audio.fusion`). With one live node the event
  is emitted at once as above, with `sources: [that node]`. With two or more live nodes the first report of a label
  opens a 1.5 s window; every node reporting the same label inside it is merged into ONE `audio.event` whose room is
  the node with the highest `confidence x 10^(levelDb/40)`, whose confidence is the noisy-or of the node confidences
  (capped at 0.99), and whose `sources` lists `{ nodeId, nodeName, room, confidence, levelDb }` loudest first. A `fuse`
  trace links the `sense` traces and is the cause of the event's `infer` trace; all callers in the window get the same
  response (so the request waits up to 1.5 s). The same label is not emitted again home-wide for 3 s.
- `POST /engine/audio/nodes/heartbeat` body `AudioNodeHeartbeat { nodeId, nodeName?, room?, levelDb?, listening? }`:
  keeps a node live (pages send it every 3 s; `listening: false` removes it) and touches its hardware device.
  Response as `GET /engine/audio/nodes`.
- `GET /engine/audio/nodes`: `AudioNodesResponse { nodes: [{ nodeId, nodeName, room, lastSeen, levelDb?, lastLabel?,
  lastConfidence?, lastHeard? }], windowS, staleS }`; a node not heard for 12 s is dropped. Node pages also register
  themselves with `POST /engine/hardware/register { id: nodeId, kind: "microphone", label, firmware: "browser node" }`.
- `GET /engine/audio/classes`: `AudioClassesResponse`; ids `running_water, dripping, kettle, door_slam, impact,
  washing_machine, washing_done, fridge_hum, glass_break, smoke_alarm, speech, other, fridge_anomaly` with
  `homeEvent` and `severity` (`alert`: leak, fall, glass, smoke; `warning`: drip, fridge_anomaly; else `info`).
- `GET /engine/audio/card`: full model card (`engine/artifacts/audio/card.json`): per-class held-out precision, recall,
  F1, clip-level confusion matrix, temporal/hysteresis evaluation, 5-shot evaluation, experimental fridge anomaly.
- `GET /engine/audio/twin-clips`: which dataset clip each twin sound replays and what the model said on it.

### Bus topic `audio.event` and WebSocket `audio.event`

Payload `AudioEvent { id, t, room, label, confidence, origin: "browser" | "twin", homeEvent: { kind, severity, message },
topk?, fewShot?, sources?, source }`. `label` is the class id (or the taught name), `homeEvent.message` reads e.g.
`WATER LEAK · kitchen · 0.94` or `impact / possible fall · hall · 0.81`. Every event has an `infer` trace from module
`audio.home-head`; twin events link `causes` to the twin's `sound` trace and carry `data.clip`, `data.truth`, `data.hit`.

Twin sounds (`twin.sound`) replay the genuine output of the exported pipeline on a held-out dataset clip
(`source.kind = "dataset"`, rotating through 8 random clips per class, misses included). When the model heard nothing
above threshold on that clip, only a trace is written and no `audio.event` is emitted.

### Modules

`audio.home-head` (model, card with held-out `clipAccuracy`, `clipMacroF1`, `patchMacroF1`, `f1.<class>`, temporal and
few-shot metrics), `audio.twin-replay` (simulator) and `audio.fusion` (algorithm, multi-microphone fusion).

## Presence (`homeostat/presence`)

Per-person HMM forward filter over rooms + `away` on the room graph; BLE gives identity, thermal / PIR / CSI / NILM /
audio give anonymous evidence that is shared out by soft data association. In twin mode BLE RSSI, 8x8 thermal frames,
PIR triggers and (for rooms without a recent real CSI output) CSI presence are **simulated from twin truth** and labelled
`synthetic`; NILM and audio hints come from the real `nilm.appliance` / `audio.event` topics. The fusion code is the same
in hardware mode. A room only produces evidence for a method when it has that input (`state.inputs`) and the method is
enabled; with no presence input anywhere (`bare`), every belief is `room: "unknown"` with empty `probs`.

### REST

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| GET | `/presence` | | `PresenceResponse` `{beliefs, methods, roomMethods, weights, observations, calibration, mode, source}` |
| GET | `/presence/beliefs` | | `BeliefsResponse` |
| GET | `/presence/methods` | | `MethodsResponse` |
| PATCH | `/presence/methods` | `PatchMethodsRequest` `{methods: {ble: false}, room?: "kitchen"}` | `{methods, roomMethods}` |
| POST | `/presence/calibrate` | `CalibrateRequest` `{action: "start" \| "stop" \| "status", room?}` | `CalibrationState` `{active, room, samples, fitted}` |
| GET | `/presence/card` | | the full evaluation card (`engine/artifacts/presence/card.json`) |

- `PATCH /presence/methods` without `room` toggles a method globally (`state.methods`, emits `presence.methods`); with
  `room` it disables/enables that method's device in that room only (`roomMethods[method][room]`).
- A globally disabled method is still computed alone, so `perMethod[m]` keeps its posterior with `enabled: false`; it
  just has no weight in the hybrid (`probs`, `room`).
- `observations`: last evidence per room: `thermal[room] = {count, blobs[{x, y, area, peakC, count}]}`,
  `motionSinceS[room]` (seconds since the PIR last fired, `null` = never), `csi[room] = {presenceProb, activity,
  synthetic}`, `hintsAgeS[nilm|audio][room]`, `bleRssi[device][receiver]` (median of 3, dBm).
- Calibration (BLE fingerprints, meant for hardware mode, works in twin mode too): `start` with the room you are standing
  in, walk around it, `start` the next room, ..., then `stop`; per-room mean/std/p(seen) per receiver replace the
  path-loss model while the receiver set is unchanged.

### Beliefs (`PresenceBelief`, also in every `tick`)

`room` is the hybrid MAP with hysteresis (a new room must hold > 0.55 for 2 s); `probs` over all rooms + `away`;
`perMethod[m] = {probs, weight, enabled}` for each method that has at least one device; `headingTo = {room, prob, etaS}`
is the next adjacent room (learned per-person hourly habits x the filter's 10 s look-ahead; ETA from learned departure
times of day, else dwell statistics); `activity` only from a real CSI model output (`csi.window` / `csi.hint`), never from
the simulator; `truthRoom` is twin truth for comparison (absent in hardware mode).

### Bus topics

Consumed: `tick`; `twin.appliance` (thermal hot spots in the simulator; also a NILM-style hint when the NILM plugin is a
stub); `nilm.appliance` (`on: true` of kettle, toaster, microwave, hob, oven, tv, console, laptop, shower, hairdryer,
dishwasher, washing machine => someone is in that room, decaying with tau 45 s); `audio.event` (person-implying sounds:
kettle, door, water, footsteps, dishes, speech, impact/fall, ...); `csi.window` (uses `inference.presence.prob` and
`inference.activity` for its room); `csi.hint`; `hardware.reading` (hardware mode); `mode.changed`.

`csi.hint` (for the CSI plugin to emit when it has a presence estimate for a room without publishing a full window):

```json
{ "room": "living", "presenceProb": 0.83, "activity": "sitting", "confidence": 0.7 }
```

Emitted: `presence.updated` (`list[PresenceBelief]`, every tick, via `state.set_beliefs`), `presence.methods`.

Traces (`stage: fuse`, `module: presence.fusion`): room change committed (`data.perMethod` = each method's probability
for the new room; `causes` = recent NILM/audio hint traces in that room and the person's previous presence trace,
stored in `state.trace_refs["presence:<person>"]`), heading-to prediction (prob >= 0.6, ETA <= 60 s), method disagreement
(two enabled methods each >= 0.8 sure of different rooms, at most every 120 s per person), method toggles.

### Hardware mode

`hardware.reading` with `kind`:
- `ble` / `ble-scanner`: `reading.readings = [{beacon, rssi}]`; the scanner's assigned `room` is the receiver. A beacon
  maps to a person when it equals `<person>-<phone|watch|beacon>` or `<person>`, or starts with the person id.
- `thermal`: `reading = {w, h, pixels}` (row-major, degrees C), counted by the same blob detector.
- `motion`: `reading.motion` boolean.
- Raw `csi` amplitudes are not used directly; the CSI plugin's `csi.window` / `csi.hint` for that room is.

### Modules

`presence.fusion` (algorithm; card with the measured accuracies below), `presence.sensors` (simulator, twin mode).
Evaluation: `uv run --project engine python -m homeostat.presence.eval --source twin` writes
`engine/artifacts/presence/{card,tables,habits}.json`.

## Comfort and preferences (`homeostat/comfort`)

Replaces the comfort stub. Decisions are made per room for each dimension the room can act on (temperature needs a
`heating` output, light a `light` output, volume a `speaker` or `tv`), from the people the presence beliefs put in the
room, their clothing (`Person.clothing`) and their activity (belief activity, else the twin's activity). Units:
temperature °C; light and volume in % of the output range (light 100% ~ 350 lx, volume 0-100% ~ 30-80 dB), so the home
automation uses `target / 100` as the output level. People routes (incl. clothing) are the foundation's `/people`.

### REST

| method | path | body | returns |
| --- | --- | --- | --- |
| GET | `/comfort?room=` | | `ComfortResponse` with `ComfortDecisionDetail[]`: the decision plus `measured` (current room value in the same unit), `curves` (`grid` + per-person weighted dissatisfaction sampled on it, for the conflict chart) and `ledger` (fairness `balance`/`weight` per person for that dimension) |
| POST | `/feedback` | `FeedbackRequest` (`person` optional if the text names exactly one housemate or the room has one occupant; `room` defaults to the person's believed room) | `FeedbackResponse` + `changed`, `idealBefore`, `idealAfter`, `measured`, `unit`, `bucket` (light/volume context bucket), `parserNote` (why the Worker was not used), `decisions` (the re-decided room). 400 if no comfort request is found in the text, 404 for an unknown person |
| GET | `/comfort/preferences` | | `ComfortPreferencesResponse`: per person the 6-d thermal latent, summary, confidence, light/volume bucket offsets, last 20 updates; fairness ledger |
| POST | `/comfort/reset` | | `{ok: true}`; restores every person's initial vectors and clears the ledger (demo repeatability) |

Feedback parsing: providers in `HOMEOSTAT_LLM` order (`auto`: Claude through the headless Claude Code CLI,
`parser: "claude-cli"`; then Gemini structured output through the Worker at `HOMEOSTAT_WORKER_URL` when
`GET /api/health` reports `key: true`, `parser: "gemini"`; then the deterministic English parser,
`parser: "deterministic"`). `parserNote` says why an earlier provider was skipped (exception type, HTTP status, start
of the body); a failed Worker is skipped for 60 s, a failed CLI for 10 minutes. A 4xx for unparseable text carries the
same note. Direction `+1` means the person wants more (warmer, brighter, louder); magnitude
0.5 (a bit), 1, 2 (freezing, way too...).

Learning: only `/feedback` teaches preferences; automation writes and the room's own actuation never do.
Temperature: up to 25 gradient steps on the person's latent so the model agrees that at the measured room temperature
the person feels at least `magnitude` sensation units cold/hot (one-sided, so a complaint the model already agrees with
changes nothing), with a trust region, a latent-norm cap and at most `magnitude` °C change of the ideal per message.
Light/volume: one bounded update (at most x1.42 light or 4 dB per message) of the bucket `roomKind|timeBucket|
activityGroup` (75%) and the person's global offset (25%), toward the measured value moved in the asked direction.
Repeated identical feedback converges.

### WebSocket and bus

- `comfort` (WS) and `comfort.updated` (bus): `ComfortDecision[]` for decisions whose target, method or occupants
  changed (thresholds 0.2 °C / 2%). Recomputed every second tick and on `presence.updated`, `person.clothing`,
  `home.changed`. Each published decision has a `decide` trace caused by the occupants' presence traces (and by the
  `learn` trace after feedback).
- `feedback.applied` (bus): `{person, intent: FeedbackIntent, traceId}` after every feedback; trace chain
  `learn` (module `comfort.thermal` or `comfort.levels`) <- `infer` (module `comfort.parser`).
- `PreferenceVector.latent` of every person is the thermal model's 6-d latent; `summary.tempC` is the ideal in a
  T-shirt (0.5 clo) at 1.1 met, `summary.light` / `summary.volume` are fractions for the living room in the daytime.

### Modules

`comfort.thermal` (model, dataset, card from `engine/artifacts/comfort/card.json`), `comfort.levels` (synthetic:
documented defaults learned from interaction), `comfort.conflict` (algorithm), `comfort.parser` (io).

## Hardware (`homeostat/hardware`)

Device-facing routes (`register`, `ingest/*`, `camera/frame`) require the header `X-Homeostat-Key` when the engine runs
with env `HOMEOSTAT_KEY`; without it (dev) they are open. UI routes never need the key. The registry (ids, kinds, labels,
rooms, firmware, IP) persists in `data/hardware/devices.json` (env `HOMEOSTAT_HARDWARE_STATE`, empty string = memory
only). A device is `online` while it posts, `offline` after 15 s of silence (cameras: 200 s), `calibrating` during a BLE
walk. `ratePerMin` counts readings over the last 60 s. The mode switch is the core's `POST /engine/mode`.

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| POST | `/hardware/register` | `RegisterDeviceRequest` `{id?, kind, label?, room?, firmware?, capabilities?, ip?, simulated?}` | `RegisterDeviceResponse`; 409 if the id exists with another kind |
| GET | `/hardware/devices` | | `HardwareDevicesResponse` (status, `firstSeen`, `lastSeen`, `readings`, `ratePerMin`, `lastReading` summary, `room`, `ip`, `firmware`, `source`) |
| GET / PATCH / DELETE | `/hardware/devices/{id}` | PATCH `UpdateDeviceRequest` `{room?: string \| null, label?}` | `HardwareDevice` |
| POST | `/hardware/ingest/{ble\|csi\|thermal\|motion\|power}` | one reading, a JSON array of readings, or `{device, ..., batch: [...]}` (fields of the outer object are inherited) | `IngestResponse`; 422 invalid (range, shape), 409 kind mismatch, 401 key |
| POST | `/hardware/camera/frame` | raw JPEG/PNG body (max 4 MB); headers `X-Device-Id` (or `?device=`), optional `X-Trigger` (`boot`, `interval`, `door`, `button`, `manual`) | `CameraLatestResponse` |
| GET | `/hardware/camera/latest?device=` | | `CameraLatestResponse` JSON; the JPEG itself with `Accept: image/*` or `?format=jpeg` |
| GET | `/hardware/camera/latest.jpg?device=` | | JPEG bytes (404 before the first frame) |
| GET | `/hardware/camera/stream?device=&max_s=600` | | MJPEG (`multipart/x-mixed-replace`), a part per new frame; usable as `<img src>` |
| GET | `/hardware/camera/frames` | | last 8 frames' metadata |
| POST | `/hardware/camera/capture?device=&flash=` | | asks a real camera at its registered IP for `GET /capture` now |
| GET / POST | `/hardware/calibration` | POST `CalibrationRequest` `{person?, room, beacon?}` (start, or move the walker) | `CalibrationState` (`fingerprints[room][scanner room or id] = mean RSSI`) |
| POST | `/hardware/calibration/stop` | | `CalibrationState`; also bus `hardware.calibration` |
| GET | `/hardware/stats` | | `{emitted: {kind: count}, lastAt, devices, online, frames, keyRequired}` |

### Ingest payloads (the contract with `firmware/` and `tools/sim-devices/`)

`t` (ISO time) is optional everywhere; the engine stamps readings with its clock when absent.

- `ble`: `{device, windowMs?, readings: [{beacon, rssi, max?, n?}]}`: one entry per known beacon heard in the window,
  `rssi` = mean dBm (-127..20), `n` adverts. Beacon ids are `<person>-<phone|watch|beacon>` (or `mac:<addr>` for
  unknown devices when the scanner reports them).
- `csi`: `{device, rateHz?, channel?, mac?, rssi?, subcarriers?, dropped?, amplitude: [[...], ...]}`: frames x
  subcarriers amplitude (|H| per LLTF subcarrier, 64 on 20 MHz, null subcarriers are 0); max 500 x 256.
- `thermal`: `{device, w, h, pixels: [...], unit?: "C"}`: row-major, w*h values, max 64 x 64 (AMG8833 is 8 x 8).
- `motion`: `{device, motion: bool}` (PIR level at post time).
- `power`: `{device, watts, voltage?, kwh?}` (mains or plug).

### Bus topics

- `hardware.reading`: `{deviceId, device, kind, deviceKind, room, t, payload, reading, source, simulated}`. `payload` is
  the validated reading without `device`; `reading` is the same plus `t`. `room` is the device's assigned room (null
  until assigned). `source` is `live-hardware` for real devices and `synthetic` for simulators.
- `hardware.device`: `{device, kind, event: "new" | "room", room?}`. `hardware.frame`: `{deviceId, room, frame, source}`.
- `hardware.calibration`: `CalibrationState` when a walk stops.
- WebSocket `hardware`: the full device list on change and every 2 s while rates change.

### Modules

`hardware.ingest` (io), `hardware.camera` (io), `hardware.calibration` (algorithm). First contact of a device, room
assignment, door/button photos and calibration steps are traced.

## Fridge (`homeostat/fridge`)

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| POST | `/fridge/analyze?path=auto\|claude\|gemini\|local` | raw image body (`Content-Type: image/*`), or `FridgeAnalyzeRequest` `{image?: base64 or data URL}`; with no image the latest camera frame is used (409 if none) | `FridgeAnalyzeResponse` |
| GET | `/fridge/status` | | `{llm, claude: {available, reason, model}, gemini: {available, reason, worker}, local: {available, model, missing}, recipes}` |
| GET | `/fridge/card` | | `engine/artifacts/fridge/card.json` |

`FridgeAnalysis`: `path` says who produced it (`claude-cli`, `gemini`, `local-clip`, or `fallback` = nothing available, empty lists),
`ingredients: [{name, confidence, box?: {x, y, w, h} (fractions)}]`, `dishes: [{name, uses, missing, minutes?, steps?,
url?, coverage?}]`, `imageSource` (`upload` | `camera`), `imageUrl` for camera frames, `note` (why a path was skipped),
`model`, `source` (`api` for Claude or Gemini, with the model in `note`, `dataset` for local CLIP + bundled recipes, `synthetic` for `fallback`; the
photo's own origin, `browser` upload or `live-hardware` camera, is on the `sense` trace). `auto` tries the providers in `HOMEOSTAT_LLM` order: Claude through the Claude Code CLI
(`sonnet`, image as a base64 block, 90 s timeout), then Gemini through the Worker (`HOMEOSTAT_WORKER_URL`, default
`http://localhost:8787`; used when `GET /api/health` reports a key), then the local path. `path=claude` or
`path=gemini` force one provider; if it fails the local result comes back with the reason in `note` (503 only when no
local recogniser exists). Identical images
are answered from a 16-entry cache. Modules: `fridge.clip` (model card with measured precision/recall),
`fridge.recipes` (algorithm), `fridge.gemini` (model, `ready` only while the Worker has a key), `llm.claude` (model, shared with the chat parser,
`ready` after the startup probe of the CLI). Bus `fridge.analysis`.

## Energy, forecasting, optimizer, flows (`homeostat/energy`)

Types: `shared/src/engine/energy.ts`. All plans use the cached demo day (Octopus Agile `E-1R-AGILE-24-10-01-C`, London
Carbon Intensity, 2026-12-04, slot starts in UTC = GMT); the twin clock's time of day selects the slot.

| Route | What |
| --- | --- |
| `GET /engine/energy/plan?eco=0..1&heat=gas-boiler\|heat-pump` | `PlanResponse { plan: DayPlan }`. MILP (HiGHS) over 48 half-hours. Plans for eco 0, 0.1 .. 1 and both heat sources are precomputed at startup; other values solve on demand (~0.2-0.7 s). Publishes a `plan` WS message and a `plan` trace when the plan changes. |
| `POST /engine/energy/plan/apply` body `{eco, heatSource?}` | Marks the plan applied: suppresses the twin's baseline washing machine / dishwasher runs and starts them at the planned slot (traces `act`), heating schedule exposed through `engine.service("energy").heating_setpoint(room)`. Returns the applied `DayPlan`. |
| `GET /engine/energy/settings` | `EnergySettings { currency: CurrencyInfo, available }`. `CurrencyInfo { code: "PLN"\|"GBP", symbol, minor, unitPrice, rate, rateDate, base: "GBP", source }`; default from `HOMEOSTAT_CURRENCY` (PLN). The rate is the NBP table A GBP mid rate for the demo day (last fixing on or before it), cached in `engine/artifacts/energy/market/nbp_gbp.json`; refresh with `uv run --project engine python -m homeostat.energy.currency`. |
| `POST /engine/energy/settings` body `{currency: "PLN"\|"GBP"}` | Changes the display currency at runtime, republishes the current `plan` and `flows` WS messages in it and traces the change. The optimizer always solves in GBP; conversion happens at this boundary, so the schedule is identical in both currencies. Every plan, market and flow response carries `currency`; neutral money fields (`savings.cost/baselineCost/plannedCost`, `slots[].price` per kWh, `loads[].baselineCost/plannedCost`, `rates.costPerH`, `rates.price`, `attribution[].costPerH`, `gasPrice`) are in it, in major units; fields suffixed `Gbp` / `P` stay in the tariff's GBP / pence. `headline` and load `reason` strings are written in the display currency. |
| `GET /engine/energy/market` | `MarketResponse`: 48 slots (price p/kWh inc. VAT, regional gCO2/kWh), gas rate, outdoor temperature, national carbon, `forecasts` (Chronos-Bolt p10/p50/p90 vs actual for price, carbon, household demand) and `forecastCard`. |
| `GET /engine/energy/flows` | Current `FlowGraph` (same as the 1 Hz `flows` WS message): electricity grid -> appliances -> rooms -> people, gas -> boiler (or heat pump + ambient) -> radiators -> rooms -> fabric losses, mains -> end uses -> drain with the hot share via the cylinder; `rates` (kW, L/min, GBP/h and display-currency `costPerH`, kg CO2/h) and per-person `attribution` from presence beliefs. Every carrier balances (sources = sinks). |
| `GET /engine/energy/model?heat=` | Thermal model parameters and references, water litres by end use, twin-derived flexible tasks. |
| `POST /engine/energy/market/refresh` | Re-fetches the market cache (needs internet); restart to load it. CLI: `uv run --project engine python -m homeostat.energy.market refresh [--day YYYY-MM-DD]`. |

`DayPlan` extras beyond the base contract: per-slot `baseLoadKw`, demand band `plannedP10Kw/plannedP90Kw`, gas and heat
kW, `outdoorC`; per load `reason`, window, deadline and cost/carbon; per room `baselineKw/plannedKw`, `occupied`,
`minC/maxC`, `reason`; `savings.baselineComfort/plannedComfort`; `solver.binaries/mipGap`; `hotWater`; `inputs`
(data source per input) and `assumptions`.

Modules: `energy.market` (io), `energy.forecast` (model card with held-out MASE/WQL), `energy.thermal` (simulator,
IDEAL-fitted time constants), `energy.optimizer` (algorithm), `energy.flows` (algorithm).

## Wi-Fi CSI (`homeostat/csi`)

Real recordings from a bundled sample library (`engine/artifacts/csi/library.json` + `samples/*.npz`, 51 held-out clips,
5 MB) are spliced into each CSI room's link according to the twin truth and inferred with ONNX Runtime (no torch).
Pure-Python API: `homeostat.csi.runtime.infer(sample_id, room=..., presence_sample=..., step=...) -> CsiWindow`.

### REST

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| GET | `/csi/samples` | | `CsiSamplesResponse`: `samples[]` (`id`, `activity`, `dataset`, `family` ntufi/uthar/wallhack/intel, `model`, `split`, `recording`, `source`), `activities` as `family:activity` |
| POST | `/csi/infer` | `CsiInferRequest` `{sampleId?, room?, activity?}`; `activity` is `walk` or `family:activity` (e.g. `intel:sitting`); empty body = the room's current splice | `CsiInferResponse` `{window}`, also published on WS; 404 for an unknown sample or activity |

### `csi.window` (WS, ~1 Hz for the focused room, else the first occupied CSI room)

`amplitude` is the spliced recording downsampled to at most 64 subcarriers x 120 samples. `inference.model` is
`csi.activity_ntufi`, `csi.activity_uthar`, `csi.presence_wallhack` (empty room) or `csi.breathing` (still person).
`inference.sources` gives a `DataSource` per part: `amplitude`, `activity`, `presence`, `breathing`, `pose`.
`pose` is always `kind: "prior"` (synthetic, "not regressed from CSI") with `frames` (12 keyframes) and `fps`.
`breathing` is present when the spliced clip is a still person (Intel respiratory recordings). `truth` carries the
twin activity, person and `sampleId`.

Twin -> recording: moving -> NTU-Fi walk; posture change -> UT-HAR sit down / lie down / stand up for 6 s; fallen ->
NTU-Fi fall; cooking, tea, snack -> NTU-Fi clean; loading dishwasher -> UT-HAR pick up; personal care -> NTU-Fi circle
(nearest classes); sitting, lying or standing still -> Intel seated-person recording; empty -> Wallhack empty room.

### Bus topics

| Topic | Payload | When |
| --- | --- | --- |
| `csi.hint` | `{room, presenceProb, activity, confidence, person, windowId, model, t}` (`CsiHint` in `csi.ts`); `person` is the twin truth occupant, for display only | every second for every room with a CSI input; consumed by presence fusion |
| `csi.window` | `CsiWindow` | with each WS window |

Trace: `sense` `csi.splicer` on every splice (cause: the twin move trace), `infer` `csi.<model>` when the label or
occupancy flips (cause: the splice). `state.trace_refs["csi:<room>"]` holds the latest infer trace id.

### Modules (held-out metrics from `ml/csi/`)

| id | metrics |
| --- | --- |
| `csi.activity_ntufi` | accuracy 0.9697, macro-F1 0.9692 (264 test recordings) |
| `csi.activity_uthar` | accuracy 0.924, macro-F1 0.8888 (500 test windows) |
| `csi.presence_wallhack` | accuracy 1.0, macro-F1 1.0 (330 test windows) |
| `csi.breathing` | synthetic MAE 1.591 bpm; real sitting-vs-empty confidence AUC 0.5592 |
| `csi.pose_prior` | status `degraded`: synthetic prior (MM-Fi unavailable) |
| `csi.splicer` | simulator |

Hardware mode: the CSI plugin publishes nothing (no twin truth); live ESP32 CSI ingest is not wired to these models.

### Measured accuracy (twin day seed 418, 24 h at 1 s, uk-terrace layout, simulated readings)

From `engine/artifacts/presence/card.json` (weights fitted on seed 101, habits from seeds 200-206). Room accuracy =
share of seconds where the filter MAP equals twin truth (incl. `away`); change-window = the 30 s after each room change.

| Methods | Accuracy | Change-window | Median latency |
| --- | --- | --- | --- |
| ble | 0.796 | 0.798 | 4 s |
| thermal | 0.362 | 0.135 | 1 s (80 % missed) |
| motion | 0.333 | 0.456 | 1.5 s (41 % missed) |
| csi | 0.361 | 0.238 | 0 s (61 % missed) |
| nilm | 0.273 | 0.191 | 0 s (66 % missed) |
| audio | 0.261 | 0.211 | 0 s (61 % missed) |
| ble+motion (best pair) | 0.921 | 0.822 | 4 s |
| ble+motion+csi (best triple) | 0.944 | 0.866 | 2 s |
| all six (default hybrid) | 0.954 | 0.870 | 2 s |

Hybrid weights are fitted so that no method lowers calibration-day accuracy (core subset, then each other method added
at the best non-degrading tempering factor); the card's `bestSubset` / `hybridMethods` and `acc_best_subset` make the
comparison explicit. Heading-to top-1 (next room entered, every second within H s before a change): 10 s 0.866, 30 s
0.835 (graph-uniform chance 0.482 / 0.552; motion model alone 0.427 / 0.504; habits alone 0.866 / 0.846). ETA median
abs error 208 s.

## Replay bundle (`frontend/public/replay/`)

Rebuilt from real engine output by `uv run --project engine python tools/export-replay/export_replay.py` (headless
engine, every plugin real, seeded `demo-day` from 06:30 for 24 h of twin time, eco 0.5 plan applied at the start).
Format: `frontend/src/data/replay-format.ts`; every file is validated against the engine's pydantic models before it
is written. Contents:

| File | Shape | Notes |
| --- | --- | --- |
| `manifest.json` | `ReplayManifest` | `start` 2026-12-04T06:30, `durationS` 86400, `timeline` = 8 three-hour chunks, `rest` map below |
| `snapshot.json` | `HomeState` | state at the start |
| `timeline-00.json` ... `timeline-07.json` | `ReplayFrame[]` | sampled WS messages: `tick` every 300 s, `power.frame` 120 s, `flows` 300 s, `csi.window` 2 h, `intelligence` 1 h, `modules` 3 h; `comfort` changes merged per 180 s (latest decision per room and dimension); every `plan` and `audio.event`; `trace` up to 15 per module per hour (with `causes`) |
| `market.json` | `MarketResponse` | `GET /energy/market` |
| `plan-eco-0.json` ... `plan-eco-10.json` | `PlanResponse` | `GET /energy/plan?eco=0`, `0.1`, ..., `1` |

Extra files, also listed in `manifest.rest` so `ReplayEngineClient.request` answers them without code changes:

| `rest` key | File | Shape |
| --- | --- | --- |
| `POST /csi/infer {"activity":"<walk or family:activity>","room":"<room>"}` | `csi-<room>-<activity>.json` | `CsiInferResponse`, one per CSI room x activity (57) |
| `GET /csi/samples` | `csi-samples.json` | `CsiSamplesResponse` (the activity list used for the lookups) |
| `GET /modules` | `modules.json` | `ModulesResponse` (the module list with cards at the end of the day) |
| `GET /comfort?room=<room>` | `comfort-<room>.json` | `ComfortResponse` with curves and ledger |
| `GET /presence/card`, `/power/card`, `/audio/card`, `/fridge/card` | `presence-card.json`, `power-card.json`, `audio-card.json`, `fridge-card.json` | full model cards |
| `GET /audio/classes`, `/energy/model`, `/twin/scenarios`, `/twin/schedule`, `/home/skills`, `/home/skills/catalog`, `/comfort/preferences` | `audio-classes.json`, `energy-model.json`, `twin-scenarios.json`, `twin-schedule.json`, `home-skills.json`, `home-skills-catalog.json`, `comfort-preferences.json` | the route's response |
