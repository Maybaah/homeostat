# Reference repo survey for Homeostat

Method: shallow clones read by Gemini (via the gemini-delegate skill), licenses re-checked against each LICENSE file. No code from the repos was run. All 12 repos exist and were readable. Paths are relative to each repo root. Reuse rule of thumb: MIT/Apache-2.0 can be copied with the notice kept; GPL/AGPL/no-license means reimplement the idea, never copy.

## 1. death34018-hue/AionsHome
- **What it is**: self-hosted AI companion with Home Assistant integration, vision patrol, kitchen inventory, BLE wearable sync and ambient audio. Python FastAPI + aiosqlite, vanilla JS PWA, Android app (Java, BLE, TFLite YAMNet). License: MIT.
- **Ideas**
  - Sound (audio): YAMNet 975 ms windows (15600 samples at 16 kHz), top-1 multi-label winner, mute while TTS plays, rolling 5-min event timeline.
  - ESP32 hardware (fridge vision): `/capture` HTTP polling of an ESP32-CAM with automatic fallback to a phone upload.
  - Fridge vision: evidence-checked kitchen ledger; uncertain LLM changes go to a pending-confirmation queue instead of mutating inventory.
  - Comfort+chat: post-turn "sentinel" updates a structured preference doc with certainty and expiry; hybrid recall score 0.6 cosine + 0.3 keyword + 0.1 importance.
  - LLM routing: MCP client (HTTP/SSE/stdio) converted to OpenAI tool schema; stream safety guard (loop/corruption cutoff).
  - Dev tooling: tests auto-isolate to a temp SQLite DB; WebSocket ping-probe reconnect.
- **Code worth reusing** (MIT, OK to adapt)
  - `aion-chat/camera.py` (512-645): ESP32-CAM `/capture` poller with failover.
  - `aion-chat/kitchen.py`, `aion-chat/kitchen_sentinel.py`: fridge ledger plus quote-grounded verification.
  - `aion-chat/static/ambient-timeline.js`: browser-side rolling sound-event merger.
  - `AionApp/.../SoundScores.java`: YAMNet class mapping logic (port to JS).
  - `aion-chat/static/socket-recovery.js`: WS health probe with backoff.
  - `aion-chat/user_profile_policy.py`: preference lifecycle, expiry, token budget.
  - `aion-chat/stream_safety.py`: streaming validator.

## 2. Gamer92000/echo-dot-assist
- **What it is**: rooted Echo devices turned into local Home Assistant voice satellites (C daemon, wake word, BLE proxy, Wi-Fi motion). License: MIT (kernel modules `src/kmod` GPL-2.0-only; `src/third_party` mixed; `wakealign/` CC-BY-4.0; `testdata/corpus` CC BY-NC).
- **Ideas**
  - Presence (Wi-Fi): normalize RCPI/RSSI per TX rate with a 30 s drift tracker, then median-of-3 + 2 s stddev + hold timer to avoid false motion when the AP changes rate.
  - Presence (BLE): duty-cycled passive BLE scans (30/320 ms) to avoid starving Wi-Fi on a shared radio.
  - Home graph: learn room/door acoustic coupling online from multi-device rounds instead of hardcoding geometry.
  - Audio: 40-mel fixed-point front end plus int8 TFLite interpreter, portable to WASM; BS.1770 LUFS normalizer in JS.
  - ESP32 hardware: Improv BLE Wi-Fi provisioning with button-gated authorization; signed OTA with self-test rollback.
  - Dev tooling: tests run per Linux network namespace.
- **Code worth reusing** (MIT for these files; check NOTICE for third-party dirs)
  - `src/hassmic/wifimotion.c` (73-116): RSSI/RCPI motion detector, port the algorithm to Python for the CSI/RSSI fusion engine.
  - `web/loudness.js`: pure JS LUFS meter and limiter.
  - `src/hassmic/micend.c`: talker-relative RMS end-of-speech detector.
  - `tools/arbsim.py`: multi-room simulator, a template for our demo simulator.
  - `src/hassmic/improv.c`: state machine reference for the ESP32 setup flow.

## 3. RoDTOX/smart-home-heating
- **What it is**: autonomous multi-zone underfloor heating on ESP32 (passive Xiaomi BLE room sensors, 4 relays) with a React 19 + Vite 6 + Tailwind 4 PWA and an Express server using Gemini chat/voice tools. Closest stack match to ours. License: none found (README claims MIT but there is no LICENSE file; vendored libs MIT/Apache-2.0). Treat as reference only, do not copy.
- **Ideas**
  - Presence (BLE): zero-heap-growth passive NimBLE observer decoding PVVX/BTHome v2 adverts with RSSI plausibility filters.
  - Home graph: rooms as typed zones carrying relay pins, BLE MAC, emitter inertia (floor 3.5 h vs radiator 45 min), solar-gain flag.
  - Energy: learned TPI duty table per outdoor-temperature band, EMA heat-up rate with pre-heat lead, solar throttle, Magnus-based window guard.
  - Comfort+chat: RH-based comfort offset (0..0.5 C at RH >= 60%); chat tools that read a telemetry snapshot before changing targets.
  - LLM routing: Gemini model fallback cascade on 404/429/5xx/25 s timeout, 5-round tool loop, Gemini Live audio WS bridge.
  - Audio: WebAudio 16 kHz PCM16 mic capture with RMS metering.
  - UI: simulator mode (1x/10x/60x time) alongside live data, SVG charts without a chart library.
  - Hardware: single SafetySupervisor with pure host-testable logic.
- **Code worth reusing** (no license: read and reimplement only)
  - `webapp/engine/assistantTools.ts`: typed tool schemas, snapshot builder, validated dispatcher.
  - `server.ts` (127-373) and `webapp/components/AssistantDrawer.tsx`: Gemini fallback cascade and PCM mic capture.
  - `src/BleSensorScanner.cpp`, `src/SafetySupervisor.cpp`, `src/HumidityComp.cpp`, `src/SmartWindow.cpp`.

## 4. shift2076-creator/KotiBot
- **What it is**: self-hosted Flask smart-home hub for Tapo plugs, Matter, Android cameras and security rules. Python 3.11, Flask, vanilla JS. License: GPL-3.0-only (copyleft, do not copy into a non-GPL project).
- **Ideas**
  - NILM/energy: asynchronous smart-plug power/kWh polling with a throttle cache that merges partial failures with last-good readings (a cheap "ground truth" for NILM demos).
  - Energy/actuation: per-device FIFO command queue with version checks so the optimizer and UI never race.
  - Presence (BLE): `bluetoothctl scan on --timeout` on BlueZ 5.82+, parse per-MAC RSSI; Matter OccupancySensing cluster normalization.
  - Audio: `getUserMedia` with echoCancellation/noiseSuppression/autoGainControl and a 150 ms bare-audio fallback on Overconstrained/NotReadable errors.
  - Fridge vision: camera frame pre-filter with magic bytes, 16 MP bomb guard and 64x36 grayscale pixel-diff motion gate before calling a VLM.
  - UI: SSE client with 25 s stale watchdog and 10 s polling fallback.
- **Code worth reusing**: GPL, so patterns only.
  - `subsystems/voice/static/js/voice-actions.js` (mic constraints fallback).
  - `subsystems/client-android-home/client_android_home_telemetry.py` (113-164, frame gate).
  - `static/js/dashboard-api.js` (1527-1628, SSE plus polling fallback).
  - `subsystems/client-tapo/tapo_energy.py`.

## 5. meetsanctum/sanctum
- **What it is**: local-first smart-home platform (pre-alpha): TypeScript pnpm/Turbo monorepo, Fastify + Drizzle/SQLite, React 19 + Vite + Tailwind 4 + shadcn/Radix (Electron shell), containerized drivers, MCP connector. Same UI stack as ours. License: AGPL-3.0-only for `apps/*` and root; Apache-2.0 for `packages/*` and `catalog/apps/*`.
- **Ideas**
  - Home graph: Home -> Floors -> Rooms plus many-to-many Zones, with a materialized per-place sensing table and desired-vs-observed device sync.
  - Presence: per-place answering/active/quietSince state that survives restarts; ESPHome motion/occupancy/presence folded into one contract.
  - Comfort: smoothstep circadian target curves plus "who last set it" manual-override pause detection.
  - Energy: time-weighted 5-min/hourly rollups for sparse change-only logs.
  - LLM routing: regex template matcher before the LLM fallback; deterministic tool sort for prompt caching; home data framed as non-instructions; 1 h per-agent undo stack.
  - UI: zero-dependency SVG charts (line, band timeline), canvas waveform, `data-effects="reduced"` mode for weak displays.
  - Dev tooling: live-LLM eval suite with baseline diffs.
- **Code worth reusing**
  - Apache-2.0 (OK): `packages/ui-sdk/src/charts/line.tsx`, `packages/ui-sdk/src/charts/band.tsx` (occupancy/HVAC bands), `packages/ui-sdk/src/wave/wave.tsx` (mic level), `catalog/apps/natural-light/src/curve.ts`, `catalog/apps/assistant/src/matching.ts`, `catalog/apps/assistant/src/model.ts`, `catalog/apps/esphome/src/entities.ts`.
  - AGPL (patterns only): `apps/core/src/devices/motion.ts`, `apps/core/src/history/statistics.ts`, `apps/core/eval/assistant.eval.ts`.

## 6. damir-lebedev/smart-home-esp32
- **What it is**: cloud-free ESP32-C3 firmware (relay + WS2812) with one NVS-configured image, UDP peer discovery, embedded web UI, encrypted ESP-NOW Wi-Fi sharing and fleet OTA. PlatformIO, Arduino, C++. License: MIT.
- **Ideas**
  - ESP32 setup flow: zero-touch onboarding via ESP-NOW channel-sweep HELLO, X25519 + AES-256-GCM credential sharing, blink-to-identify, fallback setup AP.
  - Firmware: non-destructive AP fallback with 3-min retry and readable Wi-Fi disconnect reasons; task watchdog suspended during OTA; OTA served from the inactive flash slot.
  - Home graph: room-named nodes announced by UDP JSON broadcast, `<room>.local` mDNS with MAC-suffix collision fallback; uniform `/status`, `/settings`, `/modules` JSON.
  - Sensors roadmap: auto-detect I2C/UART sensors and LD2410 presence radar.
  - UI: optimistic toggles with rollback, throttled sliders, WebSocket push plus visibility-aware polling.
- **Code worth reusing** (MIT)
  - `src/provision.cpp`: ESP-NOW credential sharing and identify blink.
  - `src/net_setup.cpp` (25-44, 359-456, 511-549): AP fallback and Wi-Fi failure decoding.
  - `src/discovery.cpp`, `src/mdns_name.cpp` (Cyrillic-to-ASCII hostnames).
  - `src/health.cpp`, `src/ws_events.cpp`, `partitions.csv` (4 MB dual-OTA table).

## 7. KilimcininKorOglu/cli-tweaks
- **What it is**: Claude Code / Factory Droid hooks, skills and settings templates (Python stdlib, Markdown). License: MIT.
- Not relevant to the product: it contains no IoT, ML, firmware or web app code. Dev tooling only.
- **Ideas**
  - Dev tooling: `claude/hooks/git-protect.py` (blocks git add/commit of gitignored paths), `claude/hooks/notify.py` (cross-platform desktop notify), `claude/hooks/memory-reinject.py` (re-inject standing rules every N prompts).
  - Fridge vision: upload-security checklist in `claude/skills/bug-report/subcommands/upload-security.md` (magic bytes, decompression-bomb cap, EXIF strip) applies to fridge photos.
  - Comfort audit: `claude/skills/add-log/reference/log-schema-sql.sql` has audit rows with old/new values, usable for preference-change history.
- **Code worth reusing** (MIT): the hook scripts above, as-is, if the team wants guardrails for AI-assisted work. Low priority for the demo.

## 8. FastyBird/smart-panel
- **What it is**: modular self-hosted smart-home hub with automation engine and touchscreen UI. NestJS 11, TypeORM/SQLite, Socket.IO, MCP, Vue 3 admin, Flutter display. License: Apache-2.0.
- **Ideas**
  - Home graph: room/zone parent-child tree with a contribution planner that suppresses raw sensors covered by a virtual aggregate (no double-averaging).
  - Comfort: presets (comfort/eco/away) separate from manual setpoints and bounded temporary overrides; the habit learner ignores automation-origin writes (so the system does not learn from itself).
  - Comfort: open-window detection from a rolling linear-regression temperature slope (no contact sensor).
  - Energy: cumulative kWh to 5-min delta converter handling resets/out-of-order; exclusive meter-claim registry (no double counting for NILM-split loads).
  - LLM routing: deterministic 4-char base62 short IDs instead of UUIDs in prompts, per-utterance tool pre-filter and space-scoped context.
  - Fridge vision: snapshot cache with in-flight coalescing and failure backoff.
  - UI: 4-state optimistic control machine (IDLE/PENDING/SETTLING/MIXED) with TTL-bounded WebSocket intents.
  - Dev tooling: YAML home scenarios with thermal behaviour for simulation.
- **Code worth reusing** (Apache-2.0, OK with notice)
  - `apps/backend/src/plugins/devices-virtual/services/virtual-window-trend.utils.ts`
  - `apps/backend/src/plugins/devices-virtual/services/virtual-thermostat-comfort.utils.ts`
  - `apps/backend/src/modules/energy/services/delta-computation.service.ts`
  - `apps/backend/src/modules/tools/services/short-id-mapping.service.ts`
  - `apps/backend/src/modules/automations/tracker/state-tracker.ts`
  - `apps/backend/src/modules/cameras/services/camera-snapshot.service.ts`
  - `apps/backend/src/modules/buddy/services/action-observer.service.ts`
  All TypeScript; our engine is Python, so port the logic (small pure functions).

## 9. RyoyaYahagi/smart-home-walk
- **What it is**: browser 3D first-person walkthrough of a 4-room smart apartment with 6 virtual devices. Static HTML/JS, Three.js r128, no backend. License: MIT.
- **Ideas**
  - UI: inline SVG floorplan minimap with room highlight, doorway markers, dashed sensor zones that turn amber on trigger, occupant heading cone.
  - Presence: 3 s off-delay hold timer with exponential fade to debounce noisy occupancy, with detection-zone overlays (good for a demo visualization).
  - Comfort: hysteresis deadband (45% ON / 55% OFF humidity) plus time-of-day targets.
  - Dev tooling: debounced localStorage snapshot with clamping and JSON export/reset for reproducible demos.
- **Code worth reusing** (MIT): `index.html` (68-102) SVG minimap; `style.css` time-of-day theme tokens; `app.js` (1637-1718) hysteresis/hold-timer simulation; `app.js` (1946-2069) persistence helpers. The 3D scene (`app.js` 235-1561) only matters if we add a 3D twin.

## 10. NVIDIA/Personal-AI-Router
- **What it is**: LAN inference router (12 Go services, mDNS, pinned mTLS) with an Electron + React 19 + Vite 6 + Tailwind 4 + Zustand desktop UI. License: Apache-2.0.
- Mostly not relevant (no BLE, NILM, audio, ESP32); valuable for the routing logic and the dashboard patterns.
- **Ideas**
  - LLM routing: commit-at-first-byte streaming failover (peek the first upstream byte, fail over on 404/429/5xx); useful for our Worker's Gemini model fallback.
  - Presence/comfort smoothing: EWMA (alpha 0.35) plus asymmetric hysteresis bands and 10 s freshness decay (stale reads as neutral); transferable to noisy room-state signals.
  - UI: zero-dependency SVG line chart, radial gauge, and a live Bezier connection overlay between nodes (matches room-to-actuator flow views).
  - UI state: Zustand ring-buffer metrics store (rejects out-of-order timestamps) and a pending-actions store with safety-net timeouts.
  - Dev tooling: SPDX header gate, Knip dead-code gate, Vitest setup blocking non-loopback HTTP.
- **Code worth reusing** (Apache-2.0, keep NOTICE/headers)
  - `desktop/src/ui/stores/metrics.store.ts`, `desktop/src/ui/stores/pending-actions.store.ts`
  - `desktop/src/ui/components/SvgLineChart.tsx`, `desktop/src/ui/components/GpuRadialChartSvg.tsx`, `desktop/src/ui/components/Workloads/WorkloadNodeConnections.tsx`
  - `services/nvpair-job-scheduler/telemetry.go` (EWMA + hysteresis; port to Python)
  - `desktop/tests/fixtures/isolation.ts`

## 11. homeassistant-ai/ha-mcp
- **What it is**: Home Assistant MCP server with 87 tools over REST/WebSocket. Python 3.14, FastMCP, Starlette, Pydantic. License: MIT.
- **Ideas**
  - LLM tools: BM25 tool search with read/write/delete capability proxies so small models see few tools; compact one-line parameter signatures.
  - LLM safety: policy rules plus a human-approval queue bound to a sha256 of canonical args with one-shot claim (a good guard for actuator commands from chat).
  - LLM robustness: coercion of stringified JSON tool args; typed error codes with recovery suggestions for self-correction.
  - Actuation: register-before-dispatch event waiters that confirm a device really settled, with polling fallback.
  - Home graph: pure floor -> area -> device -> entity placement resolver that rejects cycles; BM25 + typo fallback to resolve "the kitchen lamp".
  - Energy: pure-stdlib time-per-state duration aggregator.
  - Fridge vision: stdlib JPEG/PNG header dimension parser and payload byte cap before sending to a VLM.
- **Code worth reusing** (MIT)
  - `src/ha_mcp/utils/fuzzy_search.py`, `src/ha_mcp/tools/coercion.py`, `src/ha_mcp/errors.py`
  - `src/ha_mcp/policy/approval_queue.py`, `src/ha_mcp/policy/evaluator.py`
  - `src/ha_mcp/tools/ws_waiters.py`, `src/ha_mcp/utils/device_registry_semantics.py`
  - `src/ha_mcp/history_summary.py`, `src/ha_mcp/image_info.py`

## 12. jasminsathupati/smartdocs-invoice-checker
- **What it is**: invoice-extraction prototype: React 19 + Vite, Express + Multer, Gemini REST in JSON mode. License: none found (no LICENSE, `private: true`), so reference only.
- Not relevant to the home model because it is a single-endpoint document demo. Its one useful pattern is the fridge-photo path.
- **Ideas**
  - Fridge vision: in-memory upload with MIME allowlist and 10 MB cap, base64 `inline_data`, `responseMimeType: application/json`, and "null when uncertain" prompting.
  - UI: AI-extracted JSON hydrated into editable rows with warning banners so a human confirms before saving (fridge item list).
  - LLM: explicit 502 on non-2xx or empty `candidates[0].content.parts[0].text`.
- **Code**: `server/index.js` (14-138) and `src/App.jsx` (55-140) as a pattern only; our Worker should reimplement it.

---

## Licence summary
| Repo | Licence | Copy code? |
|---|---|---|
| AionsHome | MIT | yes |
| echo-dot-assist | MIT (mixed third-party dirs) | yes for `src/hassmic`, `web` |
| smart-home-heating | none found | no |
| KotiBot | GPL-3.0-only | no, patterns only |
| sanctum | AGPL-3.0-only / Apache-2.0 (`packages`, `catalog/apps`) | Apache parts only |
| smart-home-esp32 | MIT | yes |
| cli-tweaks | MIT | yes |
| smart-panel | Apache-2.0 | yes |
| smart-home-walk | MIT | yes |
| Personal-AI-Router | Apache-2.0 | yes |
| ha-mcp | MIT | yes |
| smartdocs-invoice-checker | none found | no |

## Top 15 takeaways (ranked for a jury demo)
1. **Wi-Fi presence demo signal**: port the per-rate RSSI normalization + median-of-3 + stddev + hold timer from `echo-dot-assist/src/hassmic/wifimotion.c` into the FastAPI presence module; it gives a believable "no new sensors" motion stream.
2. **Floorplan with live sensor zones**: copy `smart-home-walk/index.html` (68-102) SVG minimap (room rects, amber dashed sensor zones, occupant dot) as the home-graph view, with the 3 s hold timer from `app.js` (1308-1361).
3. **Chat comfort calibration with safe tools**: model the "I'm too cold" flow on `smart-home-heating/webapp/engine/assistantTools.ts` (read snapshot, then bounded setpoint change); reimplement, since it has no license.
4. **Gemini fallback cascade in the Worker**: retry on 404/429/5xx/25 s timeout across models, as in `smart-home-heating/server.ts` (127-169) and PAIR's commit-at-first-byte rule (`services/nvpair-proxy/proxy.go`).
5. **Browser sound classifier**: run YAMNet-style 975 ms windows, top-1 winner, mute during TTS, and a 5-min event timeline (`AionsHome/aion-chat/static/ambient-timeline.js`, `SoundScores.java`); draw the level with sanctum's `packages/ui-sdk/src/wave/wave.tsx`.
6. **Fridge photo endpoint**: ESP32-CAM served over HTTP GET `/capture` with failover (`AionsHome/aion-chat/camera.py` 512-645); send as base64 `inline_data` with `responseMimeType: application/json` and null-on-uncertain (`smartdocs-invoice-checker/server/index.js`, pattern only); show editable rows for confirmation.
7. **Fridge safety gate**: reject non-JPEG by magic bytes, cap size, and read dimensions with `ha-mcp/src/ha_mcp/image_info.py` before calling the VLM; stage uncertain items in a pending queue (`AionsHome/aion-chat/kitchen_sentinel.py`).
8. **Charts without a library**: reuse sanctum `charts/line.tsx` and `charts/band.tsx` (Apache-2.0) for energy/CO2 timelines and room-occupancy bands; add PAIR's radial gauge for comfort scores.
9. **Open-window and learned-habit tricks**: port `smart-panel/.../virtual-window-trend.utils.ts` (slope-based open-window detection) and its rule of ignoring automation-origin writes when learning preferences.
10. **Fair conflict presets**: adopt smart-panel's comfort/eco/away presets plus bounded temporary overrides (`virtual-thermostat-comfort.utils.ts`) as the per-person preference layer the conflict resolver arbitrates.
11. **Energy ledger for NILM**: use `smart-panel/.../delta-computation.service.ts` (kWh to 5-min deltas, reset-safe) and its exclusive meter-claim idea so disaggregated loads never double count.
12. **ESP32 setup flow**: copy blink-to-identify, AP fallback with 3-min retry and readable Wi-Fi fail reasons from `smart-home-esp32/src/provision.cpp` and `src/net_setup.cpp`; use its `partitions.csv` for dual-OTA.
13. **Tool safety for actuators**: add `ha-mcp`'s approval queue bound to args hash (`policy/approval_queue.py`) and JSON-string coercion (`tools/coercion.py`) so a mis-parsed LLM call cannot flip the thermostat.
14. **Room name resolution**: use `ha-mcp/src/ha_mcp/utils/fuzzy_search.py` (BM25 + typo fallback) so chat and voice can say "bedroom lamp" against our room graph, with smart-panel's 4-char short IDs to keep prompts small.
15. **Smooth noisy room state**: apply PAIR's EWMA (alpha 0.35) + asymmetric hysteresis + stale-is-neutral decay (`services/nvpair-job-scheduler/telemetry.go`) to people count and temperature before the MILP, and stage a 1x/10x/60x simulator toggle as in `smart-home-heating/webapp/App.tsx` so the demo never depends on live hardware.
