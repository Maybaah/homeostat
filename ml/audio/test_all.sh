#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
uv run --project ml/audio pytest -q ml/audio/tests
uv run --project engine pytest -q engine/tests/audio
npx --prefix frontend tsx frontend/src/lib/audio/test/pipeline.test.ts
