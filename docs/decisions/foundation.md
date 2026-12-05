# Foundation decisions

- WS messages carry one named payload field (`{type:"tick", tick}`, `{type:"trace", event}`, `{type:"csi.window", window}`, ...): uniform shape for pydantic and TS narrowing.
- Added WS messages `modules` and `intelligence` (on change) beyond the spec table: the Processes view and the skills ladder need live updates without a full snapshot.
- Added `shared/src/engine/twin.ts` for twin request/response and `PersonTruth`: the twin is foundation-owned and fits no other area file.
- `Edge` has an `id` (`a~b`, sorted) so edges can be deleted by id.
- Engine health type is `EngineHealthResponse` because `HealthResponse` already exists for the Worker in `shared/src/http.ts`.
- People CRUD (`/engine/people`) lives in the home router (foundation) because people are part of `HomeState`; comfort owns `/feedback` and `/comfort`.
