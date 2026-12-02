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

- Never commit API keys. Put them in `.env`, which is ignored by git.
- Add every new variable to `.env.example` with an empty value.
