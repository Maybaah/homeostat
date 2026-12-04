# Contributing

All code, comments, commit messages, issues and docs are written in English.

## Branches

- `main` must always run. Do not push broken code to it.
- Work on short-lived branches: `feat/<topic>`, `fix/<topic>`, `chore/<topic>`.
- Merge back with a merge commit or fast-forward. Do not squash.

## Commits

- Commit small and often.
- One short line in the imperative mood: `Add speech-to-text endpoint`.

## Pull requests

- Keep them small so they can be reviewed in a few minutes.
- One teammate approves before merge when there is time; during the final hours, merge freely and fix forward.

## Secrets

- Never commit API keys. Backend secrets go in `backend/.dev.vars`, which is ignored by git.
- Add every new variable to `backend/.dev.vars.example` with an empty value and to `Env` in `backend/src/env.ts`.

## Before you push

- Run `npm run check` from the root.
- If you changed `shared/`, say so in the PR so the other side can catch up.
