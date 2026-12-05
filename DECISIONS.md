# Decisions

Taken during the unattended overnight run of 2026-12-05. One line each, with the reason. Area-level decisions made by build agents are in `docs/decisions/`.

## Coordinator

- "Clone the updated repo" was done as `git pull --ff-only` in the existing checkout (11 new commits): the working tree was clean and the remote is the same repository.
- All work is on the local branch `overnight/homeostat`, nothing is pushed: the task forbids pushing to `main`, and the repository is public so pushing any branch would publish the work.
- Product working name is "Homeostat": homeostasis + thermostat, and Ashby's 1948 self-balancing machine gives the pitch a story. The repository itself is not renamed.
- The three brainstorm ideas are merged into one product instead of three demos: graph home = the model of the house, "no new sensors" = how it perceives, "home that hears" = one of the senses, metabolism = what it optimizes.
- A Python engine (`engine/`, FastAPI + WebSocket) is added next to the Cloudflare Worker: Wi-Fi CSI, NILM, forecasting and MILP need Python and a stateful process; the Worker keeps the Gemini routes.
- The page must work without a Gemini key: no `backend/.dev.vars` exists on this machine, so chat parsing and fridge recognition have local fallbacks and Gemini is an upgrade.
- Audio inference runs in the browser: raw audio never leaves the tab, which is the privacy argument, and it works on any laptop.
- Training code lives in `ml/<area>/` and exports small ONNX/JSON artifacts to `engine/artifacts/`: keeps the runtime light and lets three training jobs run in parallel.
- Small trained artifacts are committed (git-ignore exception for `engine/artifacts/`): teammates can run the demo without retraining.
- Every displayed signal carries a data-source badge (dataset, synthetic, live hardware, browser, API, cache): a jury can tell real recordings from fallbacks, and nothing synthetic is passed off as real.
- A bundled replay is loaded when the engine is unreachable: insurance on stage, and it keeps the deployed site useful.
- Frontend stack: Tailwind v4 + shadcn/ui on the existing React 19 + Vite app, d3 for the custom visuals: requested, and it avoids a rewrite.
- Agents share one working tree with disjoint path ownership and path-scoped commits instead of worktrees: datasets, virtualenvs and node_modules are shared, and there is nothing to merge at 6 am.
- Models: Opus 5.5 (high) for engine, ML, optimizer and hardware agents; Fable 5.2 (high) for the visualization; Sonnet for the reference-repo survey.
- Screenshots for visual review are taken with headless Playwright instead of the in-app browser pane: the pane was 284 px wide, too small to judge a 1440x900 layout.
- After the usage limit stopped every agent at about 02:45 (reset 05:40), the ten unfinished agents were resumed from their saved context with a "wrap up, minimum spend" instruction instead of being restarted: their context was already paid for and the working tree held their uncommitted work.
- The shell agent and the hardware agent were not resumed: their deliverables were committed; the remaining verification is left to the integration pass.
