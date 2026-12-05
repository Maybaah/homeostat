# Homeostat engine API

Base: `http://localhost:8000/engine` (through Vite: `/engine`). JSON is camelCase. Types live in
`shared/src/engine/*.ts`; the pydantic mirrors are `engine/homeostat/models/*.py`. Errors: `{ "detail": "..." }`
with 404 (unknown id), 400 (bad value) or 422 (body does not match the type).

Area owners add their routes here. Routes marked *(stub)* are served by `engine/homeostat/stubs/` until the real
area plugin exists; the real plugin keeps the same path and types.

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

## Other areas (owners finalize)

| Method | Path | Body | Response |
| --- | --- | --- | --- |
| GET | `/presence/beliefs` *(stub)* | | `BeliefsResponse` |
| GET / PATCH | `/presence/methods` *(stub)* | `PatchMethodsRequest` | `MethodsResponse` |
| GET | `/comfort` *(stub)* | | `ComfortResponse` |
| POST | `/feedback` *(stub)* | `FeedbackRequest` | `FeedbackResponse` |
| GET | `/csi/samples` *(stub)* | | `CsiSamplesResponse` |
| POST | `/csi/infer` *(stub)* | `CsiInferRequest` | `CsiInferResponse` |
| GET | `/power/history`, `/power/card` | | see Power and NILM below |
| GET | `/energy/plan?eco=0..1` *(stub)* | | `PlanResponse` |
| POST | `/energy/plan/apply` *(stub)* | `PlanApplyRequest` | `PlanResponse` |
| GET | `/energy/market` *(stub)* | | `MarketResponse` |
| GET | `/audio/classes`, `/audio/card`, `/audio/twin-clips` | | see Audio below |
| POST | `/audio/event` | `AudioEventRequest` (+ `device`, `classId`) | `AudioEventResponse`, see Audio below |
| GET | `/hardware/devices` *(stub)* | | `HardwareDevicesResponse` |
| POST | `/hardware/register` *(stub)* | `RegisterDeviceRequest` | `RegisterDeviceResponse` |
| POST | `/hardware/ingest/{ble,csi,thermal,motion,power}` *(stub)* | `BleIngest` / `CsiIngest` / `ThermalIngest` / `MotionIngest` / `PowerIngest` | `IngestResponse` |
| POST | `/hardware/camera/frame?device=` *(stub)* | raw JPEG body | `CameraLatestResponse` |
| GET | `/hardware/camera/latest` *(stub)* | | `CameraLatestResponse` (`frame.url` serves the bytes) |
| POST | `/fridge/analyze` *(stub)* | `FridgeAnalyzeRequest` | `FridgeAnalyzeResponse` |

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
  "confidence": 0.97, "t": "2025-11-18T07:02:36", "trace_id": "..." }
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
runtime mode's `maeWOnline`, `f1Online`, `saeOnline`, `lagS`), `nilm.splicer` (simulator), `nilm.detector` (algorithm).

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
- `GET /engine/audio/classes`: `AudioClassesResponse`; ids `running_water, dripping, kettle, door_slam, impact,
  washing_machine, washing_done, fridge_hum, glass_break, smoke_alarm, speech, other, fridge_anomaly` with
  `homeEvent` and `severity` (`alert`: leak, fall, glass, smoke; `warning`: drip, fridge_anomaly; else `info`).
- `GET /engine/audio/card`: full model card (`engine/artifacts/audio/card.json`): per-class held-out precision, recall,
  F1, clip-level confusion matrix, temporal/hysteresis evaluation, 5-shot evaluation, experimental fridge anomaly.
- `GET /engine/audio/twin-clips`: which dataset clip each twin sound replays and what the model said on it.

### Bus topic `audio.event` and WebSocket `audio.event`

Payload `AudioEvent { id, t, room, label, confidence, origin: "browser" | "twin", homeEvent: { kind, severity, message },
topk?, fewShot?, source }`. `label` is the class id (or the taught name), `homeEvent.message` reads e.g.
`WATER LEAK · kitchen · 0.94` or `impact / possible fall · hall · 0.81`. Every event has an `infer` trace from module
`audio.home-head`; twin events link `causes` to the twin's `sound` trace and carry `data.clip`, `data.truth`, `data.hit`.

Twin sounds (`twin.sound`) replay the genuine output of the exported pipeline on a held-out dataset clip
(`source.kind = "dataset"`, rotating through 8 random clips per class, misses included). When the model heard nothing
above threshold on that clip, only a trace is written and no `audio.event` is emitted.

### Modules

`audio.home-head` (model, card with held-out `clipAccuracy`, `clipMacroF1`, `patchMacroF1`, `f1.<class>`, temporal and
few-shot metrics) and `audio.twin-replay` (simulator).
