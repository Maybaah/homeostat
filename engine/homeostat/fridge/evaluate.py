"""Evaluate the local fridge recognizer against hand labels and write engine/artifacts/fridge/card.json.

uv run --project engine python -m homeostat.fridge.evaluate --model clip-b16 --model clip-b32
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .recognize import ARTIFACTS, LocalRecognizer, load_image
from .vocab import BY_NAME, FOODS

ROOT = Path(__file__).resolve().parents[3]
IMAGES = ROOT / "tools" / "sim-devices" / "assets" / "fridge"
LABELS = ARTIFACTS / "eval_labels.json"
THRESHOLDS = [round(x, 2) for x in np.arange(0.05, 0.75, 0.05)]
VOTES = [1, 2, 3]


def canon(name: str) -> str:
    f = BY_NAME.get(name)
    return f.parent if f and f.parent else name


def score(pred: set[str], truth: set[str]) -> tuple[int, int, int]:
    return len(pred & truth), len(pred - truth), len(truth - pred)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "tp": tp, "fp": fp, "fn": fn}


def run(model: str, scales: tuple[float, ...] = (0.5, 0.33)) -> dict:
    labels = json.loads(LABELS.read_text())["images"]
    rec = LocalRecognizer(model, scales=scales)
    rec.load()
    cache = {}
    ms = []
    for name in labels:
        data = (IMAGES / name).read_bytes()
        t0 = time.perf_counter()
        im = load_image(data)
        probs, boxes = rec.crop_probs(im)
        ms.append((time.perf_counter() - t0) * 1000)
        cache[name] = (probs, boxes, im.width, im.height)

    def predict(name: str, th: float, votes: int) -> set[str]:
        rec.min_votes = votes
        probs, boxes, w, h = cache[name]
        return {canon(d.name) for d in rec.detect_from_probs(probs, boxes, w, h, threshold=th)}

    def totals(names: list[str], th: float, votes: int) -> tuple[int, int, int]:
        tp = fp = fn = 0
        for n in names:
            a, b, c = score(predict(n, th, votes), {canon(x) for x in labels[n]})
            tp, fp, fn = tp + a, fp + b, fn + c
        return tp, fp, fn

    names = list(labels)
    grid = {(th, v): prf(*totals(names, th, v)) for th in THRESHOLDS for v in VOTES}
    best_key = max(grid, key=lambda k: grid[k]["f1"])
    loo = [0, 0, 0]
    chosen = []
    per_image = {}
    for held in names:
        rest = [n for n in names if n != held]
        k = max(((th, v) for th in THRESHOLDS for v in VOTES), key=lambda k: prf(*totals(rest, *k))["f1"])
        chosen.append(k)
        pred = predict(held, *k)
        truth = {canon(x) for x in labels[held]}
        a, b, c = score(pred, truth)
        loo = [loo[0] + a, loo[1] + b, loo[2] + c]
        per_image[held] = {
            "threshold": k[0],
            "minVotes": k[1],
            "predicted": sorted(pred),
            "truth": sorted(truth),
            **prf(a, b, c),
        }
    return {
        "model": model,
        "scales": list(scales),
        "looMetrics": prf(*loo),
        "inSampleBest": {"threshold": best_key[0], "minVotes": best_key[1], **grid[best_key]},
        "chosenThresholds": [list(k) for k in chosen],
        "perImage": per_image,
        "avgLatencyMs": round(float(np.mean(ms)), 1),
        "crops": len(cache[names[0]][1]),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", action="append")
    p.add_argument("--scales", default="0.5,0.33")
    p.add_argument("--write", action="store_true", help="write card.json using the first model as the deployed one")
    a = p.parse_args()
    scales = tuple(float(x) for x in a.scales.split(","))
    results = [run(m, scales) for m in (a.model or ["clip-b16"])]
    for r in results:
        print(r["model"], "LOO", r["looMetrics"], "in-sample best", r["inSampleBest"], f"{r['avgLatencyMs']} ms")
    if a.write:
        main_r = results[0]
        labels = json.loads(LABELS.read_text())["images"]
        card = {
            "architecture": f"Zero-shot CLIP ({main_r['model']}, ONNX int8 vision tower) over {main_r['crops']} "(
                f"multi-scale square crops; softmax over {len(FOODS)} foods + 11 background prompts; per-food max "
                "over crops"
            ),
            "trainedOn": "No training: OpenAI CLIP weights used zero-shot (ONNX export Xenova, MIT)",
            "split": f"{len(labels)} hand-labelled CC-licensed fridge photos (tools/sim-devices/assets/fridge); "
            "threshold and min-votes chosen by leave-one-image-out, metrics are micro-averaged over held-out images",
            "metrics": {
                "precision": main_r["looMetrics"]["precision"],
                "recall": main_r["looMetrics"]["recall"],
                "f1": main_r["looMetrics"]["f1"],
                "avgLatencyMs": main_r["avgLatencyMs"],
                "images": len(labels),
                "labelledItems": sum(len(v) for v in labels.values()),
            },
            "artifact": f"engine/artifacts/fridge/text_{main_r['model']}.npz + data/models/clip/{main_r['model']}",
            "deployed": {
                "model": main_r["model"],
                "scales": main_r["scales"],
                "threshold": float(main_r["inSampleBest"]["threshold"]),
                "minVotes": int(main_r["inSampleBest"]["minVotes"]),
            },
            "caveat": "Tiny evaluation set (10 images) labelled by the same agent that wrote the vocabulary; "
            "treat the numbers as a rough indication, not a benchmark.",
            "date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "comparison": results,
        }
        (ARTIFACTS / "card.json").write_text(json.dumps(card, indent=2))
        print("wrote", ARTIFACTS / "card.json")


if __name__ == "__main__":
    main()
