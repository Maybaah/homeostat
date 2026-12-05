import argparse
import json
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort

from common import APPLIANCES, ARTIFACTS, WINDOW, load_house, metrics, valid_starts

RUNS = Path(__file__).resolve().parent / "runs"
HALF = WINDOW // 2
MODES = ("offline", "reflect-0", "reflect-5", "reflect-10", "hold")


def windows(mains: np.ndarray, centers: np.ndarray, mode: str) -> np.ndarray:
    idx = centers[:, None] - HALF + np.arange(WINDOW)[None, :]
    if mode == "offline":
        return mains[idx]
    if mode == "hold":
        return mains[np.minimum(idx, centers[:, None])]
    newest = centers[:, None] + int(mode.split("-")[1])
    return mains[np.where(idx > newest, 2 * newest - idx, idx)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("appliances", nargs="*", default=list(APPLIANCES))
    ap.add_argument("--stride", type=int, default=25)
    a = ap.parse_args()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 8
    for name in a.appliances:
        cfg = APPLIANCES[name]
        sess = ort.InferenceSession(str(ARTIFACTS / f"{name}.onnx"), opts, providers=["CPUExecutionProvider"])
        out = {"stride": a.stride}
        for house, meter in cfg["test"].items():
            h = load_house(house)
            tgt = h[f"m{meter}"]
            s = valid_starts(h["mains"], h["breaks"], tgt)[::a.stride]
            c = s + HALF
            truth = np.clip(tgt[c], 0, cfg["max_w"])
            mains = np.nan_to_num(h["mains"], nan=0.0).astype(np.float32)
            for mode in MODES:
                t0 = time.time()
                pred = np.concatenate([sess.run(None, {"mains_w": windows(mains, c[i:i + 1024], mode)})[0]
                                       for i in range(0, len(c), 1024)])
                m = metrics(pred, truth, cfg["on_w"])
                m["windows"] = int(len(c))
                m["msPerWindow"] = round((time.time() - t0) * 1000 / len(c), 3)
                out[f"h{house}_{mode}"] = m
                print(name, house, mode, m, flush=True)
        RUNS.mkdir(exist_ok=True)
        (RUNS / f"{name}_online.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
