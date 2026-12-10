# Contributing

Homeostat was built in 24 hours at a hackathon, so there is plenty left to improve. Issues and pull requests are
welcome. All code, comments, commit messages, issues and docs are written in English.

## Set up

```powershell
npm install
uv sync --project engine
npm run dev
```

See the [README](README.md#quick-start) for the optional extras (Gemini key, CLIP weights, fresh market data).

## Before you open a pull request

```powershell
npm run check
uv run --project engine ruff check engine
uv run --project engine pytest
uv run --project engine python tools/demo_check.py
```

All four must pass. `demo_check.py` starts its own engine on a free port and asserts the eight demo steps end to end.

## How the code is organised

- **Contract first.** The API between the engine and the UI lives in `shared/src/engine/*.ts` and is mirrored by
  pydantic models in `engine/homeostat/models/`. Change both in the same commit, and update [docs/API.md](docs/API.md).
- **One plugin per area.** Each area in `engine/homeostat/` has a real plugin and a stub fallback, so the UI always has
  something to draw. A new area follows the plugin API in [engine/README.md](engine/README.md).
- **Say where the data came from.** Every signal, number and model output carries a data source (`dataset`,
  `synthetic`, `live-hardware`, `browser`, `api` or `cache`). Do not present simulated data as measured.
- **Model cards carry held-out numbers.** A new or retrained model ships with its card in `engine/artifacts/<area>/`
  and its training script in `ml/`. Report the weak metrics too.
- **Design language.** UI changes follow [docs/DESIGN.md](docs/DESIGN.md) and the view briefs in
  [docs/VIEWS.md](docs/VIEWS.md).

## Commits

- One logical change per commit, one short line in the imperative mood: `Add speech-to-text endpoint`.
- Changes to `shared/` go in their own commit.

## Data and models

Raw datasets are never committed (`data/raw/` is ignored); [data/README.md](data/README.md) says where each one comes
from. Only add data or weights whose licence allows redistribution, and list the source and licence in the README
table.

## Secrets

- Never commit API keys. Worker secrets go in `backend/.dev.vars`, firmware credentials in `secrets.h`; both are
  ignored by git.
- Add every new Worker variable to `backend/.dev.vars.example` with an empty value and to `Env` in
  `backend/src/env.ts`.
