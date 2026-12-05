# Foundation decisions

- WS messages carry one named payload field (`{type:"tick", tick}`, `{type:"trace", event}`, `{type:"csi.window", window}`, ...): uniform shape for pydantic and TS narrowing.
- Added WS messages `modules` and `intelligence` (on change) beyond the spec table: the Processes view and the skills ladder need live updates without a full snapshot.
- Added `shared/src/engine/twin.ts` for twin request/response and `PersonTruth`: the twin is foundation-owned and fits no other area file.
- `Edge` has an `id` (`a~b`, sorted) so edges can be deleted by id.
- Engine health type is `EngineHealthResponse` because `HealthResponse` already exists for the Worker in `shared/src/http.ts`.
- People CRUD (`/engine/people`) lives in the home router (foundation) because people are part of `HomeState`; comfort owns `/feedback` and `/comfort`.
- Demo day is Tuesday 2025-11-18 (`HOMEOSTAT_DAY`): a past winter weekday, so Agile prices and carbon intensity exist and heating matters.
- LoadProfileGenerator was not run: pylpg drives the LPG Windows executable, which would mean executing downloaded code (SPEC 5 forbids it). The twin uses an own activity-chain simulator in the LPG style (seeded jitter, walking along the room graph), labelled `synthetic` "Homeostat activity-chain simulator".
- The spec fixes 7 rooms but three housemates: Ava and Cleo share the bedroom (twin beds), Ben sleeps in the study (box room with a sofa bed, he also works there).
- People outside the house have `truth.room = "away"`; the presence stub also uses `"away"` (and `"unknown"` with no enabled method). The real presence plugin should keep these two ids.
- Twin physics (room temperature RC, daylight lux, humidity, noise, room power) is a simple labelled model inside the twin; it feeds the `synthetic` "twin sensor" inputs. Energy may replace the thermal part later through a service.
- Twin sounds are emitted only for kettle boil, door slams, washing done, leaks and falls; normal tap use emits water flow but no "running water" sound, so the leak alert is not triggered by every tap.
- Skills require their method to be enabled (`PATCH /presence/methods`), so switching a method off visibly removes skills and lowers Room IQ.
- Room IQ = 100 x (unlocked weight / total weight) x (0.6 + 0.4 x calibration), calibration = 1 - exp(-observations/400); observations grow only in rooms with a sensing input.
- Without the heat_occupied skill a radiator runs a plain timer (06:30-08:30, 17:00-22:30) so a dumb room still behaves like a normal house; with no outputs a bare room does nothing.
- Bedtime heuristic: if presence gives no activity, an occupant in their own bedroom between 23:15 and 06:30 counts as asleep (lights stay off).
- Manual output changes (`PATCH /home/outputs/{id}`) switch the output to `mode: "manual"`; automation skips it until mode is set back to `auto`.
- Default preset at startup is `uk-terrace` (`HOMEOSTAT_PRESET`), so the demo is alive on first load.
- `npm run dev` runs concurrently without `-k`: the page must work with only engine + Vite, so a Worker that exits (no Gemini key) must not take the engine and Vite down.
- Root `pytest.ini` sets `testpaths = engine/tests` and skips `data/`: `uv run --project engine pytest` runs from the repo root, where pytest would otherwise collect test files inside downloaded datasets (executing downloaded code). Closer `[tool.pytest.ini_options]` in `ml/*` projects still win for their own runs.

## LPG day

- Searched (12 min, 18 MB) for published LoadProfileGenerator output to drive the twin day: per-person actions and/or per-device profiles for a 3+ adult household at 1 minute. None usable, so outcome "nothing": no code changed, the twin day stays `synthetic` and `HOMEOSTAT_TWIN_DAY` was not added. Sources and reasons in `docs/blockers/foundation.md`.
- Closest finds: the LPG site's 2016 example results (CHR14, 3 adults, 1-minute but household totals only, statistics only as charts in a PDF) and a GitHub thesis repo with a CHS01 per-device run (no licence, Git LFS, no actions). Neither gives who does what when.
- The statistics fallback was not taken: deriving activity start times from household water and power draws would be guesswork, not LPG activity statistics.
- Nothing was executed from any download; files were only listed or parsed (zip directory, CSV header, PDF text).
