# Comfort blockers and skipped items

- Not built (skipped for time): comfort/eco/away presets with temporary overrides; persistence of preference vectors and the fairness ledger across engine restarts (in memory only); learning from manual output overrides.
- Worker/Gemini parser path only tested with a mocked Worker; the live Worker was not running during the smoke test, so every live parse used the deterministic parser.
- The shared TypeScript check (`tsc -p shared`) fails on a duplicate `CsiHint` export between presence.ts and csi.ts (not a comfort file); comfort.ts itself type-checks.
