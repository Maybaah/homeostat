# Summary of the overnight run (2026-12-05)

Everything is committed on the local branch `overnight/homeostat`. Nothing was pushed, merged, deployed or sent.

## How to see it

```powershell
npm install
uv sync --project engine
npm run dev
```

Open http://localhost:5173 and press **Tour**. The presenter script is `docs/DEMO.md`. The spec is `docs/SPEC.md`, the view briefs `docs/VIEWS.md`, the design language `docs/DESIGN.md`, the API `docs/API.md`.

Checks that pass on this machine: 579 engine tests (`uv run --project engine pytest`), `ruff`, `npm run check`, `npm run build`, the end-to-end demo check (`uv run --project engine python tools/demo_check.py`, 16/16), the hardware end-to-end check with simulators (`tools/sim-devices/e2e.py`, 16/16), and a headless walk through all 16 tour stops with a clean browser console.

## Done

The three brainstorm ideas were merged into one product, **Homeostat**: the room graph is the model of the home, "no new sensors" is how it perceives, "home that hears" is one of its senses, and the metabolism is what it optimizes.

**The web page** (React 19, Vite, Tailwind v4, shadcn/ui, d3), seven views plus a guided tour:

| View | What it shows |
| --- | --- |
| Home | Floor plan that morphs into the room graph; people by belief with twin truth as a ghost; heading-to arrows; drag a person into a room; room anatomy (inputs, skills ladder, outputs, IQ, calibration); `Bare` and `Equipped` presets; add rooms and doors; "why is it like this?" causal chain |
| Senses | Wi-Fi CSI, power and sound lanes drawn as raw signal, model, inference, meaning; fusion panel with per-method posteriors, method toggles and the measured accuracy table |
| People | Preference vectors, clothing, the compromise chart with the fairness ledger, context shift, chat calibration with the vector before and after |
| Metabolism | Savings headline, eco slider driving the MILP, live Sankey of electricity, heat and water down to people, the 48-slot day planner |
| Hears | Live microphone spectrogram, detection card, sample clips, teach a sound from 5 examples, "one microphone instead of 10 sensors" |
| Hardware | Setup flow for ESP32-CAM, BLE scanner, CSI node, power meter and the laptop microphone; device list; fridge photo to dish ideas |
| Processes | Every backend module on a pipeline map built from observed causality, model cards with measured metrics, trace explorer with the causal chain of any action |

Every signal carries a data-source badge; anything simulated is hatched and labelled synthetic. If the engine is not running, the page loads a 14 MB replay recorded from the real engine.

**The engine** (`engine/`, Python 3.12, FastAPI + WebSocket, plugins per area):

| Area | What is real | Measured |
| --- | --- | --- |
| Wi-Fi CSI | Activity model on NTU-Fi HAR, second model on UT-HAR, presence on Wallhack1.8k, ONNX at runtime, real recordings spliced per twin event | NTU-Fi accuracy 0.970 (held-out recordings), UT-HAR 0.924, presence 1.000 |
| NILM | seq2point on UK-DALE (train houses 1 and 5, test house 2), real activations spliced into the twin's mains | Kettle on/off F1 0.95, fridge 0.88; washing machine, dishwasher, microwave weak (F1 0.16 to 0.23) |
| Audio | YAMNet in the browser (ONNX Runtime Web) plus a home-event head trained on ESC-50 and FSD50K; few-shot prototypes | Clip accuracy 0.62, macro-F1 0.48; 5-shot AUROC 0.98 |
| Comfort | Thermal model on ASHRAE Global Thermal Comfort Database II with a per-person latent vector; minimax compromise with a fairness ledger; chat feedback as gradient steps on the latent | Sensation MAE 0.837 on held-out buildings (gradient boosting baseline 0.824) |
| Presence | Per-person HMM over the room graph fusing BLE, thermal, PIR, CSI, NILM and sound hints; heading-to from learned habits | Room accuracy 0.954 hybrid against 0.796 for BLE alone; heading-to top-1 0.90 at 10 s |
| Energy | Octopus Agile prices and Carbon Intensity API for 2026-12-04, Chronos-Bolt zero-shot forecasts, RC thermal model fitted on IDEAL, MILP with HiGHS | Solve 0.2 s (1,524 variables); gas boiler day: -£0.63, -0.64 kg CO2; heat pump: -£2.05 to -£3.01 |
| Fridge | Local CLIP zero-shot over a food vocabulary plus recipe matching; Claude through the headless Claude Code CLI first, Gemini through the Worker second (both verified live, 9-10 s per photo), local fallback with a note | Local precision 0.52, recall 0.40 on 10 photos |
| Hardware | Ingest API, device registry, BLE fingerprint calibration, device simulators, three PlatformIO firmware projects that compile | Not run on boards |

Also: the twin of a UK terrace with three housemates and seven named scenarios, the skills ladder and automation with causal traces, a survey of the 12 reference repositories (`docs/research/reference-repos.md`), a rewritten README.

**Extra microphones (morning of 2026-12-05).** Any phone or second laptop becomes a microphone node through the `/node` page (`npm run dev:lan` for HTTPS on the LAN, QR code in Hardware > Phone as mic). The engine fuses nodes: the same sound from several nodes within 1.5 s is one event in the loudest confident room with every source listed. Verified with two Chromium nodes on a running-water clip (kitchen at -26 dBFS, bathroom 12 dB quieter): one WATER LEAK in the kitchen, confidence 0.99 from 0.95 and 0.94. The Apple Watch is a design note (`docs/APPLE_WATCH.md`), since watchOS cannot be built here.

## Decisions

All of them, with reasons, are in `DECISIONS.md` (coordinator first, then by area). The ones you are most likely to care about:

- One product instead of three demos, working name Homeostat.
- A Python engine next to the Cloudflare Worker; the Worker keeps only the Gemini routes and is optional at runtime.
- The page works without a Gemini key (local chat parser, local fridge recognition).
- LoadProfileGenerator was not used: it means running a downloaded Windows executable, and no published LPG run with per-person actions under an open licence could be found to import. The twin day comes from an own seeded simulator, labelled synthetic.
- UK-DALE came from Hugging Face mirrors (official servers failed, REFIT is behind a bot check). MM-Fi could not be downloaded (Google Drive quota), DESED and SINS were skipped for time.
- Light theme exists; dark is the default.

## Left

Details per area are in `BLOCKERS.md`. The gaps that are visible in a demo:

- **Pose is not regressed from CSI.** Without MM-Fi the skeleton is a per-activity pose prior, hatched and labelled as such.
- **Breathing is not reliable on real CSI**: 1.59 bpm on a modelled signal, but MAE 7.7 bpm (15.8% within 2 bpm) on held-out NIST breathing-manikin recordings with a reference rate; module `degraded`. Five NIST recordings with their reference rate are in the sample library so the view shows the miss; on a person it is unverified, and it only appears for a still person.
- **NILM beyond kettle and fridge is weak**, and the kettle's on/off flag can lag or be blamed on the washer for a few seconds when the evening base load is high.
- **Sound detection is modest** (macro-F1 0.48); fridge hum has too little data, the "failing fridge" score is experimental. The bundled sample clips are ones the model gets right, and the page says so.
- **Savings with a gas boiler are small** (£0.63 on a £9.67 day) because only two loads and the heating can move; the heat-pump toggle shows the larger effect.
- **Heading-to ETA is poor** (median error about 200 s); the predicted room is good.
- **Light and volume preferences have no public dataset**: they start from documented defaults and learn from interaction only.
- At 1280x720 a view can scroll while the tour dock is open; 1440x900 and 1920x1080 are clean.
- Learned preferences and beliefs do not persist across an engine restart; only the hardware registry does (`data/hardware/`, git-ignored).

## Needs your attention

1. **Review and publish.** `git log main..overnight/homeostat` (about 140 small commits). To publish: `git checkout main; git merge --no-ff overnight/homeostat; git push`. Deploy was not run.
2. **LLM providers.** The engine now uses Claude through the headless Claude Code CLI first (needs `claude` installed and logged in on the machine; every chat message or fridge photo spends subscription quota), then Gemini through the Worker (no local key: set `HOMEOSTAT_WORKER_URL=https://hackathon.maybaah.com` to use the team's deployed Worker), then local models. `HOMEOSTAT_LLM=local|gemini|claude` overrides the order. Claude on the deployed Worker would need an Anthropic API key and a Claude route in `backend/` (not built).
3. **Real hardware.** Flash the three projects in `firmware/` (the README has the steps for the ESP32-CAM on the CH340 base board) and run the Hardware view's setup flow. Live ESP32 CSI will need recalibration: the models were trained on NTU-Fi and UT-HAR hardware.
4. **Real microphone on stage.** The microphone path was verified with Chromium's fake-device capture (WATER LEAK · kitchen · 0.92 to 0.94), not with a person pouring water next to a laptop. Rehearse it, and keep `Play a sample` as the fallback.
5. **Fresh clones** need `uv run --project engine python -m homeostat.fridge.fetch_model` (330 MB of CLIP weights, not in git) for the local fridge path; datasets (`data/`, 14 GB) are only needed to retrain.
6. **Agile prices of 32 to 95 p/kWh** on the demo day look high but match a live re-fetch from Octopus exactly; say so if a judge asks.
7. **Usage limit.** The account limit stopped all agents from about 02:45 to 05:40; the work resumed after the reset.
