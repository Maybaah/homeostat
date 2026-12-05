import argparse
import json
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from torch import nn

from common import AGG_MEAN, AGG_STD, APPLIANCES, ARTIFACTS, WINDOW, Seq2Point, load_house, metrics, valid_starts

RUNS = Path(__file__).resolve().parent / "runs"
HALF = WINDOW // 2


class Deployed(nn.Module):
    def __init__(self, net: Seq2Point, mean: float, std: float, max_w: float):
        super().__init__()
        self.net = net
        self.mean, self.std, self.max_w = mean, std, max_w

    def forward(self, watts: torch.Tensor) -> torch.Tensor:
        y = self.net((watts - AGG_MEAN) / AGG_STD) * self.std + self.mean
        return torch.clamp(y, 0.0, self.max_w)


def key_for(meter) -> str:
    return meter if isinstance(meter, str) else f"m{meter}"


def house_data(house: int, meter, cfg: dict, dev: torch.device) -> dict:
    h = load_house(house)
    tgt = h[key_for(meter)]
    starts = valid_starts(h["mains"], h["breaks"], tgt)
    mains = np.nan_to_num(h["mains"], nan=0.0)
    y = np.clip(np.nan_to_num(tgt, nan=0.0), 0.0, cfg["max_w"])
    return {"house": house, "starts": starts, "mains_np": mains, "y_np": y,
            "mains": torch.from_numpy((mains - AGG_MEAN) / AGG_STD).float().to(dev),
            "y": torch.from_numpy((y - cfg["mean"]) / cfg["std"]).float().to(dev), "t": h["t"]}


def gather(d: dict, starts: torch.Tensor, ar: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    return d["mains"][starts[:, None] + ar], d["y"][starts + HALF]


def predict(model: nn.Module, mains: torch.Tensor, starts: np.ndarray, ar: torch.Tensor, bs: int, dev, amp: bool = True) -> np.ndarray:
    out = np.empty(len(starts), dtype=np.float32)
    model.eval()
    with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16, enabled=amp and dev.type == "cuda"):
        for i in range(0, len(starts), bs):
            s = torch.from_numpy(starts[i:i + bs]).to(dev)
            out[i:i + bs] = model(mains[s[:, None] + ar]).float().cpu().numpy()
    return out


def train_one(name: str, max_minutes: float, steps_per_epoch: int, bs: int, seed: int, on_frac: float = 0.2) -> dict:
    cfg = APPLIANCES[name]
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    ar = torch.arange(WINDOW, device=dev)
    on_norm = (cfg["on_w"] - cfg["mean"]) / cfg["std"]

    train_sets, val_sets = [], []
    for house, meter in cfg["train"].items():
        d = house_data(house, meter, cfg, dev)
        s = d["starts"]
        cut = int(len(s) * 0.9)
        tr, va = s[:cut], s[cut:]
        va = va[va >= (tr[-1] + WINDOW if len(tr) else 0)]
        on = tr[d["y_np"][tr + HALF] >= cfg["on_w"]]
        train_sets.append({**d, "tr": tr, "on": on})
        if len(va):
            pick = rng.choice(va, size=min(len(va), 30000), replace=False)
            val_sets.append({**d, "va": np.sort(pick)})
        print(f"[{name}] h{house} train {len(tr)} (on {len(on)}) val {len(va)}", flush=True)

    net = Seq2Point().to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    best, best_state, bad, epoch = float("inf"), None, 0, 0
    t0 = time.time()
    history = []
    while True:
        epoch += 1
        net.train()
        tl = 0.0
        for _ in range(steps_per_epoch):
            xs, ys = [], []
            per = bs // len(train_sets)
            for d in train_sets:
                n_on = int(per * on_frac) if len(d["on"]) else 0
                idx = np.concatenate([rng.choice(d["tr"], per - n_on), rng.choice(d["on"], n_on) if n_on else np.zeros(0, np.int64)])
                x, y = gather(d, torch.from_numpy(idx).to(dev), ar)
                xs.append(x)
                ys.append(y)
            x, y = torch.cat(xs), torch.cat(ys)
            with torch.autocast("cuda", dtype=torch.float16, enabled=dev.type == "cuda"):
                loss = nn.functional.mse_loss(net(x).float(), y)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            tl += loss.item()
        vl, vn = 0.0, 0
        for d in val_sets:
            p = predict(net, d["mains"], d["va"], ar, 2048, dev)
            yt = d["y"][torch.from_numpy(d["va"] + HALF).to(dev)].cpu().numpy()
            vl += float(np.sum((p - yt) ** 2))
            vn += len(yt)
        vl /= max(vn, 1)
        el = (time.time() - t0) / 60
        history.append({"epoch": epoch, "train": round(tl / steps_per_epoch, 5), "val": round(vl, 5), "min": round(el, 2)})
        print(f"[{name}] epoch {epoch} train {tl / steps_per_epoch:.4f} val {vl:.4f} {el:.1f} min", flush=True)
        if vl < best - 1e-4:
            best, bad = vl, 0
            best_state = {k: v.detach().clone() for k, v in net.state_dict().items()}
        else:
            bad += 1
        if bad >= 5 or el > max_minutes:
            break
    net.load_state_dict(best_state)
    train_minutes = (time.time() - t0) / 60

    deployed = Deployed(net, cfg["mean"], cfg["std"], cfg["max_w"]).to(dev).eval()
    results = {}
    for house, meter in cfg["test"].items():
        d = house_data(house, meter, cfg, dev)
        raw = torch.from_numpy(d["mains_np"]).float().to(dev)
        s = d["starts"]
        pred = predict(deployed, raw, s, ar, 2048, dev, amp=False).astype(np.float64)
        truth = d["y_np"][s + HALF]
        m = metrics(pred, truth, cfg["on_w"])
        m.update({"windows": int(len(s)), "start": str(np.datetime64(int(d["t"][s[0] + HALF]), "ns"))[:19],
                  "end": str(np.datetime64(int(d["t"][s[-1] + HALF]), "ns"))[:19]})
        results[f"h{house}"] = m
        print(f"[{name}] TEST h{house} {m}", flush=True)
        test_mains, test_starts = d["mains_np"], s

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    onnx_path = ARTIFACTS / f"{name}.onnx"
    cpu_model = Deployed(Seq2Point(), cfg["mean"], cfg["std"], cfg["max_w"]).eval()
    cpu_model.net.load_state_dict({k: v.cpu() for k, v in net.state_dict().items()})
    torch.onnx.export(cpu_model, torch.zeros(1, WINDOW), str(onnx_path), input_names=["mains_w"], output_names=["appliance_w"],
                      dynamic_axes={"mains_w": {0: "batch"}, "appliance_w": {0: "batch"}}, opset_version=17, dynamo=False)
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    probe = rng.choice(test_starts, 2000, replace=False)
    xw = np.stack([test_mains[i:i + WINDOW] for i in probe]).astype(np.float32)
    o = sess.run(None, {"mains_w": xw})[0]
    with torch.no_grad():
        tref = cpu_model(torch.from_numpy(xw)).numpy()
    parity = float(np.max(np.abs(o - tref)))
    print(f"[{name}] onnx parity max abs diff {parity:.4f} W, size {onnx_path.stat().st_size / 1e6:.1f} MB", flush=True)

    out = {"appliance": name, "label": cfg["label"], "params": int(sum(p.numel() for p in net.parameters())),
           "train": {str(k): (v if isinstance(v, str) else f"meter {v}") for k, v in cfg["train"].items()},
           "test": results, "trainMinutes": round(train_minutes, 2), "epochs": epoch, "bestValMse": round(best, 5),
           "history": history, "onnxParityMaxAbsW": round(parity, 5), "artifact": onnx_path.name,
           "artifactBytes": onnx_path.stat().st_size, "norm": {"aggMean": AGG_MEAN, "aggStd": AGG_STD, "mean": cfg["mean"], "std": cfg["std"]},
           "onW": cfg["on_w"], "maxW": cfg["max_w"], "seed": seed, "onFraction": on_frac, "device": torch.cuda.get_device_name(0) if dev.type == "cuda" else "cpu"}
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"{name}.json").write_text(json.dumps(out, indent=2))
    del train_sets, val_sets
    torch.cuda.empty_cache()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("appliances", nargs="*", default=list(APPLIANCES))
    ap.add_argument("--minutes", type=float, default=11.0)
    ap.add_argument("--steps", type=int, default=300)
    ap.add_argument("--bs", type=int, default=512)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--on-frac", type=float, default=0.2)
    a = ap.parse_args()
    for name in a.appliances:
        bs = a.bs
        while True:
            try:
                train_one(name, a.minutes, a.steps, bs, a.seed, a.on_frac)
                break
            except torch.OutOfMemoryError:
                torch.cuda.empty_cache()
                bs //= 2
                print(f"[{name}] CUDA OOM, retrying with batch {bs}", flush=True)
                if bs < 64:
                    raise


if __name__ == "__main__":
    main()
