import datetime as dt

import numpy as np
import torch

from common import ARTIFACTS, REPORTS, WORK
from models import CsiCnnGru
from trainlib import dump, export_onnx, fit_classifier, metrics, pick_device, predict, seed_all, verify_onnx

SEED = 11
WIN = 400
SETUPS = ["LOS_BQ", "LOS_PIFA", "NLOS_BQ", "NLOS_PIFA"]
CLASSES = ["empty", "occupied"]


def windows(a: np.ndarray, stride: int) -> list[np.ndarray]:
    return [a[:, i:i + WIN] for i in range(0, a.shape[1] - WIN + 1, stride)]


def build():
    d = np.load(WORK / "wallhack.npz", allow_pickle=False)
    parts = {k: ([], []) for k in ("train", "val", "test")}

    def add(part, ws, label):
        parts[part][0].extend(ws)
        parts[part][1].extend([label] * len(ws))

    for s in SETUPS:
        b = d[f"{s}_b1"].astype(np.float32)
        n = b.shape[1]
        add("train", windows(b[:, : int(0.70 * n)], 100), 0)
        add("val", windows(b[:, int(0.72 * n): int(0.84 * n)], WIN), 0)
        add("test", windows(b[:, int(0.86 * n):], WIN), 0)
        for kind in ("w", "ww"):
            for i in range(1, 6):
                a = d[f"{s}_{kind}{i}"].astype(np.float32)
                part = "test" if i == 5 else "val" if i == 4 else "train"
                add(part, windows(a, 200 if part == "train" else WIN), 1)
    return {k: (np.stack(v[0]).astype(np.float16), np.array(v[1])) for k, v in parts.items()}


def main() -> None:
    seed_all(SEED)
    data = build()
    for k, (x, y) in data.items():
        print(k, x.shape, np.bincount(y))
    (xtr, ytr), (xva, yva), (xte, yte) = data["train"], data["val"], data["test"]
    rep = np.concatenate([np.where(ytr == 0)[0]] * 2 + [np.where(ytr == 1)[0]])
    xtr, ytr = xtr[rep], ytr[rep]
    device = pick_device()
    lines = []

    def log(m):
        print(m, flush=True)
        lines.append(m)

    model = CsiCnnGru(52, 2, width=48, hidden=32, norm="relative")
    model, best_val = fit_classifier(model, xtr, ytr, xva, yva, device, epochs=25, bs=32, lr=2e-3, log=log)
    probs = predict(model, xte, device)
    m = metrics(yte, probs, CLASSES)
    log(f"TEST presence: acc {m['accuracy']} macroF1 {m['macroF1']} n {m['n']}")
    onnx_path = ARTIFACTS / "presence_wallhack.onnx"
    export_onnx(model, torch.from_numpy(xte[:2].astype(np.float32)), onnx_path)
    diff = verify_onnx(onnx_path, xte[:16], probs[:16])
    card = {
        "id": "csi.presence_wallhack",
        "task": "room presence (empty vs occupied) from Wi-Fi CSI amplitude",
        "architecture": "relative-amplitude normalisation -> 3x Conv1d(52->48, stride 2) + BN + ReLU -> GRU(32) -> linear; input [batch, 52, 400] raw amplitude (52 L-LTF subcarriers, 4 s at 100 Hz)",
        "params": sum(p.numel() for p in model.parameters()),
        "input": {"name": "csi", "shape": [None, 52, WIN], "dtype": "float32", "layout": "subcarriers x time, raw amplitude"},
        "output": {"name": "logits", "classes": CLASSES},
        "trainedOn": "Wallhack1.8k raw ESP32-S3 CSI packet series (Strohmayer & Kampel, CC BY 4.0): 'no presence' recordings vs 'walking' and 'walking + arm-waving' recordings, LoS and through-wall, BQ and PIFA antennas",
        "split": "occupied: split by recording in each of the 4 setups (w1-3/ww1-3 train, w4/ww4 val, w5/ww5 test); empty: each setup has a single 10-minute recording, split into disjoint time blocks (0-70% train, 72-84% val, 86-100% test). Non-overlapping 4 s test windows.",
        "limitations": "occupied examples are a walking person; a person sitting still is not in the training data (breathing confidence covers that case at runtime)",
        "metrics": {"accuracy": m["accuracy"], "macroF1": m["macroF1"], "valMacroF1": round(best_val, 4), "testN": m["n"]},
        "confusion": m["confusion"],
        "onnxMaxProbDiff": diff,
        "artifact": "engine/artifacts/csi/presence_wallhack.onnx",
        "script": "ml/csi/train_presence.py",
        "seed": SEED,
        "date": dt.date.today().isoformat(),
        "device": str(device),
    }
    dump(ARTIFACTS / "presence_wallhack.card.json", card)
    (REPORTS / "presence_wallhack.log").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
