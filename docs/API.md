# Engine API

All routes are under `/engine`; JSON is camelCase. Each area owner documents its own section.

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
