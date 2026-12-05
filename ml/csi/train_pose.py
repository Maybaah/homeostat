import argparse
import datetime as dt
import json
import time

import numpy as np
import torch
from torch import nn

from common import ARTIFACTS, RAW, REPORTS, sha256
from models import PoseRegressor
from trainlib import pick_device, seed_all

MMFI = RAW / "mm-fi"
ENV = "E04"
TRAIN_SUBJECTS = ["S31", "S32", "S33"]
TEST_SUBJECTS = ["S34"]
ACTIONS = [f"A{i:02d}" for i in range(1, 28)]
ACTION_NAMES = {
    "A01": "stretching and relaxing", "A02": "chest expansion (horizontal)", "A03": "chest expansion (vertical)",
    "A04": "twist (left)", "A05": "twist (right)", "A06": "mark time", "A07": "limb extension (left)",
    "A08": "limb extension (right)", "A09": "lunge (left-front)", "A10": "lunge (right-front)",
    "A11": "limb extension (both)", "A12": "squat", "A13": "raising hand (left)", "A14": "raising hand (right)",
    "A15": "lunge (left side)", "A16": "lunge (right side)", "A17": "waving hand (left)", "A18": "waving hand (right)",
    "A19": "picking up things", "A20": "throwing (toward left side)", "A21": "throwing (toward right side)",
    "A22": "kicking (toward left side)", "A23": "kicking (toward right side)", "A24": "body extension (left)",
    "A25": "body extension (right)", "A26": "jumping up", "A27": "bowing",
}
LIBRARY_CLIPS = ["A19", "A13", "A17", "A12"]
CLIP_FRAMES = (100, 160)
EPOCHS = 25
SEED = 7
PCK_MM = (50, 100, 150)


class Normalised(nn.Module):
    def __init__(self, core: nn.Module) -> None:
        super().__init__()
        self.core = core

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x.reshape(x.shape[0], -1, x.shape[-1])
        mu = x.mean(dim=(1, 2), keepdim=True)
        sd = x.std(dim=(1, 2), keepdim=True) + 1e-3
        return self.core((x - mu) / sd)


def clean(a: np.ndarray) -> np.ndarray:
    a = a.astype(np.float32)
    bad = ~np.isfinite(a)
    if bad.any():
        a[bad] = np.nanmin(np.where(bad, np.nan, a))
    return a


def load(subjects: list[str]) -> tuple[np.ndarray, np.ndarray, list[tuple[str, str]]]:
    xs, ys, keys = [], [], []
    for s in subjects:
        for a in ACTIONS:
            p = MMFI / ENV / s / a / "wifi.npz"
            if not p.exists():
                continue
            with np.load(p) as z:
                amp, gt = clean(z["amp"]), z["gt"].astype(np.float32)
            n = min(len(amp), len(gt))
            xs.append(amp[:n])
            ys.append(gt[:n] - gt[:n, :1])
            keys += [(s, a)] * n
    return np.concatenate(xs), np.concatenate(ys), keys


def evaluate(pred: np.ndarray, gt: np.ndarray) -> dict:
    d = np.linalg.norm(pred - gt, axis=-1) * 1000
    return {
        "mpjpeMm": round(float(d.mean()), 1),
        **{f"pck@{t}mm": round(float((d <= t).mean() * 100), 1) for t in PCK_MM},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=EPOCHS)
    args = ap.parse_args()
    seed_all(SEED)
    dev = pick_device()
    xtr, ytr, _ = load(TRAIN_SUBJECTS)
    xte, yte, kte = load(TEST_SUBJECTS)
    print("train", xtr.shape, "test", xte.shape)
    model = Normalised(PoseRegressor(in_ch=xtr.shape[1] * xtr.shape[2])).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, args.epochs)
    xt, yt = torch.from_numpy(xtr), torch.from_numpy(ytr)
    t0 = time.time()
    for ep in range(args.epochs):
        model.train()
        perm = torch.randperm(len(xt))
        tot = 0.0
        for i in range(0, len(perm), 128):
            idx = perm[i:i + 128]
            xb, yb = xt[idx].to(dev), yt[idx].to(dev)
            loss = (model(xb) - yb).norm(dim=-1).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += float(loss) * len(idx)
        sched.step()
        print(f"epoch {ep + 1} train mpjpe {tot / len(xt) * 1000:.1f} mm")
    model.eval()
    with torch.no_grad():
        pred = np.concatenate([model(torch.from_numpy(xte[i:i + 512]).to(dev)).cpu().numpy() for i in range(0, len(xte), 512)])
    mean_pose = np.broadcast_to(ytr.mean(axis=0), yte.shape)
    test = evaluate(pred, yte)
    baseline = evaluate(mean_pose, yte)
    per_action = {}
    karr = np.array([a for _, a in kte])
    for a in ACTIONS:
        m = karr == a
        if m.any():
            per_action[a] = {"model": evaluate(pred[m], yte[m])["mpjpeMm"], "meanPose": evaluate(mean_pose[m], yte[m])["mpjpeMm"]}
    print("test", test, "mean-pose baseline", baseline)

    model.cpu()
    onnx_path = ARTIFACTS / "pose_mmfi.onnx"
    torch.onnx.export(
        model, torch.from_numpy(xte[:1]), str(onnx_path), input_names=["csi"], output_names=["keypoints"],
        dynamic_axes={"csi": {0: "batch"}, "keypoints": {0: "batch"}}, opset_version=17, dynamo=False,
    )
    import onnxruntime as ort

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    onnx_pred = sess.run(None, {"csi": xte[:64]})[0]
    onnx_diff = float(np.abs(onnx_pred - pred[:64]).max())

    samples = []
    out_dir = ARTIFACTS / "samples"
    for a in LIBRARY_CLIPS:
        s = TEST_SUBJECTS[0]
        with np.load(MMFI / ENV / s / a / "wifi.npz") as z:
            amp, gt = clean(z["amp"]), z["gt"].astype(np.float32)
        lo, hi = CLIP_FRAMES
        clip, cgt = amp[lo:hi], gt[lo:hi] - gt[lo:hi, :1]
        cp = sess.run(None, {"csi": clip})[0]
        sid = f"mmfi-{s.lower()}-{a.lower()}"
        np.savez_compressed(out_dir / f"{sid}.npz", frames=clip.astype(np.float16), gt=cgt.astype(np.float16))
        samples.append({
            "id": sid, "file": f"samples/{sid}.npz", "family": "mmfi", "activity": ACTION_NAMES[a], "model": "pose_mmfi",
            "split": "test", "recording": f"MMFi/{ENV}/{s}/{a}/wifi-csi frames {lo + 1}-{hi}",
            "subcarriers": int(clip.shape[1] * clip.shape[2]), "samples": int(clip.shape[0] * clip.shape[3]),
            "sampleRateHz": 100.0, "durationS": (hi - lo) / 10.0,
            "rateNote": "MM-Fi Wi-Fi frames at 10 Hz, each 10 packets; shown as 100 packets/s",
            "expected": {"label": ACTION_NAMES[a], "mpjpeMm": evaluate(cp, cgt)["mpjpeMm"]},
        })
    lib_path = ARTIFACTS / "library.json"
    lib = json.loads(lib_path.read_text(encoding="utf-8"))
    lib["samples"] = [s for s in lib["samples"] if s["family"] != "mmfi"] + samples
    lib["sources"]["mmfi"] = {
        "dataset": "MM-Fi",
        "licence": "CC BY-NC 4.0 (MM-Fi, Yang et al., NeurIPS 2023 Datasets and Benchmarks)",
        "hardware": "Atheros CSI tool, TP-Link N750, 5 GHz 40 MHz, 3 antennas x 114 subcarriers, 10 frames/s x 10 packets",
    }
    lib_path.write_text(json.dumps(lib, indent=2), encoding="utf-8")

    params = sum(p.numel() for p in model.parameters())
    card = {
        "id": "csi.pose_mmfi",
        "task": "3D human pose (17 Human3.6M keypoints, root-relative) regressed from one Wi-Fi CSI frame",
        "architecture": "per-sample normalisation in graph; input 3 antennas x 114 subcarriers x 10 packets as 342 channels x 10 steps; 2x Conv1d(128)+BN+ReLU, mean+max pool, MLP 256 -> 17x3",
        "params": params,
        "trainedOn": f"MM-Fi {ENV} Wi-Fi CSI + 3D keypoint ground truth, subjects {', '.join(TRAIN_SUBJECTS)}, all 27 actions",
        "split": f"subject-disjoint: train {', '.join(TRAIN_SUBJECTS)}, test {', '.join(TEST_SUBJECTS)} (same room {ENV}); fixed {args.epochs} epochs, no model selection on the test subject",
        "metrics": {
            "mpjpeMm": test["mpjpeMm"],
            "pck@100mm": test["pck@100mm"],
            "pck@150mm": test["pck@150mm"],
            "meanPoseBaselineMpjpeMm": baseline["mpjpeMm"],
        },
        "metricNotes": "Root-relative MPJPE over all frames of the held-out subject. meanPoseBaselineMpjpeMm predicts the training mean pose for every frame: the model is only useful where it beats that. Single room, 4 subjects: cross-room generalisation is not measured.",
        "report": {"test": test, "meanPoseBaseline": baseline, "perAction": per_action, "onnxMaxAbsDiff": onnx_diff,
                   "trainFrames": int(len(xtr)), "testFrames": int(len(xte)), "trainSeconds": round(time.time() - t0, 1),
                   "device": str(dev)},
        "artifact": "engine/artifacts/csi/pose_mmfi.onnx",
        "sha256": sha256(onnx_path),
        "script": "ml/csi/train_pose.py",
        "seed": SEED,
        "date": dt.date.today().isoformat(),
    }
    (ARTIFACTS / "pose.card.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    (REPORTS / "pose_mmfi.json").write_text(json.dumps(card["report"], indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
