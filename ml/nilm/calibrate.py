import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

from common import APPLIANCES, ARTIFACTS, WINDOW, load_house, valid_starts
from eval_online import windows

RUNS = Path(__file__).resolve().parent / "runs"
HALF = WINDOW // 2


def predict(sess, mains, centers, mode):
    return np.concatenate([sess.run(None, {"mains_w": windows(mains, centers[i:i + 1024], mode)})[0]
                           for i in range(0, len(centers), 1024)])


def sample(house: int, key: str, cfg: dict, part: str, n: int, rng) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    h = load_house(house)
    tgt = h[key]
    s = valid_starts(h["mains"], h["breaks"], tgt)
    if part == "val":
        s = s[int(len(s) * 0.9):]
    s = np.sort(rng.choice(s, size=min(n, len(s)), replace=False))
    c = s + HALF
    return np.nan_to_num(h["mains"], nan=0.0).astype(np.float32), c, np.clip(tgt[c], 0, cfg["max_w"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("appliances", nargs="*", default=list(APPLIANCES))
    ap.add_argument("--mode", default="reflect-5")
    a = ap.parse_args()
    rng = np.random.default_rng(0)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 8
    for name in a.appliances:
        cfg = APPLIANCES[name]
        sess = ort.InferenceSession(str(ARTIFACTS / f"{name}.onnx"), opts, providers=["CPUExecutionProvider"])
        preds, truths = [], []
        for house, meter in cfg["train"].items():
            key = meter if isinstance(meter, str) else f"m{meter}"
            mains, c, y = sample(house, key, cfg, "val", 40000, rng)
            preds.append(predict(sess, mains, c, a.mode))
            truths.append(y)
        p, y = np.concatenate(preds), np.concatenate(truths)
        grid = np.unique(np.concatenate([np.linspace(cfg["on_w"], cfg["max_w"] * 0.8, 60), [cfg["on_w"]]]))
        f1s = [_f1(p >= g, y >= cfg["on_w"]) for g in grid]
        best = float(grid[int(np.argmax(f1s))])
        house, meter = next(iter(cfg["test"].items()))
        mains, c, yt = sample(house, f"m{meter}", cfg, "test", 60000, rng)
        pt = predict(sess, mains, c, a.mode)
        out = {"mode": a.mode, "detectW": round(best, 1), "valF1AtDetectW": round(max(f1s), 4),
               "valF1AtOnW": round(_f1(p >= cfg["on_w"], y >= cfg["on_w"]), 4),
               "testF1AtDetectW": round(_f1(pt >= best, yt >= cfg["on_w"]), 4),
               "testF1AtOnW": round(_f1(pt >= cfg["on_w"], yt >= cfg["on_w"]), 4),
               "testWindows": int(len(c)), "valWindows": int(len(p))}
        print(name, out, flush=True)
        (RUNS / f"{name}_detect.json").write_text(json.dumps(out, indent=2))


def _f1(pred_on: np.ndarray, true_on: np.ndarray) -> float:
    tp = float(np.sum(pred_on & true_on))
    fp = float(np.sum(pred_on & ~true_on))
    fn = float(np.sum(~pred_on & true_on))
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


if __name__ == "__main__":
    main()
