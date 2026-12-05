from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .market import ARTIFACTS, SLOTS

FORECASTS = ARTIFACTS / "forecasts.json"
CARD = ARTIFACTS / "forecast_card.json"
FALLBACK_BASE_KW = 0.35


def load_forecasts(path: Path = FORECASTS) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text())


def load_card(path: Path = CARD) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text())


def base_load(forecasts: dict | None) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    s = (forecasts or {}).get("series", {}).get("demand")
    if s and len(s["p50"]) == SLOTS:
        src = dict(s["source"])
        src["name"] = f"Chronos-Bolt p50 forecast of {src['name']}"
        return np.array(s["p50"]), np.array(s["p10"]), np.array(s["p90"]), src
    flat = np.full(SLOTS, FALLBACK_BASE_KW)
    return (
        flat,
        flat * 0.7,
        flat * 1.4,
        {
            "kind": "synthetic",
            "name": "Flat 0.35 kW base load",
            "note": "forecasts.json missing; run ml/forecast/run_forecasts.py",
        },
    )


def card_metrics(card: dict | None) -> dict[str, float]:
    if not card:
        return {}
    m: dict[str, float] = {}
    for key, s in card.get("series", {}).items():
        for name in ("chronosMase", "naiveDayMase", "chronosWql", "naiveDayWql", "coverage80"):
            if name in s.get("metrics", {}):
                m[f"{key}.{name}"] = round(float(s["metrics"][name]), 4)
    return m
