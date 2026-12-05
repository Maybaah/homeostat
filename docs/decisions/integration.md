# Integration decisions

## Whole-engine suite

- Several areas ship a `tests/<area>/test_plugin.py`; with pytest's default `prepend` import mode the basenames
  collide and collection stops. Both `pytest.ini` (repo root) and `engine/pyproject.toml` now set
  `--import-mode=importlib`, so every area keeps its own file name.
- Ruff: the remaining issues were long lines (E501) in audio, csi, nilm, fridge and one `zip()` without `strict=`.
  The affected files were run through `ruff format` and long string literals split; no logic changed.
- `shared/src/engine/presence.ts` and `csi.ts` both exported `CsiHint` (presence's copy was unused), which broke
  `tsc` for shared, backend and frontend. Presence's type is renamed `PresenceCsiHint`; the csi one is canonical.

## Demo date: one source of truth

- The twin clock defaulted to 2025-11-18 while the energy cache (Agile, Carbon Intensity, weather) is for
  2026-12-04. `engine/homeostat/core/demo.py` now holds `DEMO_DAY = "2026-12-04"`; the engine's default clock day
  and `energy.market` both import it. 2026-12-04 is a Friday, still a weekday for the twin's seeded schedule.
  `HOMEOSTAT_DAY` still overrides the clock.

## Agile unit-rate sanity check (31.7-95.2 p/kWh on the demo day)

- Cached raw response `engine/artifacts/energy/market/agile.json`: product `AGILE-24-10-01` ("Agile Octopus
  October 2024 v1", the current Agile import product), tariff `E-1R-AGILE-24-10-01-C` (region C, London),
  `standard-unit-rates`, 1392 half-hours from 2026-11-06 to 2026-12-05.
- The parser reads `value_inc_vat` (pence per kWh including VAT, Octopus API convention). In this response
  `value_exc_vat == value_inc_vat` for all 1392 rows; that is how the API returns it, not a parsing artefact.
- Re-fetched 2026-12-04 00:00-03:00 live from the API on integration day: identical values (40.06, 43.31, 42.10,
  39.94, 40.50, 39.28). Over the 28-day context the range is 23.7-95.2 p/kWh (mean 39.2); the demo day is a
  high-priced winter day with a 16:00-19:00 peak near 90 p/kWh, under the product's 100 p cap.
- Conclusion: no unit or parsing error; the numbers are genuine. Nothing changed.

## Applied energy plan drives the home

- `home.automation` asks `engine.service("energy").heating_setpoint(room)` for every heating output. With an applied
  plan, an unoccupied room (or a room without presence + temperature sensing) follows the plan's half-hour
  on/off and target (the RC model's predicted end-of-slot temperature); the actuation trace lists the plan's trace
  id in `causes`. An occupied room with the `heat_occupied` skill keeps the comfort decision (spec: comfort wins
  when someone is there). If someone is heading to an empty room and their comfort target is above the plan's,
  pre-heating wins and both the plan and the presence traces are causes.
- Flexible loads were already started by the energy plugin at their planned slot through `twin.trigger`, traced with
  the plan as cause; `tests/energy/test_plan_drives_home.py` now covers both paths.

## Presence after twin jumps and teleports

- A scenario jump, seek, twin reset or mode switch now emits `twin.jump` (or `twin.reset` / `mode.changed`); presence
  treats it as a discontinuity: evidence builder, simulator state, pending hints and cached CSI hints are rebuilt and
  every filter restarts from a flat prior, so only evidence after the jump decides the room. `POST /twin/move` emits
  `twin.moved` and restarts only that person's filter. The filter is told that a discontinuity happened, never where
  the person is.
- The transition matrix now mixes in a teleport mass of `1 - exp(-dt / 600 s)` (about 1.7e-3 per second, spread over
  all states) instead of a fixed 1e-6, so strong contradicting evidence recovers within seconds even without a reset.
  `away` stays connected to the hall (entry rooms). A one-second step still puts < 2e-3 mass on non-adjacent rooms.
- Tests: `tests/presence/test_discontinuity.py` (belief == truth within 10 s of twin time after `light-conflict`,
  `hoodie-day`, `kettle`, `empty-house`; `twin/move` followed within 5 s; teleport mass from the hall to `away`).

## Presence default = best configuration

- Before (card from the presence agent): all six 0.903 room accuracy vs ble+motion+csi 0.958. The jointly fitted
  weights (objective half room accuracy, half change-window accuracy) over-trusted thermal and nilm (2.25), buying
  change-window accuracy with stationary errors.
- Fix (`presence/eval.py::fit_non_degrading`), all on the calibration day (seed 101), test day untouched: (1) every
  subset of size 1-3 plus all six at the scaled single-method weights, the most accurate one is the core; (2) each
  method outside the core is added alone at tempering factors 0.05-1.0 and keeps the best-objective factor among those
  that do not lower core accuracy, else weight 0; (3) the combined config is confirmed against the core.
- Re-run (`uv run --project engine python -m homeostat.presence.eval --source twin`, 505 s) with the new teleport
  transition model: default hybrid (all six, weights ble 1.275, thermal 0.30, motion 1.275, csi 0.85, nilm 1.275,
  audio 0.85) 0.954, best subset ble+motion+csi 0.944, best pair ble+motion 0.921, ble alone 0.796. The before/after
  numbers are not strictly comparable: the teleport mass added for jump recovery changes every row (singles drop,
  e.g. ble 0.881 -> 0.796, because the filter now accepts non-adjacent moves); the requirement (default >= best
  subset on the held-out day) holds in one consistent run. Attempts used: 1.

## Gemini paths against the deployed Worker

No local Gemini key exists, so both Gemini paths were run against the team's deployed Worker
(https://hackathon.maybaah.com, `gemini-3.8-flash`, same `/api/json` route as `main`) with invented phrases and the
bundled CC fridge photos. 10 Worker requests in total: 2 direct diagnostics, then 1 health probe and 7 `/api/json` calls
from the engine (port 8045). No Worker change or deploy was needed.

Root causes (both hidden by the mocked Worker):
- Feedback parser: `httpx` timeout of 4 s, while Gemini answered in 2-13 s. The `ReadTimeout` sent the parser into a 60 s
  back-off and the deterministic parser, and the route dropped the fallback note, so the client only saw "no
  temperature, light or volume request found".
- Fridge: a 45 s timeout; a slow answer raised `httpx.ReadTimeout`, whose `str()` is empty, so the note read
  "Gemini failed ()" and `path=gemini` returned a bare 503 although a local result existed.
- The request shape matched `JsonRequest`/`Attachment`, and the deployed Worker accepted the old schemas, but neither
  set `additionalProperties: false` as the contract requires.

Changes: shared `homeostat/worker.py` (health probe cached 300 s when keyed, 30 s when not, 5 s connect timeout for
https; `describe()` gives exception type, HTTP status and the first 200 chars of the body); parser timeout 30 s, fridge
90 s; strict schemas; parser answers are validated case-insensitively (`Temperature` -> `temperature`, `more`/`less` or
`1`/`-1`) and fall back to the deterministic parser when Gemini sees no request, answers outside the enums or reports
confidence below 0.5; fridge images are downscaled to at most 1024 px JPEG; a Gemini answer with no items falls back;
`path=gemini` failures return the local result with the note (503 only when no local recogniser exists); the feedback
response carries `intent.parser` and `parserNote`, and the 4xx detail includes the note.

Feedback (`POST /engine/feedback`), all parsed by Gemini, preference ideals from the learn traces:

| Speaker | Text | Intent | Latency | Ideal change |
|---|---|---|---|---|
| ava | my hands are going numb in here, could you sort that out a little? | ava temperature +1 x0.5 | 3.1 s | 18.0 -> 18.3 C |
| ava | I keep squinting at my screen in here | ava light -1 x1 | 1.9 s | 86.4 -> 71.6 % |
| ben | I can't hear myself think with that music on | ben volume -1 x2 | 3.3 s | 10.0 -> 2.0 % |
| ava | cleo looks like she's about to turn into an icicle over there | cleo temperature +1 x2 | 2.0 s | 23.6 -> 24.9 C |
| ben | it's not exactly toasty in here | ben temperature +1 x1 | 2.7 s | 20.3 -> 21.0 C |

The deterministic parser would have rejected rows 1, 2, 4 and 5 and read row 3 as "volume up" (`can't hear`).

Fridge (`POST /engine/fridge/analyze?path=gemini`):
- fridge-01.jpg, 10.1 s: jam, hot sauce, sauce, juice, eggs, butter, bread; dishes Classic French Toast, Jam Toast,
  Spicy Scrambled Eggs.
- fridge-03.jpg, 9.3 s: strawberries, raspberries, fruit juice, hazelnut spread, lemon; dishes Berry Smoothie Bowl,
  Strawberry Hazelnut Crepes.

Dead Worker (`HOMEOSTAT_WORKER_URL=http://127.0.0.1:9`): "I'm too cold" -> deterministic, note "Gemini not used: Worker
unreachable at http://127.0.0.1:9 (ConnectError: All connection attempts failed); used the deterministic parser"; the
numb-hands phrase -> 400 whose detail carries the same note; fridge-05 `path=gemini` -> 200 `local-clip` (11 items, 5
dishes) with the same "Gemini not used" note.

## Claude CLI provider

Requested by the user on the morning of 2026-12-05: Claude through the headless Claude Code CLI (2.1.336) is the first
provider for both LLM paths, Gemini through the Worker second, local third (`HOMEOSTAT_LLM`, `path=claude`).

Command (prompt and image go on stdin as one stream-json user message, base64 image block for photos; cwd is a fresh
empty temp directory; executable from `shutil.which("claude")` or `HOMEOSTAT_CLAUDE_BIN`, no shell):

```
claude -p --safe-mode --setting-sources "" --strict-mcp-config --disable-slash-commands --no-session-persistence
  --tools "" --model haiku|sonnet --max-turns 2 --input-format stream-json --output-format stream-json --verbose
  --include-hook-events --json-schema <schema> --system-prompt <system>
```

- `--bare` would skip hooks and plugins too but only accepts `ANTHROPIC_API_KEY` (no OAuth login), so it cannot use
  the subscription; `--safe-mode` disables CLAUDE.md, skills, user plugins, hooks and MCP servers and keeps the login.
- `--input-format stream-json` requires `--output-format stream-json`; plain `json` output was used for the first
  text-only test and gives the same `result` event.
- `--json-schema` makes the model answer through a `StructuredOutput` tool, so it needs 2 turns (`--max-turns 1` would
  stop before the answer); the answer is `structured_output` on the `result` event.
- Verified in the init event of real runs: tools `["StructuredOutput"]`, `mcp_servers: []`, no skills or slash
  commands, only the CLI's own `@builtin` plugins, no hook events. The engine rejects an answer with a non-JSON line,
  a hook event, another tool, an MCP server or a non-builtin plugin; a non-JSON answer is retried once.

Calls: 10 CLI calls in total (2 to find the flags, 1 startup probe, 5 feedback, 2 photos; unit tests use a fake
runner, tests and `tools/demo_check.py` run with `HOMEOSTAT_LLM=local`). Worker requests for the fall-through check: 3
(13 in total with the Gemini section).

Feedback via Claude (`claude-haiku-5-5`), engine on port 8045, next to Gemini from the section above:

| Text | Claude intent | Claude | Gemini intent | Gemini |
|---|---|---|---|---|
| my hands are going numb in here, could you sort that out a little? (ava) | ava temperature +1 x0.5, ideal 18.0 -> 18.2 C | 3.5 s | ava temperature +1 x0.5 | 3.1 s |
| I keep squinting at my screen in here (ava) | ava light -1 x1, 86.4 -> 71.6 % | 3.5 s | ava light -1 x1 | 1.9 s |
| I can't hear myself think with that music on (ben) | ben volume -1 x1, 10.0 -> 7.0 % | 3.6 s | ben volume -1 x2 | 3.3 s |
| cleo looks like she's about to turn into an icicle over there (ava) | cleo temperature +1 x2, 23.6 -> 24.9 C | 4.0 s | cleo temperature +1 x2 | 2.0 s |
| it's not exactly toasty in here (ben) | ben temperature +1 x0.5, 20.4 -> 20.6 C | 3.5 s | ben temperature +1 x1 | 2.7 s |

Fridge via Claude (`claude-sonnet-5-5`, `path=auto`):
- fridge-01.jpg, 8.7 s: jam jars, cooking sauce, hot sauce, juice jug, malt beverage bottle, leftovers in containers,
  eggs, margarine, bread, salad dressing; dishes Egg sandwich with hot sauce, Jam toast, Scrambled eggs with
  leftovers, Glazed sauce chicken, French toast (Gemini: 7 items, 3 dishes, 10.1 s).
- fridge-03.jpg, 9.5 s: lychee juice carton, cherry tomatoes, strawberries, lemon, butter or cheese block, jar of
  preserves, bottled water, beer bottles, grapes, red berries in tray, ketchup, milk or dairy carton; dishes Tomato
  Lemon Salad, Berry Fruit Salad, Lychee Berry Smoothie, Tomato Butter Toast (Gemini: 5 items, 2 dishes, 9.3 s).
  Claude names items more literally ("jam jars", "juice jug") and lists more of them at lower confidence.

Fall-through (`HOMEOSTAT_CLAUDE_BIN` pointing at a missing file, Worker = deployed): the numb-hands phrase went to
Gemini (3.9 s, same intent) with note "Claude not used: claude CLI not found (...)"; fridge-05 `path=auto` went to
Gemini (8 items, 43.1 s: a slow Gemini answer, which the old 45 s timeout would have cut); fridge-06 `path=claude`
returned `local-clip` with "Claude not used: claude CLI not found (...); used the local model".
