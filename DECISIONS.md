# Decisions

Taken during the unattended overnight run of 2026-12-05. One line each, with the reason. Area-level decisions made by build agents are in `docs/decisions/`.

## Coordinator

- "Clone the updated repo" was done as `git pull --ff-only` in the existing checkout (11 new commits): the working tree was clean and the remote is the same repository.
- All work is on the local branch `overnight/homeostat`, nothing is pushed: the task forbids pushing to `main`, and the repository is public so pushing any branch would publish the work.
- Product working name is "Homeostat": homeostasis + thermostat, and Ashby's 1948 self-balancing machine gives the pitch a story. The repository itself is not renamed.
- The three brainstorm ideas are merged into one product instead of three demos: graph home = the model of the house, "no new sensors" = how it perceives, "home that hears" = one of the senses, metabolism = what it optimizes.
- A Python engine (`engine/`, FastAPI + WebSocket) is added next to the Cloudflare Worker: Wi-Fi CSI, NILM, forecasting and MILP need Python and a stateful process; the Worker keeps the Gemini routes.
- The page must work without a Gemini key: no `backend/.dev.vars` exists on this machine, so chat parsing and fridge recognition have local fallbacks and Gemini is an upgrade.
- Audio inference runs in the browser: raw audio never leaves the tab, which is the privacy argument, and it works on any laptop.
- Training code lives in `ml/<area>/` and exports small ONNX/JSON artifacts to `engine/artifacts/`: keeps the runtime light and lets three training jobs run in parallel.
- Small trained artifacts are committed (git-ignore exception for `engine/artifacts/`): teammates can run the demo without retraining.
- Every displayed signal carries a data-source badge (dataset, synthetic, live hardware, browser, API, cache): a jury can tell real recordings from fallbacks, and nothing synthetic is passed off as real.
- A bundled replay is loaded when the engine is unreachable: insurance on stage, and it keeps the deployed site useful.
- Frontend stack: Tailwind v4 + shadcn/ui on the existing React 19 + Vite app, d3 for the custom visuals: requested, and it avoids a rewrite.
- Agents share one working tree with disjoint path ownership and path-scoped commits instead of worktrees: datasets, virtualenvs and node_modules are shared, and there is nothing to merge at 6 am.
- Models: Opus 5.5 (high) for engine, ML, optimizer and hardware agents; Fable 5.2 (high) for the visualization; Sonnet for the reference-repo survey.
- Screenshots for visual review are taken with headless Playwright instead of the in-app browser pane: the pane was 284 px wide, too small to judge a 1440x900 layout.
- After the usage limit stopped every agent at about 02:45 (reset 05:40), the ten unfinished agents were resumed from their saved context with a "wrap up, minimum spend" instruction instead of being restarted: their context was already paid for and the working tree held their uncommitted work.
- The shell agent and the hardware agent were not resumed: their deliverables were committed; the remaining verification is left to the integration pass.
- The Gemini paths were verified against the team's deployed Worker (hackathon.maybaah.com) with bundled test photos and invented phrases, at most 30 requests: no local key exists and mocks had hidden two real failures.
- Claude through the headless Claude Code CLI is the default LLM provider in the engine, Gemini through the Worker second, local third: requested by the user on the morning of 2026-12-05; the CLI needs no API key but only works on a machine where it is logged in.
- Extra sound sources are phones running the /node page with multi-microphone fusion; a native Apple Watch app is a design note only: requested by the user on the morning of 2026-12-05, and watchOS cannot be built on this Windows machine.
- Money is shown in Polish złoty by default, converted from the real UK Agile prices at the National Bank of Poland mid rate for the demo day; the optimizer still works in the tariff's own currency: requested by the user on 2026-12-05, and it keeps the price data real instead of inventing a Polish tariff.
- The display currency is added as neutral fields (`cost`, `price`, `costPerH`, ... plus a `currency` object) next to the existing `...Gbp` / `...P` fields, which keep the tariff's own GBP and pence: a field named `costGbp` holding złoty would lie, and the additive change keeps older replays readable. Unit prices are shown in zł/kWh with two decimals (as on Polish bills), amounts as "2,95 zł"; in GBP mode the old p/kWh and £ formats stay.

## By area

### Foundation

- WS messages carry one named payload field and `modules` and `intelligence` messages were added: uniform shape for pydantic and TS narrowing, and the Processes view and the skills ladder need live updates without a full snapshot.
- LoadProfileGenerator was not run, the twin uses an own activity-chain simulator labelled `synthetic`: pylpg drives the LPG Windows executable, which would mean executing downloaded code (SPEC 5 forbids it). A second pass looked for published LPG output to import instead and found none usable (household totals or unlicensed, no per-person actions); see `docs/blockers/foundation.md`.
- Seven rooms and three housemates, Ava and Cleo share the bedroom and Ben sleeps in the study: the spec fixes 7 rooms but three housemates.
- Twin physics (room temperature RC, daylight lux, humidity, noise, room power) is a simple labelled model feeding `synthetic` "twin sensor" inputs: energy may replace the thermal part later through a service.
- Twin sounds are emitted only for kettle boil, door slams, washing done, leaks and falls: normal tap use emits water flow but no "running water" sound, so the leak alert is not triggered by every tap.
- Skills require their method to be enabled (`PATCH /presence/methods`): switching a method off visibly removes skills and lowers Room IQ.
- Room IQ = 100 x (unlocked weight / total weight) x (0.6 + 0.4 x calibration), calibration = 1 - exp(-observations/400): observations grow only in rooms with a sensing input.
- Without the heat_occupied skill a radiator runs a plain timer (06:30-08:30, 17:00-22:30): a dumb room still behaves like a normal house, and a bare room with no outputs does nothing.
- Manual output changes (`PATCH /home/outputs/{id}`) switch the output to `mode: "manual"`: automation skips it until mode is set back to `auto`.
- Default preset at startup is `uk-terrace` (`HOMEOSTAT_PRESET`): the demo is alive on first load.
- `npm run dev` runs concurrently without `-k`: the page must work with only engine + Vite, so a Worker that exits (no Gemini key) must not take the engine and Vite down.
- Root `pytest.ini` sets `testpaths = engine/tests` and skips `data/`: `uv run --project engine pytest` runs from the repo root, where pytest would otherwise collect test files inside downloaded datasets (executing downloaded code).

### Presence

- State space is rooms + `away`, and `away` connects only to entry rooms (kind `hall`): matches the twin, which routes every exit through the hall.
- Fusion is a batch of per-person HMM forward filters, one per method configuration (hybrid + each single): per-method posteriors are real filters with the same motion model, not raw likelihoods.
- Each method's likelihood is tempered by a weight fitted on a separate calibration day: "measured reliability" without hand tuning, with objective 0.5 room accuracy + 0.5 accuracy in the 30 s after each room change (a full-day log score drove every weight to the grid floor 0.05 and made the filter sluggish).
- Anonymous evidence (thermal count, PIR, CSI, hints) is a per-room likelihood over occupant count with soft data association between people: exact under independence, O(P^2 R).
- BLE likelihood uses log-distance path loss (n = 2.2, 5 dB per wall, 14 dB per floor) with a 5 % "device not with the person" mixture: a phone left behind cannot dominate.
- Hardware mode replaces the path-loss table with per-room fingerprints from `POST /presence/calibrate`: a real house differs from the model.
- The simulator is deliberately imperfect and labelled synthetic (body shadowing, fading, pocket offsets, wall offsets, 15 % missed adverts, phones left behind at 0.25 / h, thermal NETD 0.25 C, hot appliances as false blobs, PIR false triggers 0.0015 /s): the model is systematically wrong as in a real house.
- CSI evidence in twin mode: a real `csi.window`/`csi.hint` for a room wins for 10 s, other rooms use the CsiSim stand-in, and `observations.csi[room].synthetic` says which: the CSI stub only publishes windows for the focused room.
- Activity in `PresenceBelief.activity` only comes from a real CSI model output, never from the simulator: the simulator's activity is twin truth.
- NILM hints come from the real `nilm.appliance` topic and audio hints from `audio.event`, and in the offline evaluation both are simulated from twin events (88 % / 80 % detection, plus one false audio event per 1.5 h): the evaluation does not run those plugins.
- Heading-to = next adjacent room from hierarchical Dirichlet counts times the filter's 10 s look-ahead, with habits shipped from 7 twin days (seeds 200-206) and learned online in both modes: the plugin loads shipped habits only in twin mode.
- Evaluation runs on the real twin schedule with the `uk-terrace` layout: calibration day seed 101, habits seeds 200-206, test day seed 418, 24 h at 1 s; the shipped card is the completed seeded run, and the full fused hybrid underperformed the best 2-3 method hybrids, so the gap is recorded in blockers instead of tuned away.

### Comfort

- Data: ASHRAE Global Thermal Comfort Database II v2.1.0 from CBE's GitHub distribution, using the 89,696 rows with air temperature, clo, met, RH and thermal sensation.
- Split by building (GroupShuffleSplit, 80/20, seed 0): subjects are nested in buildings, so no subject or building is in both sets, and held-out rows are scored as unknown people with latent z = 0.
- Person latent (d = 6) with L2 and latent dropout 0.3: makes z = 0 the population mean, which is where a new person starts.
- Deployed architecture is PMV-structured, not a free MLP: a free MLP learns that more clothing means feeling colder (reverse causation in field data), so clothing and metabolic rate enter only through Fanger PMV (ISO 7730) and the hoodie shift has the physical sign.
- Accuracy over a tuned clothing effect: with air temperature in the context sensation MAE is 0.834 and the clothing shift is smaller, so the smaller, data-driven effect is reported instead of tuned up by hand.
- Final held-out numbers (buildings, z = 0): deployed sensation MAE 0.837, preference accuracy 0.597; HistGradientBoosting 0.824 / 0.582; free MLP 0.823 / 0.599 (clothing shift +0.1 C, wrong sign); constant 0.851; deployed hoodie shift -0.75 C for +0.5 clo; the deployed model is kept for the physical direction, an invertible smooth ideal and a numpy-gradient latent.
- Personalisation is evaluated, not assumed: with 5 votes MAE goes 0.796 -> 0.783 (time order) and 0.799 -> 0.750 (random order), and with 20 time-ordered votes the latent does not help (0.777 -> 0.787) because later votes drift from early ones.
- Runtime is numpy only: the artifact is JSON weights (`thermal_model.json`) with 16 torch golden rows checked by the engine test.
- Twin housemates' latents are solved from the stated preferences (`tempC`: Ava 19, Ben 21, Cleo 22), and people created through the API start at z = 0.
- Light and volume are labelled `synthetic` "learned from interaction": no public dataset of personal light/volume preference exists.
- Light and volume are published in % of the output range (100% light ~ 350 lx, volume 0-100% ~ 30-80 dB): the foundation's automation drives outputs with `target / 100`.
- Conflict is the exact minimax of weighted |x - ideal| / tolerance, clipped to 16-26 C or 0-100%, with a fairness ledger (decay x0.9 per record, weight clipped 0.5-2): the last loser gets more weight next time.
- Only `/feedback` teaches preferences, and feedback learning is one-sided and bounded (at most `magnitude` C change of the ideal per message): one message cannot swing it and repeated identical messages converge; automation writes and manual overrides are not used as evidence.
- Feedback parser uses Worker `POST /api/json` (Gemini) only if `GET /api/health` reports a key, otherwise the deterministic English parser, skipping the Worker for 60 s after any failure: a missing Worker never slows chat.
- Preferences and ledger live in memory and `POST /comfort/reset` restores the initial vectors: demo repeatability.

### CSI

- Activity models trained on NTU-Fi HAR and UT-HAR (SenseFi folder), with NTU-Fi Human-ID (2.8 GB) skipped: official benchmark distribution, and the skipped set is not needed for any deliverable.
- NTU-Fi uses the official SenseFi split (15 % of train recordings for validation) and UT-HAR the official split, which may share recordings across splits: neither distribution has subject IDs, so a by-subject split is impossible (stated in the card).
- UT-HAR is a second activity model: its classes (lie down, sit down, stand up, pick up) cover home postures that NTU-Fi lacks.
- Model is per-sample normalisation inside the ONNX graph, 3x strided Conv1d + GRU + linear, and the runtime feeds raw amplitude.
- Presence is trained on Wallhack1.8k (Zenodo 13950918, CC BY 4.0, ESP32-S3, real "no presence" recordings): no NTU-Fi/UT-HAR recording is an empty room.
- Breathing uses the Intel Wi-Fi CSI Respiratory Sensing Dataset (Zenodo 20122379, CC BY 4.0): the bpm error figure comes from a modelled chest-motion signal added to the real empty-room recording and is labelled synthetic, because the dataset has no reference respiration rate.
- Runtime splicing gives every CSI room's link a real held-out clip chosen from the twin truth, using the nearest available class where a home equivalent is missing: the splice trace says so.
- Presence for a moving person is measured on a Wallhack ESP32 clip of the same state, and `sources.presence` says which clip was used: no dataset has both rich activities and empty rooms on one link.
- Still persons: presence = max(motion presence model, breathing confidence), but the Wallhack model does not transfer to the Intel link (all Intel windows ~0.03) and breathing confidence is weak on real data (AUC 0.56), so a still person is often reported as empty and shown as is.
- Pose = synthetic per-activity prior with 12 keyframes (`csi.pose_prior`, status degraded): MM-Fi was blocked.
- Library clips are a seeded random draw from each test split, not filtered by correctness: 34 of 39 activity clips are classified correctly, so the UI will sometimes be wrong.
- In hardware mode the plugin publishes nothing: wiring live ESP32 CSI ingest to the presence model is left out.

### NILM

- UK-DALE and REFIT official sources were unreachable after 3 attempts each (bot checks are not bypassed), so real UK-DALE readings come from the Hugging Face mirror `nz00shuuuu/uk-dale-haystack` (CC BY 4.0) plus `SohamKarandikar-eaton/uk-dale-disaggregated-2017` for the house 1 kettle: they are converted 1:1 from the official `ukdale.h5`.
- Split: train on UK-DALE houses 1 and 5, test on house 2 (never seen): the classic seq2point cross-house protocol.
- Dense layer is 128 instead of the paper's 1024: the 1024 head is 123 MB fp32 per appliance, over the 25 MB artifact limit, and 128 gives 15.5 MB fp32 with no quantisation, so the committed ONNX is the evaluated model.
- Normalisation and on-thresholds follow the seq2point reference code and are baked into the ONNX graph (input raw watts, output watts).
- seq2point estimates the window midpoint, 30 min after the fact: mirroring the past about the newest reading works (kettle F1 0.79 at zero lag, 0.83 at 30 s lag) and holding the last reading fails (kettle F1 0.09), so the runtime default is mirror with 5-sample (30 s twin) lag (`HOMEOSTAT_NILM_LAG`).
- `power.frame` cadence is one frame per 6 s twin sample, at most one per engine tick: matches UK-DALE's resolution and avoids repeated values or flooding the socket at high speed.
- Activation library and base load come from house 2, the held-out house: the live demo never replays data the models were trained on.
- Washing machine and dishwasher activations play to the end of the real cycle even if the twin switches them off earlier: a programme runs to completion.
- Twin appliances outside the five-appliance library are constant nominal-watt rectangles labelled synthetic and are not disaggregated.
- Detection events are published on `nilm.appliance`: presence can use them instead of deriving hints from `twin.appliance` truth.
- Runtime detector threshold per appliance (`detectW`) is chosen to maximise F1 on the validation part of houses 1/5, with house 2 only used to report the result: no tuning on the test house.
- Retrains were kept by the lower validation MSE on houses 1/5 (microwave on-frac 0, washing machine on-frac 0.2), with the rule fixed before looking at house 2: smoke test on 2026-12-05 05:50 passed (kettle truth 3986 W, estimate up to 3100 W, "Kettle on" detected).

### Energy

- Demo day is 2026-12-04 (Friday) with 28 context days from 2026-11-06, and the plan maps by time of day: recent real prices were asked for.
- Prices are Octopus Agile AGILE-24-10-01, region C (London), `value_inc_vat`; gas is Octopus Flexible VAR-22-11-01 region C (8.15 p/kWh) at 182.9 g/kWh carbon (UK Government 2024 factors); carbon signal is the regional London series (forecast values); outdoor temperature is from the Open-Meteo ERA5 archive for London.
- IDEAL was used within budget by HTTP range reads of the 10 GB / 16 GB zips (8.8 min, 329 MB + 233 MB): no full download needed.
- Room thermal grounding: free-cooling time constants fitted on 56 rooms in 8 IDEAL houses (medians 34-58 h by room type), while heat loss, radiator size, couplings and capacities are labelled assumptions with references.
- Two nodes per room (air + structure, ISO 13790 coupling): a single node with the IDEAL slow time constant needed 9 h to warm a room 4 K, which is not how radiators feel.
- Household demand history is IDEAL home 65 (real meter, Edinburgh), its 2017-12-01 (a Friday) weekday-aligned to the demo day and labelled as such: UK-DALE/REFIT were not in data/raw when needed.
- Forecasts use Chronos-Bolt small, zero-shot, CPU, precomputed and cached by `ml/forecast/run_forecasts.py`: importing torch + chronos takes ~20 s on this CPU (> 10 s limit), so live forecasting was rejected.
- Chronos beats the previous-day naive baseline on all three series, but for price the weekly naive is slightly better (MASE 1.36 vs 1.42): reported as is.
- Plan uses the actual published Agile prices and the Chronos p50 demand as the non-shiftable base load: prices are known day-ahead, and the IDEAL base load contains that home's own appliances, a small double count.
- Baseline = family without Homeostat (twin appliance times, one fixed heating timer 06:30-22:30 at each room's comfort minimum, hot-water timer 05:00-07:00 and 16:00-18:00): savings are measured against it.
- Objective is normalised by baseline cost and carbon so the eco slider is dimensionless, with comfort penalty 0.01 per K-hour below band in an occupied room (near hard); room heating is continuous and end-of-day stored heat must be at least the baseline's: keeps the MILP small and savings are not borrowed from tomorrow.
- Plans for 11 eco positions x 2 heat sources are precomputed in a background thread at startup, MILP time limit 8 s: a loaded machine returns the optimum late rather than nothing.
- The applied plan moves twin appliances through `twin.suppressed` and `twin.trigger(...)` at the planned slot, and the energy plugin does not write heating outputs itself: it avoids fighting the automation every tick.

### Audio

- Runtime is ONNX Runtime Web (wasm build) instead of TF.js: one runtime for YAMNet, the head and the GRU, and the same ONNX files run in Python for training, twin replay and tests.
- YAMNet is ported to PyTorch from Google's `yamnet.h5` and verified against the official TF.js model (min embedding cosine 1.000000, max score difference < 1e-5 on 3 ESC-50 clips).
- All model files are < 25 MB and committed (YAMNet 15 MB), and the ORT wasm binary (14.8 MB) is self-hosted in `frontend/public/models/audio/ort/` with `numThreads = 1`: nothing is fetched from a CDN at demo time and the page is not cross-origin isolated.
- Training data: FSD50K subset (about 2400 clips, about 1.8 GB) pulled by HTTP range reads from the 30 GB zip at 120 requests/min, plus ESC-50, with classes lacking an FSD50K label filled from Freesound uploader tags: Zenodo rate-limits to 133 requests/min and the card says which classes are tag-labelled.
- DESED and SINS were not downloaded: FSD50K + ESC-50 cover every class.
- `smoke_alarm` is a generic beeping-alarm proxy and `washing_done` is "appliance beep" and cannot tell which appliance beeped: both labels say so in the UI text.
- Class ids match the engine stub ids: the UI and the twin need no mapping.
- Temporal part is a streaming GRU with per-class thresholds (precision >= 0.7 preferred) and hysteresis; a window is dropped when the AudioSet "Speech" score or the head's speech probability is >= 0.5: speech is never embedded or detected.
- Few-shot prototypes (mean embedding, cosine detection) persist in IndexedDB, with the threshold picked on an ESC-50 fold-5 5-shot evaluation.
- Fridge anomaly is experimental (deviation from a baseline fridge profile or `calibrateFridge()`): there is no failing-fridge recording, so only a proxy AUROC (fridge vs other appliance clips) is reported.
- Microphone capture disables echo cancellation, noise suppression and AGC: they remove water and hum sounds.
- The library never calls the network for events: the caller posts `{label, confidence, room?, topk, fewShot}` to `POST /engine/audio/event`.
- Twin sounds replay the stored output of the exported pipeline on randomly drawn held-out clips, including misses, and demo clips are FSD50K eval clips the pipeline labels correctly: the twin shows real model behaviour and the stage button gets a happy path (stated in the manifest and LICENSES file).
- Measured in Chromium: onnxruntime-web 1.31.1 loads the self-hosted wasm, YAMNet session 1.0 s, about 28 ms per 0.96 s window single-threaded.

### Hardware and fridge

- Firmware targets PlatformIO `espressif32@6.13.0` (Arduino-ESP32 2.0.17, IDF 4.4), pinned: the 7.x+ platforms ship the Arduino 3.x core whose camera/BLE/Wi-Fi APIs changed.
- `secrets.h` is optional at build time and `firmware/.gitignore` keeps the real file out of git: the projects compile in CI and on a fresh clone.
- CSI node uses Arduino, with CSI traffic from ~50 ICMP pings/s to the router and only frames from the AP's BSSID kept: one toolchain for all three boards and no second ESP32 as a transmitter.
- CSI posts amplitudes only (LLTF, 64 subcarriers, uint8), not phase: raw ESP32 phase is dominated by CFO/SFO offsets and every engine consumer works on amplitude.
- BLE scanner uses NimBLE-Arduino 1.4.3, and beacons are reported by a configured name `<person>-<item>` with unknown devices never reported unless `REPORT_UNKNOWN` is set: about half the flash/RAM and better Wi-Fi coexistence, and privacy.
- ESP32-CAM door detection uses JPEG size as a brightness proxy (a tunable heuristic) and the sketch disables the brownout detector: no extra pins needed, and a proper supply is the real fix.
- Simulated devices register with `simulated: true` and get a `synthetic` DataSource, real devices get `live-hardware`: honesty rule.
- A shared secret guards only device-facing POST routes: UI routes stay open because the browser reaches the engine through the Vite proxy without the key.
- Device registry persists to `data/hardware/devices.json` (override `HOMEOSTAT_HARDWARE_STATE`): room assignments survive engine restarts.
- Fridge local path is zero-shot CLIP ViT-B/32 (int8 ONNX, no torch in the engine), chosen by leave-one-image-out F1 on 10 hand-labelled photos (B/32 0.449, B/16 0.442 at ~3x latency, L/14 int8 0.196); vocabulary is 141 foods and threshold 0.4.
- Gemini fridge path goes through the Worker `POST /api/json` when `GET /api/health` reports a key, otherwise local CLIP with a `note` explaining why, and with neither the endpoint answers `path: "fallback"` with empty lists: it never invents ingredients.
- Recipe set is Public Domain Recipes (Unlicense, 425 recipes with steps) ranked by share of fridge ingredients seen: RecipeNLG / Food.com / Recipe1M are not openly licensed and TheMealDB terms are unclear.
- Fridge simulator photos came from Flickr via the Openverse API (CC BY / BY-SA / CC0): the Wikimedia Commons API returned 403.

### Integration

- The demo date is one source of truth, `DEMO_DAY = "2026-12-04"` in `engine/homeostat/core/demo.py` (still overridable by `HOMEOSTAT_DAY`): the twin clock defaulted to 2025-11-18 while the energy cache is for 2026-12-04, which is a Friday and still a weekday for the twin's seeded schedule.
- Agile unit rates (31.7-95.2 p/kWh on the demo day) were checked and nothing changed: the cached response is `AGILE-24-10-01` region C with `value_exc_vat == value_inc_vat` for all 1392 rows, a live re-fetch gave identical values, and over the 28-day context the range is 23.7-95.2 p/kWh (mean 39.2) with a 16:00-19:00 peak near 90 p/kWh.
- The applied energy plan drives the home: an unoccupied room follows the plan's half-hour on/off and target, an occupied room with `heat_occupied` keeps the comfort decision (comfort wins when someone is there), and pre-heating wins when someone heads to an empty room with a higher comfort target.
- A scenario jump, seek, twin reset or mode switch emits `twin.jump` / `twin.reset` / `mode.changed` and presence restarts every filter from a flat prior: only evidence after the jump decides the room, and the filter is never told where the person is.
- The presence transition matrix mixes in a teleport mass of `1 - exp(-dt / 600 s)` (about 1.7e-3 per second) instead of a fixed 1e-6: strong contradicting evidence recovers within seconds even without a reset.
- Presence default is the best configuration, fitted non-degrading on the calibration day (seed 101) with the test day untouched: the jointly fitted weights over-trusted thermal and nilm (2.25) and bought change-window accuracy with stationary errors.
- Re-run result with the teleport model: default hybrid (all six) 0.954 room accuracy, best subset ble+motion+csi 0.944, best pair ble+motion 0.921, ble alone 0.796; before/after numbers are not strictly comparable (ble 0.881 -> 0.796) because the teleport mass changes every row.
- Pytest uses `--import-mode=importlib` in both `pytest.ini` and `engine/pyproject.toml`: several areas ship a `tests/<area>/test_plugin.py` and the basenames collide.
- Presence's unused `CsiHint` export was renamed `PresenceCsiHint` and the csi one is canonical: the duplicate broke `tsc` for shared, backend and frontend.

### Frontend shell

- Template pages (Chat, Devices, JSON) and the `xlsx` dependency were removed: nothing in Homeostat uses them.
- Routing with `react-router` (seven views plus the hidden `/kit`): a tour step or a teammate can link to a view.
- Design direction "Data terminal" (dark) adapted for the projector: type raised from 13px body to 17px, a 2px ink selection line, and a labelled icon rail: a jury must read the seven views from 5 metres, and the chrome has no hue so colour always means data.
- Typeface is Atkinson Hyperlegible Next with Atkinson Hyperlegible Mono for figures, self-hosted: drawn for legibility at distance, and live figures do not jitter.
- Root font size scales with the viewport and all sizes are in rem: one layout holds at 1280x720, 1440x900 and 1920x1080.
- Person colours are fixed by id (ava, ben, cleo) with `Person.color` as fallback, and source badges are neutral coded by icon, word and border with only `synthetic` dashed and hatched: the validated palette must not depend on the engine and more hues would make colour meaningless.
- The client is chosen once at load (`/engine/health` within 1.5 s means live, otherwise replay), probed every 10 s in replay and switched to live when the engine appears; `?source=live|replay` overrides both: a demo that starts before the engine should recover without a reload.
- Replay format is defined by the frontend in `frontend/src/data/replay-format.ts`, and the bundled fixture is hand-made, labelled synthetic and 2 minutes long (about 2 MB): `tools/export-replay` did not exist yet.
- The replay client loops at the end of the recording and history buffers are cleared when twin time jumps backwards: an unattended demo keeps moving and plots never draw a line back through time.
- History buffers are bounded (400 trace, 360 ticks, 900 power frames, 120 audio, 24 CSI windows per room): the page must run for hours on a projector.
- On a live connection the trace is backfilled from `GET /trace?limit=200`: the ticker and the Processes view should not start empty after a reload.
- The day scrubber covers the twin day in live mode and the recording's own range in replay: seeking outside a recording would do nothing.

### Frontend Home and People

- The Home graph layout is precomputed with d3-force, deterministic and close to the plan: the morph reads as the same house, and each room is one `rect` interpolated by one number `t` so it is reversible mid-way.
- Belief is a filled disc and twin truth a dashed hollow ring shown only where it differs from the belief; with no presence sensing every belief is `unknown` and the discs sit in a "Not located" tray.
- Heading-to arrows are shown at probability 0.5 or more and an ETA of 15 minutes or less: longer ETAs were noise during a 2.5 hour TV evening.
- Dragging a person calls `POST /twin/move` and a drop on "Out of the house" sends `away`; dropping on "Not located" does nothing.
- Anatomy links come from `GET /home/skills/catalog`, and each add menu says what the candidate would unlock, with the next useful add button filled: this makes the Bare story self-guiding.
- "Why is it like this?" takes the newest `reasonTraceId` among the room's outputs and asks `GET /trace/{id}/chain`, drawing the last four steps cause to action and falling back to the local trace buffer.
- New rooms start bare and are placed to the right of the neighbour's floor, and `Remove room` asks once in a popover.
- The People compromise chart draws each person's curve from `perPerson` (`weight * |x - ideal| / tolerance`): identical values to the sampled `curves`, and the ideal and target can glide for 480 ms.
- The view polls `GET /comfort` every 2 s because `curves`, `ledger` and `measured` are not in the `comfort` WebSocket message, and falls back to the store's plain decisions in replay: the ledger says it needs the live engine.
- `Hoodie day` and `Light conflict` call `POST /twin/control` and switch the stage to the living room and the matching dimension: beat 3 is one click.
- After feedback the old curve stays as a thin dashed ghost for 12 s, and the parser tag says "the local parser" or "Gemini" from `intent.parser`, with the API badge shown only when Gemini really answered.
- Gaps: in replay every write is disabled with the reason shown, light and volume feedback does not move the latent vector glyph (per-context offsets), and manual output switching is not offered because `PATCH /home/outputs` would stop the automation the view demonstrates.

### Frontend Senses and Hears

- The three Senses lanes share one column grid (Raw signal, Model, Inference, What it means): the lanes read as a table of pipelines.
- The CSI heatmap draws whole inference windows as blocks, each scaled to its own min and max: twin windows are spliced recordings, so a continuous signal would be false, and the contract does not normalise amplitude.
- The Wi-Fi lane follows the selected person's believed room when that room has a CSI link, and a manual room choice holds until the person moves.
- Pose is drawn hatched with a dashed edge and its own synthetic badge whenever `pose.kind` is `prior`, and the breathing row appears only when the engine sends `inference.breathing`.
- Power lane lists at most four appliances and plots one at a time (estimate solid, twin truth dashed): more do not fit a lane at 1440x900.
- "Kettle on, so someone is in the kitchen" is shown only for appliances the presence plugin treats as person-implying: the fridge says nobody is needed.
- Sound lane on a twin sound draws the log-mel of a bundled FSD50K clip of the same class labelled "Example clip": the twin sends events, not audio, and with the microphone on it shows the live microphone.
- The fusion panel is a matrix (Fused plus six methods by rooms plus Out), and its accuracy table is read at runtime from `GET /engine/presence/card`: nothing is hard-coded.
- Triggers in the view header: Kettle (180 s, kitchen), Tap (60 s, kitchen), Door slam (hall), Fall (selected person).
- One audio session serves both views, so the microphone keeps running when the jury moves between Hears and Senses.
- Detections are posted as `{label, classId, confidence, room, fewShot}` only and the AudioSet top-k stays on the page: the privacy statement ("a label and a confidence, nothing else") is literally true.
- The laptop's room defaults to the kitchen (the spec's leak beat) and is remembered in localStorage.
- Sample buttons cycle through clips picked among those the model gets right, and the panel states this and shows the measured clip macro-F1: honest happy path.
- Teach-a-sound records five 3 s clips from the running microphone, then calls `teach()`, and the button is disabled with a reason when the microphone is off.

### Frontend Metabolism and Hardware

- Eco slider has 11 stops (0, 0.1 .. 1) matching the plans the engine precomputes and the 11 plans bundled in the replay: every stop answers in well under the 480 ms glide.
- The view asks the engine for its own plan (`GET /energy/plan?eco=&heat=`) instead of following the pushed `plan` message: another client moving its slider must not move this one.
- Heat-pump delta next to the toggle is fetched once per eco value, 0.9 s after the slider rests, and cached.
- Price and carbon plots do not start at zero (range printed at the right edge) and demand starts at zero: the point is where the cheap and clean windows are.
- Each flexible load is drawn on the price and carbon plots as a dashed usual slot and a filled planned slot: the reason for the move can be read off the curve.
- Sankey uses d3-sankey with fixed columns and node order on one canvas with eased positions, and radiator nodes are folded into boiler-to-room links: 1 Hz updates glide instead of jumping.
- Water is in L/min and energy in kW, so water bands are drawn at 0.35 kW of thickness per L/min and the panel shows both keys (1 kW, 5 L/min).
- A newly switched-on appliance is outlined and labelled "<name> on" for 8 s once it carries at least 0.25 kW: smaller NILM flickers appear without the callout.
- People end the Sankey as person chips when the engine links a room to a person, with the engine's per-person `attribution` shown as a "Used by" row.
- Time is read from the hour and minute in the engine's time string, not through `Date`: the engine sends local twin time without a zone.
- Hardware setup "first contact": a device counts as new when it is online now and was not online when the waiting step opened.
- BLE calibration drives both `POST /hardware/calibration` (fingerprint table) and `POST /presence/calibrate` (what the fusion fits), and the result line reports the fusion's `fitted` flag.
- Firmware instructions put `http://<page hostname>:8000` in `ENGINE_URL`, and this laptop's microphone is registered as a `microphone` device kept online by a re-register every 8 s: only the level bar is drawn here, the classifier lives in the Hears view.
- Uploaded fridge photos are downscaled to 1280 px JPEG in the browser before `POST /fridge/analyze`: keeps the JSON body small.

### Frontend Processes

- Two tabs in one view (`Pipeline map`, `Trace explorer`) with state in the URL: the map and the causal chain each need the full width to stay legible from 5 metres, and the ticker's `/processes?trace=<id>` link lands on the chain.
- Own trace buffer in `frontend/src/trace/buffer.ts` (4000 events): the shared store keeps 400 events, too few to aggregate edges or walk chains at 600x.
- A module's stage is the stage most of its trace events carry, else guessed from its id, label, description and kind, and the module panel says which rule placed it: `ModuleInfo` has no stage field.
- A module that also emits `learn` or `plan` events is drawn a second time inside that loop lane: the return paths come from the trace and not from a fixed list.
- Edges are cause links between modules counted over the buffer once a second, and self links are not drawn (the panel reports their count).
- Modules with no observed link and the four loop arrows (act to learn, learn to decide, sense to plan, plan to act) are dotted: they are assumptions, adjacency to a stage is all that is known.
- Node names drop a trailing bracket when the rest is still unique, with the full label in the tooltip and panel: every module stays its own node with its own edges.
- Node activity is calls per minute from `stats.calls`, or trace events per minute for modules that never report timed calls.
- "Sense to act, median" is twin time between an `act` event and its nearest `sense` ancestor over the last 300 actions, leaving out actions whose chain never reaches a sense event.
- Figures counted in the tab carry a `browser` source badge named "Engine registry and trace".
- Causal chain draws a cause with the same module and stage once, dashed, with the number of earlier updates, up to 24 causes and 8 effects (3 levels forward).
- The module panel floats over the map: the map never re-lays out on selection.

### Frontend final pass (tour, shell, replay)

- The guided tour has 8 steps in 16 stops, one step per demo beat, and stages each stop through named twin scenarios and engine routes: a presenter can run the whole demo with the Next key.
- The tour boils its own kettle through the trigger route for both power stops: the second stop needs a fresh boil, and it keeps the stop independent of scenario timing.
- Narration states the caveats aloud (pose prior, modelled breathing, NILM warm-up, modest sound accuracy): a jury hears the limits from us, not by catching them.
- The trace ticker is one clipped row batched to 2 updates per second: it stays readable at 600x twin speed.
- Twin time is shown as the engine's wall clock everywhere (clock, scrubber, planner cursor, traces): removes the one-hour offset on machines in CET.
- In replay mode causal chains are answered from the recorded trace slice and the page says when causes were not recorded: no dead "why" buttons on the deployed site.
- The replay-mode engine probe backs off from 10 s to 60 s: quiet console, still switches to live when the engine appears.
- The full list is in `docs/decisions/frontend-final.md`.

### Second pass (after the first summary)

- The stop condition of the run flagged requirements that were only partly met, so a second pass retried them instead of leaving them as notes: pose from Wi-Fi, real-data breathing, weak NILM appliances, sound accuracy, LoadProfileGenerator data, the real Gemini path.
- MM-Fi was retried and obtained (the Google Drive quota had reset): pose is now regressed from CSI for MM-Fi clips; it does not beat the mean pose on an unseen subject, so it is marked degraded rather than promoted.
- Breathing was evaluated on NIST BreatheSmart recordings with a reference rate; a phase-difference estimator was built and not shipped because it failed on held-out recordings.
- Retrained models replace shipped ones only when they are better on held-out data (washing machine yes, kettle no; causal CRNN for sound yes).
- The real headset microphone was captured unattended for a few seconds to test the real-device path: audio is processed in the tab and never stored, and only labels were read.
- No ESP32 was attached (only COM1), so flashing stayed a human step.
- The replay bundle was re-exported after the models changed.

### Third pass (user requests on the morning of 2026-12-05)

- The 3D house is a third mode of the Home view, not a replacement, and is the default when WebGL is available: the user asked to keep the existing versions, and the 3D view is the strongest first impression.
- The 3D scene is built from the engine's room rectangles and edges, not modelled by hand: rooms added at runtime appear, and it stays a view of the same graph.
- Light and hue in 3D still mean data (light level, time of day, domain colours); the backdrop tone follows the twin hour.
- Polish went into a product shell (welcome, command palette, shortcuts, notifications, settings) and into interactions that reveal data, not into decoration: it has to read as a shipped product and stay honest.
- The branch was merged into `main` with a merge commit (no squash) and pushed: the user asked for it explicitly, and the global rule is to keep every small commit on the default branch. Deploy was left alone: it was not asked for.
