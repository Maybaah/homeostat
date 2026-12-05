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
