# Contributing

All code, comments, commit messages, issues and docs are written in English.

## 1. Contract first

Before splitting up, agree on the API together and write it as types in `shared/`: devices, sensor events, AI requests and responses. Once the contract exists, frontend and backend work in parallel without waiting for each other.

## 2. Ownership

- One person owns `frontend/`: screens, UX, the demo flow for the judges.
- The other owns `backend/`: routes, the sensor simulator, Gemini prompts.
- Do not edit the other folder without telling its owner.
- Changes to `shared/` go in a separate commit, with a heads-up to the teammate.
- Until a backend route is ready, the frontend works on mocks built from the `shared/` types.

## 3. Commits

- Everyone commits straight to `main`. No branches or pull requests.
- `git pull --rebase` before you start and before you push.
- Commit small and often: one logical change per commit, push right after.
- Run `npm run check` before every push. `main` must always run.
- One short line in the imperative mood: `Add speech-to-text endpoint`.

## 4. Syncs

- Every 1 to 2 hours, a 5-minute sync: what is done, what is blocking, what is next.
- Once per sync, deploy with `npm run deploy` and check https://hackathon.maybaah.com together.

## 5. Order of work

1. One end-to-end scenario first, for example: sensor reading, AI spots an anomaly, notification.
2. Then UI polish.
3. README and pitch last.

## 6. Feature freeze

In the last 2 to 3 hours, no new features. Only bug fixes, the demo script, screenshots and the pitch, built around the judging criteria: creativity, business potential, innovation, social impact, theme alignment and UI/UX.

## Secrets

- Never commit API keys. Backend secrets go in `backend/.dev.vars`, which is ignored by git.
- Add every new variable to `backend/.dev.vars.example` with an empty value and to `Env` in `backend/src/env.ts`.
