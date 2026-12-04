# Contributing

All code, comments, commit messages, issues and docs are written in English.

## Workflow

- Everyone commits straight to `main`. No branches or pull requests needed.
- Each person owns a folder: one works in `frontend/`, the other in `backend/`. Do not edit the other folder without telling its owner.
- `shared/` is the contract between the two. Change it in a separate commit and tell the other person.
- `main` must always run: run `npm run check` before you push.
- Run `git pull --rebase` before you push to keep history linear.

## Commits

- Commit small and often.
- One short line in the imperative mood: `Add speech-to-text endpoint`.

## Secrets

- Never commit API keys. Backend secrets go in `backend/.dev.vars`, which is ignored by git.
- Add every new variable to `backend/.dev.vars.example` with an empty value and to `Env` in `backend/src/env.ts`.
