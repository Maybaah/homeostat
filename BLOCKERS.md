# Blockers

Things the overnight run could not or was not allowed to finish. Area-level blockers from build agents are in `docs/blockers/`.

## Waiting for a human

- **Push / merge to `main`**: all work is committed on the local branch `overnight/homeostat`. To publish: `git checkout main && git merge --no-ff overnight/homeostat && git push`.
- **Deploy** (`npm run deploy`): not run, publishing is out of scope for the unattended run.
- **Gemini key**: `backend/.dev.vars` does not exist on this machine, so Gemini paths (chat intent parsing, fridge vision) were built but only their local fallbacks could be exercised live.
- **Real hardware**: firmware could not be flashed or tested on the ESP32 boards unattended.
- **Usage limit**: the account's 5-hour limit was reached at about 02:45 with 13 agents running; nothing ran until the reset at 05:40. About three hours of the night were lost, so less polish was possible than planned.
