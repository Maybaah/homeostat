# Homeostat

A smart home that shows its work. Homeostat is one web page that makes every backend process of a home visible: raw
signal, model, belief, decision, actuation and learning, each with a badge saying where the data came from. It runs on
a digital twin of a UK terrace house (default) or on real ESP32 devices, with the same pipeline and the same UI.

## Team

| Member | GitHub |
| ------ | ------ |
| TBD | [@Maybaah](https://github.com/Maybaah) |
| TBD | [@mvi-kai](https://github.com/mvi-kai) |

## The eight demo beats

1. **Home as a graph.** The floor plan morphs into a graph (room = node, door = edge). A bare room does nothing; every
   input, sensing method, device or output that is added unlocks a skill and raises the room's IQ.
2. **Who is where.** BLE, thermal, motion, Wi-Fi CSI, NILM and audio evidence is fused per person by an HMM filter on the
   room graph, including the room each person is heading to. Each method can be toggled to show why the hybrid wins.
3. **Preferences, context, conflict.** Ava likes it cool in a T-shirt but wears a hoodie, so her target shifts; Ben loves
   light, Cleo hates it, so the living room picks a fair compromise and shows the math.
4. **Chat calibration.** "I'm too cold" nudges that person's preference vector for the room, temperature and time.
5. **No new sensors.** Drag a person into a room: the CSI model finds them in real recorded CSI. Switch the kettle on:
   NILM separates it from the mains total and it appears on a live Sankey.
6. **Metabolism.** An eco slider re-plans the day with a MILP against real half-hourly Agile prices and grid carbon
   intensity; the applied plan drives the thermostats and starts the flexible loads.
7. **Home that hears.** The microphone is classified in the browser (YAMNet + a home-event head); running water becomes
   `WATER LEAK · kitchen · 0.94`. No speech recognition, audio never leaves the browser.
8. **Extras.** An ESP32-CAM photo of the fridge becomes a list of ingredients and dish ideas.

`tools/demo_check.py` asserts all eight end to end through the public API.

## Architecture

```
 browser (frontend/, React + Vite :5173)
   |  REST /engine/*  +  WebSocket /engine/ws            REST /api/* (Gemini)
   v                                                      v
 engine/ (Python, FastAPI :8000)                     backend/ (Cloudflare Worker :8787)
   core: clock, event bus, state store, trace log, module registry, WS hub
   plugins (each area has a real plugin and a stub fallback):
     twin ........ seeded family day, scenarios, ground truth
     home ........ room graph, inputs/outputs, skills ladder, automation (actuation traces)
     presence .... HMM fusion of BLE/thermal/PIR/CSI/NILM/audio, heading-to
     comfort ..... thermal model (ASHRAE DB II), light/volume buckets, fair compromise, feedback learning
     csi ......... ONNX activity/presence models on recorded CSI, breathing, pose prior
     nilm ........ seq2point x5 (UK-DALE) on the mains aggregate
     energy ...... Chronos forecasts, MILP planner (HiGHS), RC thermal model, flows Sankey
     audio ....... maps browser-side sound labels to home events in a room
     hardware .... device registry and ingest for ESP32 nodes and simulators
     fridge ...... CLIP zero-shot ingredients + recipe matcher (or Gemini through the Worker)
   ^
   | HTTP ingest (BLE scans, CSI, thermal, PIR, power, camera frames)
 firmware/ (ESP32)  or  tools/sim-devices/ (simulators)
```

The contract between the engine and the UI is `shared/src/engine/*.ts` (TypeScript) mirrored by
`engine/homeostat/models/` (pydantic). Routes and messages: [docs/API.md](docs/API.md). Plugin API:
[engine/README.md](engine/README.md). Spec: [docs/SPEC.md](docs/SPEC.md).

## Quick start (Windows)

Needs Node 20+ and [uv](https://docs.astral.sh/uv/) (Python 3.12 is installed by uv). From the repository root:

```powershell
npm install
uv sync --project engine
copy backend\.dev.vars.example backend\.dev.vars   # optional: paste GEMINI_API_KEY from https://aistudio.google.com/apikey
npm run dev                                        # engine :8000, Worker :8787, frontend http://localhost:5173
```

Everything the engine needs at runtime is committed (`engine/artifacts/`: ONNX models, model cards, CSI samples, the
market cache, recipes). Optional fetches for a fresh clone:

| What | Command | Without it |
| --- | --- | --- |
| CLIP image weights for the local fridge path (~330 MB, `data/models/clip/`) | `uv run --project engine python -m homeostat.fridge.fetch_model` | the fridge uses Gemini through the Worker if a key is set, else returns an empty analysis with a note saying which command to run |
| Fresh NBP GBP/PLN rate for the money display | `uv run --project engine python -m homeostat.energy.currency` | the committed NBP fixing for the demo day is used; `HOMEOSTAT_CURRENCY=GBP` shows pounds |
| Fresh Agile prices, carbon intensity and weather | `uv run --project engine python -m homeostat.energy.market` | the committed cache for the demo day (2026-12-04) is used |
| A logged-in Claude Code CLI, or a Gemini key in `backend/.dev.vars` | see LLM providers below | comfort feedback uses the deterministic parser, fridge uses the local CLIP path |

On PowerShell use `npm.cmd` / `npx.cmd` if scripts are blocked. If `npm install` reports blocked install scripts, run
`npm install-scripts approve esbuild workerd` and `npm rebuild`.

| Command | What it does |
| ------- | ------------ |
| `npm run dev` | Engine on :8000, Worker on :8787 and Vite on :5173 together; Vite proxies `/engine` and `/api` |
| `npm run dev:engine` | Only the engine (`uv run --project engine python -m homeostat --port 8000`) |
| `npm run dev:backend` | Only the Worker |
| `npm run dev:frontend` | Only Vite (`ENGINE_URL` overrides the engine address) |
| `npm run check` | TypeScript check of shared, backend and frontend |
| `npm run test:engine` | Engine test suite (`uv run --project engine pytest`) |
| `npm run build` | Production build of the frontend into `frontend/dist/` |
| `npm run deploy` | Build and deploy the Worker to Cloudflare (`npx wrangler login` once) |

Engine options (flag or env): `--seed` (418), `--day` (2026-12-04), `--speed` (10), `--mode twin|hardware`,
`HOMEOSTAT_STUBS=csi,nilm` to force stubs, `HOMEOSTAT_DISABLE=fridge` to skip an area. `GET /engine/health` lists
which plugin (real or stub) each area loaded.

The Worker serves the built frontend and the `/api/*` routes (`/api/health`, `/api/devices`, `/api/chat`, `/api/json`); Gemini runs
through the official `@google/genai` SDK with `gemini-3.8-flash`, falling back to `gemini-3.5-flash` and
`gemini-2.5-flash` when overloaded (`backend/src/ai/gemini.ts`). Store the key for deploys with
`cd backend && npx wrangler secret put GEMINI_API_KEY`.

## LLM providers

Two engine paths use an LLM: chat feedback intent parsing (`engine/homeostat/comfort/parser.py`) and fridge photo
recognition (`engine/homeostat/fridge/`). Providers are tried in this order, each falling through with a note in the
response that says why:

1. `claude-cli`: Claude through the headless Claude Code CLI (`claude -p`, `engine/homeostat/llm/claude_cli.py`),
   `haiku` for chat, `sonnet` for photos. No API key: it only works on a machine where `claude` is installed and logged
   in, and every call spends that account's subscription quota. It runs in an empty temp directory with `--safe-mode
   --setting-sources "" --strict-mcp-config --disable-slash-commands --no-session-persistence --tools ""`, a JSON
   schema (`--json-schema`), `--max-turns 2`, and timeouts of 30 s (chat) and 90 s (photo); answers that show hooks,
   plugins, MCP servers or extra tools are rejected. The engine probes it once at startup and backs off 10 minutes
   after a failure; it is only called on a chat message or a fridge analysis.
2. `gemini`: Gemini structured output through the Worker's `POST /api/json` (`HOMEOSTAT_WORKER_URL`, default
   `http://localhost:8787`; the team's deployed Worker at https://hackathon.maybaah.com has a key).
3. Local: the deterministic English parser and the CLIP recogniser.

| Env | Default | Meaning |
|---|---|---|
| `HOMEOSTAT_LLM` | `auto` | `auto` (Claude, Gemini, local), `claude`, `gemini` or `local` (tests and `tools/demo_check.py` force `local`) |
| `HOMEOSTAT_CLAUDE_BIN` | `claude` on `PATH` | path to the CLI executable |
| `HOMEOSTAT_WORKER_URL` | `http://localhost:8787` | Worker for the Gemini path |

`POST /engine/fridge/analyze?path=auto|claude|gemini|local` picks a provider per request. The deployed Worker cannot
run the CLI: Claude there would need an Anthropic API key and a Claude route in `backend/` (the old Claude Worker code
is in git history before commit "Switch AI backend from Claude to Gemini").

## Tests and the demo check

```powershell
uv run --project engine pytest                     # whole engine suite
uv run --project engine ruff check engine
npm run check
uv run --project engine python tools/demo_check.py # starts an engine on a free port, checks the 8 beats, prints a table
uv run --project engine python tools/sim-devices/e2e.py   # hardware mode + every device simulator + a fridge photo
```

The offline replay the frontend can play without an engine is rebuilt from real engine output with
`uv run --project engine python tools/export-replay/export_replay.py` (writes `frontend/public/replay/`).

## Hardware quick start

Flash the ESP32 sketches in `firmware/` (BLE scanner, CSI node, ESP32-CAM fridge), point them at the engine and switch
to hardware mode; see [firmware/README.md](firmware/README.md). Without boards, `tools/sim-devices/` registers and
streams the same payloads: `uv run --project tools/sim-devices sim-devices --engine http://localhost:8000 --assign`.

## Extra microphones: phones as nodes

Any phone, tablet or second laptop on the same Wi-Fi becomes an extra microphone through its browser. It runs the same
in-browser sound model and sends only `{ label, confidence, room, nodeId, nodeName, levelDb }`; the audio stays on the
device. When several nodes hear the same sound within 1.5 s, the engine keeps one event in the room of the loudest
confident node and lists every node that heard it (Hears view, "heard by").

1. Start the engine as usual (`npm run dev:engine`), then the LAN dev server in a second terminal:
   `npm run dev:lan`. It serves Vite on all interfaces over HTTPS with a self-signed certificate (only when
   `HOMEOSTAT_LAN=1`, which the script sets), still proxies `/engine` to the local engine, and prints
   `Microphone node: https://<LAN IP>:5173/node`. Browsers only open the microphone on HTTPS or localhost, hence the
   certificate.
2. Windows asks once whether Node.js may accept connections: allow it on private networks (or allow inbound TCP 5173).
3. On the phone open the printed URL, or scan the QR code in Hardware > Add a device > Phone as mic. Accept the
   certificate warning once ("Advanced > Proceed" on Android Chrome, "Show Details > visit this website" on iOS Safari).
4. Pick the room (or pass it: `/node?room=kitchen&name=Ava's%20phone`) and tap `Start listening`.

iOS Safari notes: audio only starts from a tap on the button (a user gesture); the page asks for a screen wake lock,
and where it is not granted the screen must stay on, because Safari stops the microphone when the phone locks or the
tab goes to the background. Keep the phone on a charger. An Apple Watch is not a node yet: see
[docs/APPLE_WATCH.md](docs/APPLE_WATCH.md).

## What is real, what is simulated

Metrics are held-out numbers from the model cards in `engine/artifacts/*/`.

| Part | Status | Data | Held-out metric |
| --- | --- | --- | --- |
| Family day, room temperatures, appliance use | simulated (twin) | seeded schedule; appliance traces spliced from real UK-DALE activations | ground truth shown next to every belief |
| Presence fusion | real algorithm on simulated BLE/thermal/PIR readings (real NILM/audio/CSI outputs as hints) | twin day seed 418, weights fitted on seed 101 | room accuracy 0.954 (all six, default) vs 0.944 best subset, 0.796 BLE alone; heading-to top-1 0.866 at 10 s (chance 0.482) |
| Comfort thermal model | trained | ASHRAE Global Thermal Comfort DB II, 150 held-out buildings | sensation MAE 0.837 (PMV alone 1.031) |
| CSI activity | trained, runs on real recorded CSI | NTU-Fi HAR / UT-HAR official test splits | accuracy 0.970 / 0.924, macro-F1 0.969 / 0.889 |
| CSI presence | trained | Wallhack1.8k test recordings | accuracy 1.0 on 330 test windows |
| CSI breathing | signal processing, no training | Intel respiratory CSI | MAE 1.6 bpm on synthetic; empty-vs-sitting confidence AUC 0.56 on real data (weak) |
| Skeleton | synthetic prior per activity class | none (MM-Fi could not be downloaded) | not a model output |
| NILM | trained seq2point x5 | UK-DALE houses 1+5, tested on unseen house 2 | F1 kettle 0.947, fridge 0.880, dishwasher 0.229, microwave 0.220, washing machine 0.164 (offline); kettle 0.831 at the runtime 30 s lag |
| Forecasts | Chronos-Bolt small, zero-shot | Agile prices, Carbon Intensity, IDEAL home 65 demand, 7 held-out days | MASE price 1.42 (naive 1.51), carbon 0.81 (1.20), demand 0.61 (0.91) |
| Planner | real MILP (HiGHS) | real Agile + carbon for 2026-12-04, RC thermal model grounded on IDEAL rooms | savings are model estimates against the baseline schedule |
| Sound events | trained head on YAMNet embeddings, runs in the browser | ESC-50 + FSD50K test clips | clip accuracy 0.62, macro-F1 0.477 |
| Fridge | CLIP zero-shot + public-domain recipes | 10 hand-labelled CC photos | precision 0.516, recall 0.398 |
| Device simulators | synthetic, labelled `synthetic` | `tools/sim-devices/` | |

## Data sources and licences

Details, checksums and download notes: [data/README.md](data/README.md).

| Source | Used for | Licence |
| --- | --- | --- |
| UK-DALE (Kelly & Knottenbelt 2015), Hugging Face mirror | NILM training, twin appliance traces | CC BY 4.0 |
| ASHRAE Global Thermal Comfort Database II (CBE, UC Berkeley) | comfort model | CC0 1.0 (Dryad release) |
| NTU-Fi HAR, UT-HAR (SenseFi distribution) | CSI activity models and replayed recordings | research use |
| Wallhack1.8k (Strohmayer & Kampel) | CSI presence model | CC BY 4.0 |
| Intel Wi-Fi CSI Respiratory Sensing Dataset | breathing validation, still-person CSI | CC BY 4.0 |
| ESC-50 | sound-event head | CC BY-NC 3.0 (per-clip Freesound licences) |
| FSD50K subset | sound-event head, demo clips | CC BY 4.0 (per-clip Freesound licences; demo clip credits in `frontend/public/audio-samples/`) |
| YAMNet weights (tensorflow/models) | audio embeddings | Apache 2.0 |
| OpenAI CLIP, ONNX export by Xenova | fridge ingredients | MIT |
| Public Domain Recipes (ronaldl29) | dish ideas | Unlicense |
| Flickr fridge photos via Openverse | fridge evaluation and camera simulator | CC BY / BY-SA / CC0 (credits in `tools/sim-devices/assets/LICENSES.md`) |
| Octopus Energy API (Agile AGILE-24-10-01, region C) | half-hourly prices | public API |
| Carbon Intensity API (National Grid ESO) | grid carbon | CC BY 4.0 |
| Open-Meteo (ERA5 archive) | outdoor temperature | CC BY 4.0 |
| IDEAL household energy dataset | demand history, room thermal grounding | CC BY 4.0 |
| Chronos-Bolt small (amazon) | forecasts | Apache 2.0 |

## Project structure

```
engine/          Python engine: core + one package per area, tests, artifacts (models, cards, caches)
shared/src/      TypeScript API contract (engine types in shared/src/engine/)
frontend/        React + Vite UI, browser-side audio models, offline replay bundle (public/replay/)
backend/         Cloudflare Worker: static assets and /api/* (Gemini)
firmware/        ESP32 sketches (BLE scanner, CSI node, ESP32-CAM)
tools/           demo_check.py, export-replay/, sim-devices/
ml/              training scripts behind the model cards
data/            dataset notes (raw data is git-ignored)
docs/            SPEC, API, decisions and blockers per area
```

## Demo

Live: https://hackathon.maybaah.com

## Workflow

See [CONTRIBUTING.md](CONTRIBUTING.md).
