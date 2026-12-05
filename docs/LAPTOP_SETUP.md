# Moving the project to another machine

Code and full git history live on GitHub. Everything git ignores but the project
needs (datasets in `data/raw`, CLIP weights in `data/models`, NILM runs, audio
cache, training logs) is attached to the private release `data-2026-12-05` as
`hackathon418-data.tar.part00`, `part01`, ... plus `SHA256SUMS`.

## 1. Clone

```powershell
gh repo clone Maybaah/hackathon418
cd hackathon418
git fetch --all
```

## 2. Restore the data (~16 GB)

Run in Git Bash from the repo root:

```bash
mkdir -p ../hackathon418-data-transfer
gh release download data-2026-12-05 -D ../hackathon418-data-transfer
(cd ../hackathon418-data-transfer && sha256sum -c SHA256SUMS)
cat ../hackathon418-data-transfer/hackathon418-data.tar.part* | tar -xf -
```

The tar stores paths relative to the repo root, so files land in `data/raw`,
`data/models`, `ml/nilm/runs`, `ml/audio/.cache` and the `ml/*` log files.

## 3. Rebuild environments

Virtual environments, `node_modules`, PlatformIO builds and caches are not
transferred; they are tied to the original machine.

```powershell
npm install
uv sync --project engine
uv sync --project tools/sim-devices
```

Only if you retrain models:

```powershell
uv sync --project ml/audio
uv sync --project ml/comfort
uv sync --project ml/csi
uv sync --project ml/forecast
uv sync --project ml/nilm
```

Firmware: `pio run` in each `firmware/*` folder rebuilds `.pio`.

Then follow the README as usual.
