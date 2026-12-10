# Summary of the overnight run (2026-12-05)

Everything was built on the branch `overnight/homeostat`, then merged into `main` with a merge commit and pushed on the morning of 2026-12-05, as you asked. Nothing was deployed.

## How to see it

```powershell
npm install
uv sync --project engine
npm run dev
```

Open http://localhost:5173 and press **Tour**. The presenter script is `docs/DEMO.md`. The spec is `docs/SPEC.md`, the view briefs `docs/VIEWS.md`, the design language `docs/DESIGN.md`, the API `docs/API.md`.

Checks that pass on this machine: 630 engine tests (`uv run --project engine pytest`), `ruff`, `npm run check`, `npm run build`, the end-to-end demo check (`uv run --project engine python tools/demo_check.py`, 17/17), the hardware end-to-end check with simulators (`tools/sim-devices/e2e.py`, 16/16), and a headless walk through all 16 tour stops plus every view with a clean browser console.

## Done

The three brainstorm ideas were merged into one product, **Homeostat**: the room graph is the model of the home, "no new sensors" is how it perceives, "home that hears" is one of its senses, and the metabolism is what it optimizes.

**The web page** (React 19, Vite, Tailwind v4, shadcn/ui, d3), seven views plus a guided tour:

| View | What it shows |
| --- | --- |
| Home | Floor plan that morphs into the room graph; people by belief with twin truth as a ghost; heading-to arrows; drag a person into a room; room anatomy (inputs, skills ladder, outputs, IQ, calibration); `Bare` and `Equipped` presets; add rooms and doors; "why is it like this?" causal chain |
| Senses | Wi-Fi CSI, power and sound lanes drawn as raw signal, model, inference, meaning; fusion panel with per-method posteriors, method toggles and the measured accuracy table |
| People | Preference vectors, clothing, the compromise chart with the fairness ledger, context shift, chat calibration with the vector before and after |
| Metabolism | Savings headline, eco slider driving the MILP, live Sankey of electricity, heat and water down to people, the 48-slot day planner |
| Hears | Live microphone spectrogram, detection card, sample clips, teach a sound from 5 examples, live microphone nodes, "one microphone instead of 10 sensors" |
| Hardware | Setup flow for ESP32-CAM, BLE scanner, CSI node, power meter, the laptop microphone and phones as microphones; device list; fridge photo to dish ideas |
| Processes | Every backend module on a pipeline map built from observed causality, model cards with measured metrics, trace explorer with the causal chain of any action |

Every signal carries a data-source badge; anything simulated is hatched and labelled synthetic; weak models are marked degraded. If the engine is not running, the page loads a 16 MB replay recorded from the real engine.

**The engine** (`engine/`, Python 3.12, FastAPI + WebSocket, plugins per area):

| Area | What is real | Measured on held-out data |
| --- | --- | --- |
| Wi-Fi CSI activity | Models on NTU-Fi HAR and UT-HAR, presence on Wallhack1.8k, ONNX at runtime, real recordings spliced per twin event | NTU-Fi accuracy 0.970, UT-HAR 0.924, presence 1.000 |
| Wi-Fi CSI pose | Regressor trained on MM-Fi (room E04, train subjects S31 to S33, test S34); served for MM-Fi clips, a labelled pose prior for all other recordings | Joint error 134.6 mm on the unseen subject, against 124.2 mm for always predicting the mean pose: marked degraded |
| Wi-Fi CSI breathing | Band-pass + spectral peak; five NIST BreatheSmart manikin recordings with their reference rate in the sample library | about 8 bpm mean error on real reference recordings (1.6 bpm on a modelled signal): marked degraded |
| NILM | seq2point on UK-DALE (train houses 1 and 5, test house 2), real activations spliced into the twin's mains | On/off F1: kettle 0.95, fridge 0.88, washing machine 0.74; dishwasher 0.23 and microwave 0.22 marked degraded |
| Audio | YAMNet in the browser (ONNX Runtime Web) with a causal CRNN on its embeddings, trained on ESC-50 and FSD50K with room and laptop-microphone simulation; few-shot prototypes | Macro-F1 0.53 on clean clips, 0.33 with simulated stage noise; 5-shot AUROC 0.98 |
| Comfort | Thermal model on ASHRAE Global Thermal Comfort Database II with a per-person latent vector; minimax compromise with a fairness ledger; chat feedback as gradient steps on the latent | Sensation MAE 0.837 on held-out buildings (gradient boosting baseline 0.824) |
| Presence | Per-person HMM over the room graph fusing BLE, thermal, PIR, CSI, NILM and sound hints; heading-to from learned habits | Room accuracy 0.954 hybrid against 0.796 for BLE alone; heading-to top-1 0.90 at 10 s |
| Energy | Octopus Agile prices and Carbon Intensity API for 2026-12-04, Chronos-Bolt zero-shot forecasts, RC thermal model fitted on IDEAL, MILP with HiGHS | Solve 0.2 s (1,524 variables); gas boiler day: −3,33 zł (−£0.63), −0.64 kg CO2; heat pump: −10,91 to −16,02 zł (−£2.05 to −£3.01); UK Agile prices shown in zł at 1 GBP = 5,3218 zł, NBP table A mid rate of 2026-12-04 |
| Language model | Claude through the headless Claude Code CLI by default, Gemini through the Worker second, local parser and local CLIP third; the badge says which one answered | Claude: five indirect chat phrases parsed correctly in about 4 s each, fridge photos in about 9 s. Gemini: verified live against the deployed Worker |
| Fridge | ESP32-CAM frame or upload to ingredients and dish ideas through the provider chain above | Local CLIP path: precision 0.52, recall 0.40 on 10 photos |
| Microphone nodes | Any phone or second laptop opens `/node` and becomes an extra microphone; the engine fuses nodes into one event in the loudest room | Two simulated nodes: one WATER LEAK in the kitchen, fused confidence 0.99 |
| Hardware | Ingest API, device registry, BLE fingerprint calibration, device simulators, three PlatformIO firmware projects that compile | Not run on boards |

Also: the twin of a UK terrace with three housemates and seven named scenarios, the skills ladder and automation with causal traces, a survey of the 12 reference repositories (`docs/research/reference-repos.md`), a rewritten README, an Apple Watch design note (`docs/APPLE_WATCH.md`).

## Added on the morning of 2026-12-05 (your requests)

- **Złoty instead of pounds.** All money is shown in zł by default (a zł / £ switch sits next to the heat-source toggle and in Settings). The tariff is still the real UK Octopus Agile one, converted at the National Bank of Poland mid rate for the demo day: 1 GBP = 5,3218 zł. At eco 0.5 the plan saves 3,33 zł with a gas boiler (51,48 to 48,15 zł) and 13,51 zł with a heat pump.
- **3D house.** Home now opens in a third mode, `Plan | Graph | 3D`; Plan and Graph are unchanged. The 3D house is built from the engine's rooms and doors: lit rooms glow by light level, the sun and sky follow the twin clock, people walk through doors to the room the home believes they are in (a hollow figure shows the truth), radiators, Wi-Fi links, sound rings, taps and appliances appear in their colours. Orbit, zoom, pan, `Front` / `Top` / `Explode floors` / `Reset`, double-click to fly to a room, hover tooltips, click to select, drag a person onto a room.
- **Product shell.** First-run welcome screen, command palette (Ctrl+K), keyboard shortcuts (`?` lists them), notifications with a bell and a `See why` link into the causal chain, settings, per-view titles, a 404 page and error boundaries, route and panel transitions.
- **Interactions in every view.** Sankey flows trace end to end on hover and pin on click; one crosshair across the day planner and across the Senses lanes; method-by-method view of the fusion; path highlighting and keyboard navigation on the pipeline map; scrubbable sound timeline; animated setup stepper; a draggable what-if marker and before/after animation on the compromise chart.
- **Claude as the language model** and **phones as extra microphones** (described above).

Not verified here, to check on the laptop: the 3D frame rate on a real GPU (only software rendering was available to the automated browser: about 9 fps there), touch gestures, and everything in "Needs your attention" below.

## Decisions

All of them, with reasons, are in `DECISIONS.md` (coordinator first, then by area). The ones you are most likely to care about:

- One product instead of three demos, working name Homeostat.
- A Python engine next to the Cloudflare Worker; the Worker keeps only the Gemini routes and is optional at runtime.
- Claude through the headless Claude Code CLI is the default language model in the engine (your request this morning). It needs no API key but works only on a machine where the CLI is logged in, and each call spends subscription quota. The page still works with no language model at all.
- Extra sound sources are phones running the `/node` page (your Apple Watch question this morning). A native watch app is a design note only: watchOS cannot be built on this Windows machine.
- LoadProfileGenerator was not run: that means executing a downloaded Windows program unattended. A search for published LoadProfileGenerator output found no openly licensed run with per-person actions, so the twin day comes from an own seeded simulator, labelled synthetic. The exact steps to generate and import a real one are in `docs/blockers/foundation.md`.
- UK-DALE came from Hugging Face mirrors (official servers failed, REFIT is behind a bot check). DESED and SINS were skipped for time.

## Left

Details per area are in `BLOCKERS.md`. The gaps that are visible in a demo:

- **Pose from Wi-Fi is not good.** With four MM-Fi subjects the regressor does not beat the mean pose on an unseen person. It is shown only for MM-Fi clips and marked degraded; everything else shows a labelled pose prior.
- **Breathing is not reliable on real data** (about 8 bpm error against a reference). A second estimator using antenna phase difference did well on development recordings and failed on held-out ones, so it was not shipped.
- **Dishwasher and microwave disaggregation is weak** on an unseen house; kettle, fridge and washing machine are usable. During a kettle boil only the kettle is flagged now.
- **Sound detection on a noisy stage is the riskiest live moment.** With simulated room echo and laptop-microphone filtering, running water fires on 55% of held-out clips and impact on 6%, with about 90 false alarms per hour. `Play a sample` is the safe path.
- **Savings with a gas boiler are small** (3,33 zł on a 51,48 zł day, i.e. £0.63 on £9.67 at the NBP rate) because only two loads and the heating can move; the heat-pump toggle shows the larger effect.
- **Heading-to ETA is poor** (median error about 200 s); the predicted room is good.
- **Light and volume preferences have no public dataset**: they start from documented defaults and learn from interaction only.
- At 1280x720 a view can scroll while the tour dock is open; 1440x900 and 1920x1080 are clean.
- Learned preferences and beliefs do not persist across an engine restart.

## Needs your attention

1. **Deploy.** The work is merged and pushed; `npm run deploy` was not run, so https://hackathon.maybaah.com still serves the old build.
2. **Real hardware.** No ESP32 was attached to this machine (only COM1), so nothing was flashed. Flash the three projects in `firmware/` (the README has the steps for the ESP32-CAM on the CH340 base board) and run the Hardware view's setup flow. Live ESP32 CSI will need recalibration: the models were trained on other hardware.
3. **Real microphone on stage.** The real headset microphone on this machine was captured and classified end to end (48 kHz device, no errors), but only silence could be tested with nobody in the room; a real pour of water was verified only through Chromium's simulated capture. Rehearse it.
4. **Phones as microphones** were verified with two simulated browser nodes, not a physical phone: run `npm run dev:lan`, scan the code in the Hardware view, accept the certificate warning.
5. **Claude on the deployed site.** The CLI cannot run on Cloudflare. The deployed Worker keeps Gemini; Claude there needs an Anthropic API key (the old Claude Worker code is in git history).
6. **Fresh clones** need `uv run --project engine python -m homeostat.fridge.fetch_model` (330 MB of CLIP weights, not in git) for the local fridge path; datasets (`data/`, about 16 GB) are only needed to retrain.
7. **Agile prices of 32 to 95 p/kWh** (1,70 to 5,06 zł/kWh as displayed) on the demo day look high but match a live re-fetch from Octopus exactly; say so if a judge asks.
8. **Usage limit.** The account limit stopped all agents from about 02:45 to 05:40; the work resumed after the reset.
