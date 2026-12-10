# Blockers

Things the overnight run could not or was not allowed to finish. Area-level blockers from build agents are in `docs/blockers/`.

## Waiting for a human

- **Push / merge to `main`**: done on the morning of 2026-12-05 at the user's request (merge commit, no squash).
- **Deploy** (`npm run deploy`): not run, publishing is out of scope for the unattended run.
- **Gemini key**: there is still no local key (`backend/.dev.vars` does not exist), but both Gemini paths (chat intent parsing, fridge vision) were verified live against the team's deployed Worker at https://hackathon.maybaah.com (10 requests, bundled photos and invented phrases). Run the engine with `HOMEOSTAT_WORKER_URL=https://hackathon.maybaah.com` to use them; no Worker change or deploy was needed.
- **Claude on the deployed Worker**: the engine's default LLM is now the headless Claude Code CLI, which only runs on a machine where `claude` is logged in and spends that account's subscription quota. The deployed Worker cannot run it; Claude there needs an Anthropic API key and a Claude route in `backend/` (the old one is in git history before "Switch AI backend from Claude to Gemini"). Elsewhere the engine falls through to Gemini, then local.
- **Real hardware**: firmware could not be flashed or tested on the ESP32 boards unattended.
- **Apple Watch app: design only, needs a Mac.** watchOS cannot be built on this Windows machine (no Xcode); `docs/APPLE_WATCH.md` describes the app and its exact payloads. Phones running `/node` are verified only with Chromium's fake microphone, not yet on a physical phone (certificate prompt, iOS Safari wake lock).
- **Usage limit**: the account's 5-hour limit was reached at about 02:45 with 13 agents running; nothing ran until the reset at 05:40. About three hours of the night were lost, so less polish was possible than planned.
- **3D house on a real GPU**: frame rate was only measured with software rendering in the automated browser (about 9 fps there); check it on the laptop.

## Open items by area

### Foundation

- LoadProfileGenerator day: no openly published LPG run with per-person actions or per-device profiles was found (LPG site results are household totals, the one per-device run on GitHub has no licence and no actions); the twin day stays the synthetic simulator. Searched sources, and the pylpg / LPG GUI recipe (CHR14, one Tuesday, 1-minute, actions + device exports, drop into `data/raw/lpg/run/`) are in `docs/blockers/foundation.md`.

### Presence

- Heading-to ETA is weak (median abs error 208 s): departure times in the twin jitter by minutes; no better model tried.
- Heading-to beats chance by a wide margin but the learned habits do almost all the work (habit-only = hybrid); the filter look-ahead adds nothing measurable on this twin.
- Raw CSI amplitudes from `hardware.reading` are not turned into presence by this package; it relies on the CSI plugin's `csi.window` / `csi.hint`.
- BLE fingerprint calibration is implemented and unit-tested but not evaluated end to end on the twin day (no "ble (fingerprint)" row in the card).
- The full 24 h evaluation takes ~40 min on the shared machine; the fixture test uses a 24 min window.

### Comfort

- Not built (skipped for time): comfort/eco/away presets with temporary overrides; persistence of preference vectors and the fairness ledger across engine restarts (in memory only); learning from manual output overrides.
- Resolved: the Gemini parser path was tested only against a mocked Worker and failed live (4 s timeout against ~2-13 s Gemini latency, silent fallback). Fixed and verified against the deployed Worker; see `docs/decisions/integration.md`, "Gemini paths against the deployed Worker".
- The shared TypeScript check (`tsc -p shared`) fails on a duplicate `CsiHint` export between presence.ts and csi.ts (not a comfort file); comfort.ts itself type-checks.

### CSI

- MM-Fi obtained on the second pass (Drive quota reset): E04 subjects S31-S34, all 27 actions, wifi-csi + 3D keypoints. CSI -> pose model trained subject-disjoint (test S34): MPJPE 134.6 mm vs 124.2 mm for the mean training pose, so it does not beat a fixed pose on an unseen person. Runtime shows it for MM-Fi clips as regressed pose with that comparison in the source note (`csi.pose_mmfi`, degraded); other links keep the labelled pose prior. Details: `docs/blockers/csi.md`.
- Breathing on real CSI with a reference rate (NIST BreatheSmart manikin, 73 held-out recordings): MAE 7.7 bpm, 15.8% within 2 bpm; a phase-difference estimator looked good on dev (2.8 bpm) but not on held-out (9.6 bpm), so it is not shipped and `csi.breathing` is `degraded`. The subject is a manikin; on a person in a normal room the error is unmeasured.
- Skipped for time: NIST clips in the sample library; live hardware-mode CSI inference from `/hardware/ingest/csi`; cross-dataset presence figure not written into a card.

### NILM

- UK-DALE official (UKERC EDC / CEDA) and REFIT official (Strathclyde, Cloudflare bot challenge) unreachable after 3 attempts each; Hugging Face mirrors of UK-DALE used instead (see decisions).
- Cross-house generalisation on house 2: washing machine fixed in the second pass (F1 0.74 offline, 0.60 live; was 0.16). Dishwasher (F1 0.23 offline, 0.28 live) and microwave (0.22, 0.18) are still weak and shown as `degraded`: their retrains stalled on the shared GPU and were stopped. The kettle candidate with the on/off head (live F1 0.89 vs 0.83) was not promoted because its offline F1 fell 0.022 (rule: at most 0.02). Kettle (0.95) and fridge (0.88) are solid.
- Washer/dishwasher/microwave cannot switch on during a boil or for 60 s after it (rule, not learnt): a real washer start within that minute is reported up to 60 s late.
- Skipped: settled (30 min delayed, full-context) estimates are computed by StreamingDisaggregator.settled() but not published; no per-frame `lagS` field in PowerFrame (lag is in the model name, card and DataSource note).
- The detector resets its buffer when the twin clock jumps (seek, day wrap) or the twin resets (named scenario); the first 30 s after a jump use a warm-up of synthesized base load, and activations switched on at the jump start at the jump time, not inside the warm-up.

### Energy

- No live Chronos path in the engine (torch import ~20 s on CPU); forecasts are cached.
- Optimizer timing on this machine varies with load from other agents' jobs: 0.2-0.5 s when quiet, up to ~3 s observed at 100 % CPU. Tests retry a slow solve before asserting < 2 s.
- Battery/EV option exists in the library (`Household(battery_kwh=...)`, tested) but has no route parameter.
- Water flows in the Sankey come from twin fixture events only; appliance water fills of rescheduled loads are not re-emitted at the new time.
- Not done: TimesFM comparison, heat-demand (gas) forecasting, frontend replay export of the 11 slider plans (frontend/tools owners).

### Audio

- Run was interrupted for about 3 hours by a usage limit; the remaining work was finished in a short budget.
- Skipped: DESED and SINS downloads (FSD50K + ESC-50 covered every class; see decisions).
- Skipped: a real "failing fridge" evaluation; no such recording exists, the anomaly score is experimental with a proxy AUROC only.
- Not verified: live microphone capture in a browser (AudioWorklet path) end to end on stage hardware; the WAV/analyze and playSample paths share the same per-window code and are tested.
- Embedding extraction on a CPU shared with other agents took 67 minutes; GPU was not used for it.
- Second pass shipped a causal CRNN (held-out clip macro-F1 0.526 vs 0.481, stage-simulated 0.329 vs 0.269) but false alarms on non-target audio stay high (61/h clean, 93/h stage) and impact recall on stage-simulated audio is 6%; fridge hum and appliance beep still weak; DESED/SINS still skipped.

### Hardware and fridge

- No board was flashed or run: all three firmware projects only compile (PlatformIO, `espressif32@6.13.0`). Wi-Fi join, camera init, door trigger thresholds, BLE scan rates, CSI frame rate/amplitude scale and HTTP posting from the boards are unverified.
- Resolved: the Gemini fridge path now runs against the deployed Worker (about 10 s per photo); a 45 s timeout that surfaced as an empty `ReadTimeout` was the live failure. See `docs/decisions/integration.md`.
- Wikimedia Commons API answered 403 (robot policy) to 3 requests; used Openverse (Flickr CC images) instead.
- Local fridge recognition is slow on this shared CPU: 3.4 s per photo measured when the machine was quiet, 20 s average (and 57 s once in the e2e) while other agents were training. No GPU execution provider is installed in the engine (kept dependency-light).
- Local fridge recognition quality is modest: leave-one-out precision 0.52, recall 0.40 on 10 cluttered real fridge photos; bottles and jars of condiments are often confused.
- The engine's CSI models are trained on NTU-Fi/UT-HAR hardware; live ESP32 CSI from `esp32-csi-node` will need recalibration before its inference means anything.

### Integration

- NILM kettle on/off flag on a busy aggregate: the kettle model is unchanged (live F1 0.83 at the 30 s lag); a retrained kettle with an on/off head reached 0.89 live but lost 0.022 offline and was not promoted. In the 07:51 smoke test (evening, 19:00) the kettle flag was on from the second frame of the boil. Power frames still trail the twin clock by 30 s by design (`HOMEOSTAT_NILM_LAG`).
- Presence: the before/after numbers are from two transition models (the teleport mass needed for jump recovery lowers every single-method row); only the after-run is internally consistent. Heading-to ETA stays weak (median error 208 s).
- Frontend `npm run check` passes now; frontend runtime behaviour with the new replay bundle and the extra replay files is for the view agents to verify (they own `frontend/src/`).

### Frontend shell

- none recorded

### Frontend Home and People

- none recorded

### Frontend Senses and Hears

- Audio library default `wasmPaths` ("/models/audio/ort/") fails under the Vite dev server: ONNX Runtime imports `ort-wasm-simd-threaded.mjs` dynamically, Vite rewrites the root-relative URL to `?import` and answers 500 for a file in `public/`. Worked around in `views/hears/audioSession.ts` by passing an absolute URL (`new URL("/models/audio/ort/", location.origin)`). The library itself is unchanged; its owner may want the same default.
- The twin does not send audio or a spectrogram for its sound events (`/engine/audio/twin-clips` lists clip ids and results only), so the Senses sound lane can only show a bundled example clip of the same class, labelled as such.
- A person placed by drag is reported by the twin as walking, so the breathing trace does not appear right after a drag; it appears when the twin splices a still-person recording (sitting, lying). Verified by `POST /engine/csi/infer` with `intel:sitting`: 26 bpm with a dataset badge.
- The replay fixture has no presence card and no audio events, so the accuracy table and the sound lane are empty states in replay.

### Frontend Metabolism and Hardware

- Shell clock is one hour behind the twin on a machine in CET: the engine sends twin time without a zone (`2026-12-04T16:00:35`), `Date` parses it as local time and `lib/format.ts` prints it in UTC. The vitals bar shows 15:00 while the planner's "now" cursor and device "last seen" show 16:00 (the engine's value). Fix belongs to the shell (`lib/format.ts`, `VitalsBar` scrubber): format the string's own fields or append `Z` before parsing.
- Eco slider barely changes the headline with the current engine data: eco 0 and 0.5 both give −3,33 zł (−£0.63) and -0.64 kg, eco 1 gives −2,82 zł (−£0.53) and -0.65 kg (the two flexible loads move by 1 to 3 slots). The view shows what the optimizer returns.
- The heat pump plan is dearer than the gas boiler plan on the demo day (+16,15 zł, +£3.04, at eco 0.5), so the delta next to the toggle is a plus.
- The kettle reaches the Sankey through NILM, which lags the mains by 30 s of twin time: at 1x that is half a minute after the trigger (about 10 s at 5x).
- The bundled replay is still the hand-made fixture; its flow graph has another shape (a carrier node, watts) and is drawn by depth instead of the fixed columns. Heat-source toggle, Apply plan, mode switch, device setup and the fridge are disabled in replay with the reason in the tooltip.
- Resolved: the Gemini fridge path was exercised against the deployed Worker (`path=gemini` on fridge-01 and fridge-03 returned items and dishes from gemini-3.8-flash).
- Firmware has not run on a real board (see `firmware/README.md`), so the setup flow was verified with the simulators only.

### Frontend Processes

- none recorded

### Frontend final pass

- For the first few samples of a kettle activation the washing-machine and dishwasher models also fire (Senses says "Washer on", the Sankey shows three branches), then the estimate settles on the kettle. This is the models' real behaviour; the tour narration and `docs/DEMO.md` say it.
- The tour dock takes about 120 px, so at 1280x720 the view scrolls inside itself while the tour is open. At 1440x900 and 1920x1080 nothing scrolls.
