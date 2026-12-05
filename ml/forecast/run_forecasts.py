"""Zero-shot Chronos-Bolt forecasts for household demand, Agile price and regional carbon.

Evaluates on held-out days against seasonal-naive baselines and writes:
  engine/artifacts/energy/forecast_card.json   metrics per series
  engine/artifacts/energy/forecasts.json       demo-day forecasts with quantile bands
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from chronos import BaseChronosPipeline

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from homeostat.energy.market import SLOTS, load_market  # noqa: E402

ART = ROOT / "engine" / "artifacts" / "energy"
RAW = ROOT / "data" / "raw" / "ideal"
QUANTILES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
MODEL_ID = "amazon/chronos-bolt-small"
CONTEXT_DAYS = 28
DEMAND_HOME = 65
DEMAND_DEMO_DAY = "2017-12-01"
DEMAND_EVAL_DAYS = 28


def pinball(y: np.ndarray, q: np.ndarray, levels: list[float]) -> float:
    losses = []
    for j, a in enumerate(levels):
        d = y - q[:, j]
        losses.append(np.mean(np.maximum(a * d, (a - 1) * d)))
    return float(np.mean(losses))


def wql(y: np.ndarray, q: np.ndarray, levels: list[float]) -> float:
    return float(2 * pinball(y, q, levels) * len(y) / max(np.sum(np.abs(y)), 1e-9))


def mase(y: np.ndarray, yhat: np.ndarray, context: np.ndarray, m: int = SLOTS) -> float:
    scale = np.mean(np.abs(context[m:] - context[:-m]))
    return float(np.mean(np.abs(y - yhat)) / max(scale, 1e-9))


class Forecaster:
    def __init__(self) -> None:
        t0 = time.perf_counter()
        self.pipe = BaseChronosPipeline.from_pretrained(
            MODEL_ID, device_map="cpu", torch_dtype=torch.float32
        )
        self.load_s = time.perf_counter() - t0
        self.calls = 0
        self.total_s = 0.0

    def __call__(self, context: np.ndarray) -> np.ndarray:
        t0 = time.perf_counter()
        q, _ = self.pipe.predict_quantiles(
            torch.tensor(context, dtype=torch.float32).unsqueeze(0),
            prediction_length=SLOTS,
            quantile_levels=QUANTILES,
        )
        self.calls += 1
        self.total_s += time.perf_counter() - t0
        return q[0].numpy()


def evaluate(
    series: np.ndarray, eval_starts: list[int], fc: Forecaster, context_slots: int
) -> dict:
    rows = []
    for s in eval_starts:
        ctx = series[max(0, s - context_slots) : s]
        y = series[s : s + SLOTS]
        if np.isnan(y).any() or np.isnan(ctx).mean() > 0.05 or len(ctx) < 3 * SLOTS:
            continue
        ctx = pd.Series(ctx).interpolate(limit_direction="both").to_numpy()
        q = fc(ctx)
        p50 = q[:, QUANTILES.index(0.5)]
        naive_day = ctx[-SLOTS:]
        naive_week = ctx[-7 * SLOTS :][:SLOTS] if len(ctx) >= 7 * SLOTS else naive_day
        point_q = lambda p: np.repeat(p[:, None], len(QUANTILES), axis=1)  # noqa: E731
        lo, hi = q[:, 0], q[:, -1]
        rows.append(
            {
                "chronosMase": mase(y, p50, ctx),
                "naiveDayMase": mase(y, naive_day, ctx),
                "naiveWeekMase": mase(y, naive_week, ctx),
                "chronosPinball": pinball(y, q, QUANTILES),
                "naiveDayPinball": pinball(y, point_q(naive_day), QUANTILES),
                "chronosWql": wql(y, q, QUANTILES),
                "naiveDayWql": wql(y, point_q(naive_day), QUANTILES),
                "chronosMae": float(np.mean(np.abs(y - p50))),
                "naiveDayMae": float(np.mean(np.abs(y - naive_day))),
                "coverage80": float(np.mean((y >= lo) & (y <= hi))),
            }
        )
    out = {k: float(np.mean([r[k] for r in rows])) for k in rows[0]} if rows else {}
    out["heldOutDays"] = len(rows)
    return out


def load_demand() -> pd.Series:
    df = pd.read_csv(
        RAW / f"halfhourly_home{DEMAND_HOME}.csv",
        parse_dates=["start"],
        index_col="start",
    )
    s = df["electricity_kwh"] * 2.0
    full = pd.date_range(
        s.index.min().floor("D"),
        s.index.max().ceil("D"),
        freq="30min",
        inclusive="left",
    )
    return s.reindex(full)


def series_json(
    label: str, unit: str, t: list[str], actual, q: np.ndarray, source: dict
) -> dict:
    return {
        "label": label,
        "unit": unit,
        "t": t,
        "actual": [
            None if a is None or np.isnan(a) else round(float(a), 4) for a in actual
        ],
        "p10": [round(float(v), 4) for v in q[:, 0]],
        "p50": [round(float(v), 4) for v in q[:, QUANTILES.index(0.5)]],
        "p90": [round(float(v), 4) for v in q[:, -1]],
        "model": MODEL_ID,
        "source": source,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market-eval-days", type=int, default=7)
    args = ap.parse_args()
    fc = Forecaster()
    market = load_market()
    n_days = market.days
    demo_slot = market.day_index().start
    times = [
        t.strftime("%Y-%m-%dT%H:%MZ") for t in market.slot_times()[market.day_index()]
    ]

    card: dict = {
        "model": MODEL_ID,
        "mode": "zero-shot (no fine-tuning)",
        "device": "cpu",
        "quantiles": QUANTILES,
        "horizon": "48 half-hour slots (next day)",
        "contextDays": CONTEXT_DAYS,
        "baseline": "seasonal naive: same slot of the previous day (lag 48); MASE scaled by in-context lag-48 MAE",
        "createdAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "loadSeconds": round(fc.load_s, 2),
        "series": {},
    }
    forecasts: dict = {"demoDay": market.demo_day, "series": {}}

    eval_starts = [demo_slot - k * SLOTS for k in range(args.market_eval_days, 0, -1)]
    for key, label, unit, arr, src in (
        (
            "price",
            "Agile unit rate",
            "p/kWh",
            market.price_p,
            market.price_source.to_json(),
        ),
        (
            "carbon",
            "Carbon intensity (London region)",
            "gCO2/kWh",
            market.carbon_g,
            market.carbon_source.to_json(),
        ),
    ):
        metrics = evaluate(arr, eval_starts, fc, CONTEXT_DAYS * SLOTS)
        first = (
            (market.start + timedelta(minutes=30 * eval_starts[0])).date().isoformat()
        )
        last = (
            (market.start + timedelta(minutes=30 * eval_starts[-1])).date().isoformat()
        )
        card["series"][key] = {
            "data": src["name"],
            "split": f"held-out days {first}..{last}, rolling origin, context up to {CONTEXT_DAYS} days before each day",
            "metrics": metrics,
        }
        q = fc(arr[max(0, demo_slot - CONTEXT_DAYS * SLOTS) : demo_slot])
        forecasts["series"][key] = series_json(
            label,
            unit,
            times,
            arr[demo_slot : demo_slot + SLOTS],
            q,
            {
                "kind": "cache",
                "name": f"Chronos-Bolt zero-shot on {src['name']}",
                "note": f"context {CONTEXT_DAYS} days before the demo day; actual published values shown alongside",
            },
        )
        print(key, json.dumps(metrics))

    demand = load_demand()
    demo_ts = pd.Timestamp(DEMAND_DEMO_DAY, tz="UTC")
    di = demand.index.get_loc(demo_ts)
    d_eval = [di - k * SLOTS for k in range(DEMAND_EVAL_DAYS, 0, -1)]
    metrics = evaluate(demand.to_numpy(), d_eval, fc, CONTEXT_DAYS * SLOTS)
    card["series"]["demand"] = {
        "data": f"IDEAL household {DEMAND_HOME} whole-house electricity (Edinburgh, 2 residents), half-hourly mean kW",
        "split": f"{metrics['heldOutDays']} held-out days ending {(demo_ts - pd.Timedelta(days=1)).date()}, rolling origin, {CONTEXT_DAYS}-day context",
        "metrics": metrics,
    }
    print("demand", json.dumps(metrics))
    ctx = (
        pd.Series(demand.to_numpy()[di - CONTEXT_DAYS * SLOTS : di])
        .interpolate(limit_direction="both")
        .to_numpy()
    )
    q = fc(ctx)
    actual = demand.to_numpy()[di : di + SLOTS]
    forecasts["series"]["demand"] = series_json(
        "Household demand",
        "kW",
        times,
        actual,
        q,
        {
            "kind": "dataset",
            "name": f"IDEAL household {DEMAND_HOME} electricity, {DEMAND_DEMO_DAY} (weekday-aligned to the demo day)",
            "note": f"Chronos-Bolt zero-shot from the {CONTEXT_DAYS} days before; actual is the real meter reading for that day",
        },
    )
    forecasts["series"]["demand"]["datasetDay"] = DEMAND_DEMO_DAY
    card["inferenceMsPerCall"] = round(1000 * fc.total_s / max(fc.calls, 1), 1)
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "forecast_card.json").write_text(json.dumps(card, indent=1))
    (ART / "forecasts.json").write_text(json.dumps(forecasts))
    print(
        f"wrote {ART / 'forecast_card.json'} and forecasts.json; load {fc.load_s:.1f}s, {card['inferenceMsPerCall']} ms/call"
    )


if __name__ == "__main__":
    main()
