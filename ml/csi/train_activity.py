import argparse
import datetime as dt

import numpy as np
import torch
from sklearn.model_selection import train_test_split

from common import ARTIFACTS, NTU_CLASSES, RAW, REPORTS, UT_CLASSES, WORK
from models import CsiCnnGru
from trainlib import dump, export_onnx, fit_classifier, metrics, pick_device, predict, seed_all, verify_onnx

SEED = 7


def load_ntufi():
    d = np.load(WORK / "ntufi_har.npz", allow_pickle=False)
    x, y, split = d["x"], d["y"], d["split"]
    tr = np.where(split == "train")[0]
    te = np.where(split == "test")[0]
    tr, va = train_test_split(tr, test_size=0.15, stratify=y[tr], random_state=SEED)
    return x, y, tr, va, te, NTU_CLASSES, {
        "name": "NTU-Fi HAR",
        "trainedOn": "NTU-Fi HAR (SenseFi distribution): 1200 recordings, 6 activities, 3 antennas x 114 subcarriers, 2000 packets each, time-averaged by 4 to 500 steps",
        "split": "official SenseFi train/test split by recording (936 train / 264 test recordings); 15% of train recordings held out for validation (stratified, seed 7). The distribution carries no subject IDs, so the split is by recording, not by subject.",
    }


def load_uthar():
    root = RAW / "ut-har" / "x" / "UT_HAR"

    def ld(kind, part):
        return np.load(root / kind / f"{part}.csv", allow_pickle=False)

    xs = {p: ld("data", f"X_{p}").reshape(-1, 250, 90).transpose(0, 2, 1).astype(np.float16) for p in ("train", "val", "test")}
    ys = {p: ld("label", f"y_{p}").astype(np.int64) for p in ("train", "val", "test")}
    x = np.concatenate([xs["train"], xs["val"], xs["test"]])
    y = np.concatenate([ys["train"], ys["val"], ys["test"]])
    n1, n2 = len(xs["train"]), len(xs["val"])
    tr, va, te = np.arange(n1), np.arange(n1, n1 + n2), np.arange(n1 + n2, len(x))
    return x, y, tr, va, te, UT_CLASSES, {
        "name": "UT-HAR",
        "trainedOn": "UT-HAR (SenseFi distribution): 4972 windows, 7 activities, 3 antennas x 30 subcarriers, 250 steps",
        "split": "official SenseFi train/val/test split (3977/496/500 windows). The windows are cut from longer recordings and the distribution does not say whether the split is by recording, so test windows may share recordings with training windows.",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=["ntufi", "uthar"], default="ntufi")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--bs", type=int, default=16)
    args = ap.parse_args()
    seed_all(SEED)
    x, y, tr, va, te, classes, meta = load_ntufi() if args.dataset == "ntufi" else load_uthar()
    print(meta["name"], x.shape, len(tr), len(va), len(te))
    device = pick_device()
    lines = []

    def log(m):
        print(m, flush=True)
        lines.append(m)

    bs = args.bs
    while True:
        try:
            seed_all(SEED)
            model = CsiCnnGru(x.shape[1], len(classes))
            model, best_val = fit_classifier(model, x[tr], y[tr], x[va], y[va], device, epochs=args.epochs, bs=bs, log=log)
            break
        except torch.OutOfMemoryError:
            torch.cuda.empty_cache()
            if bs <= 2:
                device = torch.device("cpu")
            bs = max(2, bs // 2)
            log(f"CUDA OOM, retrying with batch {bs} on {device}")
    probs = predict(model, x[te], device)
    m = metrics(y[te], probs, classes)
    log(f"TEST {meta['name']}: acc {m['accuracy']} macroF1 {m['macroF1']} n {m['n']}")
    name = f"activity_{args.dataset}"
    onnx_path = ARTIFACTS / f"{name}.onnx"
    example = torch.from_numpy(x[te[:2]].astype(np.float32))
    export_onnx(model, example, onnx_path)
    diff = verify_onnx(onnx_path, x[te[:16]], probs[:16])
    log(f"ONNX max prob diff vs torch: {diff:.2e}")
    params = sum(p.numel() for p in model.parameters())
    card = {
        "id": f"csi.{name}",
        "task": "activity classification from Wi-Fi CSI amplitude",
        "architecture": f"per-sample normalisation -> 3x Conv1d({x.shape[1]}->96, stride 2) + BN + ReLU -> GRU(64) -> linear; input [batch, {x.shape[1]}, {x.shape[2]}] raw amplitude",
        "params": params,
        "input": {"name": "csi", "shape": [None, int(x.shape[1]), int(x.shape[2])], "dtype": "float32", "layout": "subcarriers x time, raw amplitude"},
        "output": {"name": "logits", "classes": classes},
        "trainedOn": meta["trainedOn"],
        "split": meta["split"],
        "metrics": {"accuracy": m["accuracy"], "macroF1": m["macroF1"], "valMacroF1": round(best_val, 4), "testN": m["n"]},
        "confusion": m["confusion"],
        "onnxMaxProbDiff": diff,
        "artifact": f"engine/artifacts/csi/{name}.onnx",
        "script": f"ml/csi/train_activity.py --dataset {args.dataset}",
        "seed": SEED,
        "date": dt.date.today().isoformat(),
        "device": str(device),
    }
    dump(ARTIFACTS / f"{name}.card.json", card)
    (REPORTS / f"{name}.log").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
