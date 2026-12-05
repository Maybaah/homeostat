import argparse
import json
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from torch import nn

from common import AGG_MEAN, AGG_STD, APPLIANCES, WINDOW, Seq2Point, metrics
from train import house_data

RUNS = Path(__file__).resolve().parent / "runs" / "state"
HALF = WINDOW // 2
LAG = 5
TEST_STRIDE = 5
MIN_ON_GRID = (1, 2, 3, 5, 8, 12, 20, 30)
P_GRID = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


class Seq2PointState(nn.Module):
    """seq2point trunk with two heads: power regression and on/off logit; the power is gated by the on probability."""

    def __init__(self):
        super().__init__()
        self.base = Seq2Point()
        self.base.head[-1] = nn.Linear(128, 2)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        o = self.base.head(self.base.conv(x.unsqueeze(1)))
        return o[:, 0], o[:, 1]


class Deployed(nn.Module):
    def __init__(self, net: Seq2PointState, mean: float, std: float, max_w: float):
        super().__init__()
        self.net, self.mean, self.std, self.max_w = net, mean, std, max_w

    def forward(self, watts: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        reg, logit = self.net((watts - AGG_MEAN) / AGG_STD)
        p = torch.sigmoid(logit)
        return torch.clamp(reg * self.std + self.mean, 0.0, self.max_w) * p, p


def window_index(starts: torch.Tensor, ar: torch.Tensor, lag: torch.Tensor | None) -> torch.Tensor:
    idx = starts[:, None] + ar
    if lag is None:
        return idx
    newest = (starts + HALF + lag)[:, None]
    return torch.where(idx > newest, 2 * newest - idx, idx)


def add_rects(x: torch.Tensor, ar: torch.Tensor, gen: torch.Generator, kettle_like: bool, frac: float) -> torch.Tensor:
    n = x.shape[0]
    dev = x.device
    use = (torch.rand(n, device=dev, generator=gen) < frac).float()
    if kettle_like:
        length = torch.randint(12, 50, (n,), device=dev, generator=gen)
        amp = 1800 + 1400 * torch.rand(n, device=dev, generator=gen)
        near = torch.rand(n, device=dev, generator=gen) < 0.7
        start_near = HALF - length + torch.randint(0, 60, (n,), device=dev, generator=gen) - 20
        start_any = torch.randint(0, WINDOW, (n,), device=dev, generator=gen)
        start = torch.where(near, start_near, start_any)
    else:
        length = torch.randint(20, WINDOW, (n,), device=dev, generator=gen)
        amp = 100 + 1400 * torch.rand(n, device=dev, generator=gen)
        start = torch.randint(-WINDOW // 2, WINDOW, (n,), device=dev, generator=gen)
    mask = ((ar[None, :] >= start[:, None]) & (ar[None, :] < (start + length)[:, None])).float()
    return x + mask * (amp * use / AGG_STD)[:, None]


def run_model(model: nn.Module, mains: torch.Tensor, starts: np.ndarray, ar: torch.Tensor, dev, lag: int | None,
              bs: int = 2048) -> tuple[np.ndarray, np.ndarray]:
    w, p = np.empty(len(starts), np.float32), np.empty(len(starts), np.float32)
    model.eval()
    with torch.no_grad():
        for i in range(0, len(starts), bs):
            s = torch.from_numpy(starts[i:i + bs]).to(dev)
            lt = None if lag is None else torch.full_like(s, lag)
            a, b = model(mains[window_index(s, ar, lt)])
            w[i:i + bs], p[i:i + bs] = a.float().cpu().numpy(), b.float().cpu().numpy()
    return w, p


def debounce(raw: np.ndarray, min_on: int, min_off: int = 2) -> np.ndarray:
    out = np.zeros(len(raw), dtype=bool)
    state, streak = False, 0
    for i, r in enumerate(raw.tolist()):
        if r != state:
            streak += 1
            if streak >= (min_on if r else min_off):
                state, streak = r, 0
        else:
            streak = 0
        out[i] = state
    return out


def f1(pred_on: np.ndarray, true_on: np.ndarray) -> float:
    tp = float(np.sum(pred_on & true_on))
    fp = float(np.sum(pred_on & ~true_on))
    fn = float(np.sum(~pred_on & true_on))
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def train_one(name: str, max_minutes: float, steps: int, bs: int, seed: int) -> dict:
    cfg = APPLIANCES[name]
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    gen = torch.Generator(device=dev).manual_seed(seed)
    ar = torch.arange(WINDOW, device=dev)
    kettle = name == "kettle"

    train_sets, val_sets = [], []
    for house, meter in cfg["train"].items():
        d = house_data(house, meter, cfg, dev)
        s = d["starts"]
        cut = int(len(s) * 0.9)
        tr, va = s[:cut], s[cut:]
        va = va[va >= (tr[-1] + WINDOW if len(tr) else 0)]
        ymid = d["y_np"][tr + HALF]
        on = tr[ymid >= cfg["on_w"]]
        hard = tr[(ymid < cfg["on_w"]) & (d["mains_np"][tr + HALF] - ymid >= 1500)]
        train_sets.append({**d, "tr": tr, "on": on, "hard": hard})
        val_sets.append({**d, "va": va, "raw": torch.from_numpy(d["mains_np"]).float().to(dev)})
        print(f"[{name}] h{house} train {len(tr)} on {len(on)} hard {len(hard)} val {len(va)}", flush=True)

    net = Seq2PointState().to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    on_norm = (cfg["on_w"] - cfg["mean"]) / cfg["std"]
    off_norm = -cfg["mean"] / cfg["std"]
    vpick = [np.sort(rng.choice(d["va"], size=min(len(d["va"]), 20000), replace=False)) for d in val_sets]
    best, best_state, bad, epoch, history = float("inf"), None, 0, 0, []
    t0 = time.time()
    while True:
        epoch += 1
        net.train()
        tl = 0.0
        for _ in range(steps):
            xs, ys = [], []
            per = bs // len(train_sets)
            for d in train_sets:
                n_on = per // 3 if len(d["on"]) else 0
                n_hard = per // 4 if len(d["hard"]) else 0
                idx = np.concatenate([rng.choice(d["tr"], per - n_on - n_hard),
                                      rng.choice(d["on"], n_on) if n_on else np.zeros(0, np.int64),
                                      rng.choice(d["hard"], n_hard) if n_hard else np.zeros(0, np.int64)])
                st = torch.from_numpy(idx).to(dev)
                lag = torch.randint(0, 11, (len(idx),), device=dev, generator=gen)
                mirror = torch.rand(len(idx), device=dev, generator=gen) < 0.5
                wi = torch.where(mirror[:, None], window_index(st, ar, lag), window_index(st, ar, None))
                xs.append(d["mains"][wi])
                ys.append(d["y"][st + HALF])
            x, y = torch.cat(xs), torch.cat(ys)
            if kettle:
                x = add_rects(add_rects(x, ar, gen, False, 0.5), ar, gen, False, 0.3)
            else:
                x = add_rects(x, ar, gen, True, 0.4)
            with torch.autocast("cuda", dtype=torch.float16, enabled=dev.type == "cuda"):
                reg, logit = net(x)
            reg, logit = reg.float(), logit.float()
            target_on = (y >= on_norm - 1e-6).float()
            gated = (reg - off_norm) * torch.sigmoid(logit) + off_norm
            loss = nn.functional.mse_loss(gated, y) + nn.functional.mse_loss(reg, y) * 0.5 \
                + nn.functional.binary_cross_entropy_with_logits(logit, target_on)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            tl += loss.item()
        vl, vn = 0.0, 0
        dep = Deployed(net, cfg["mean"], cfg["std"], cfg["max_w"]).eval()
        for d, vp in zip(val_sets, vpick):
            w, p = run_model(dep, d["raw"], vp, ar, dev, None)
            yt = d["y_np"][vp + HALF]
            ton = yt >= cfg["on_w"]
            vl += float(np.sum(((w - yt) / cfg["std"]) ** 2)) + float(
                -np.sum(ton * np.log(p + 1e-6) + (~ton) * np.log(1 - p + 1e-6)))
            vn += len(yt)
        vl /= max(vn, 1)
        el = (time.time() - t0) / 60
        history.append({"epoch": epoch, "train": round(tl / steps, 5), "val": round(vl, 5), "min": round(el, 2)})
        print(f"[{name}] epoch {epoch} train {tl / steps:.4f} val {vl:.4f} {el:.1f} min", flush=True)
        if vl < best - 1e-4:
            best, bad = vl, 0
            best_state = {k: v.detach().clone() for k, v in net.state_dict().items()}
        else:
            bad += 1
        if bad >= 6 or el > max_minutes:
            break
    net.load_state_dict(best_state)
    train_minutes = (time.time() - t0) / 60
    dep = Deployed(net, cfg["mean"], cfg["std"], cfg["max_w"]).eval()

    vp_all, vt_all = [], []
    for d in val_sets:
        va = d["va"][:100000]
        _, p = run_model(dep, d["raw"], va, ar, dev, LAG)
        vp_all.append(p)
        vt_all.append(d["y_np"][va + HALF] >= cfg["on_w"])
    best_tune = (-1.0, 0.5, 2)
    for thr in P_GRID:
        for mo in MIN_ON_GRID:
            score = f1(np.concatenate([debounce(p >= thr, mo) for p in vp_all]), np.concatenate(vt_all))
            if score > best_tune[0]:
                best_tune = (score, thr, mo)
    val_f1, det_p, min_on = best_tune
    print(f"[{name}] val reflect-{LAG} tuned p {det_p} minOn {min_on} F1 {val_f1:.4f}", flush=True)

    results = {}
    for house, meter in cfg["test"].items():
        d = house_data(house, meter, cfg, dev)
        raw = torch.from_numpy(d["mains_np"]).float().to(dev)
        s = d["starts"][::TEST_STRIDE]
        truth = d["y_np"][s + HALF].astype(np.float64)
        ton = truth >= cfg["on_w"]
        for mode, lag in (("offline", None), (f"reflect-{LAG}", LAG)):
            w, p = run_model(dep, raw, s, ar, dev, lag)
            m = metrics(w, truth, cfg["on_w"])
            m["f1Watts"] = m.pop("f1")
            m.pop("precision"), m.pop("recall")
            m["f1"] = round(f1(p >= 0.5, ton), 4)
            m["f1AtDetectP"] = round(f1(p >= det_p, ton), 4)
            if lag is not None:
                m["f1Detector"] = round(f1(debounce(p >= det_p, min_on), ton), 4)
            m["windows"] = int(len(s))
            results[mode] = m
            print(f"[{name}] TEST h{house} {mode} {m}", flush=True)
        test_mains, test_starts = d["mains_np"], s

    RUNS.mkdir(parents=True, exist_ok=True)
    onnx_path = RUNS / f"{name}.onnx"
    cpu_model = Deployed(Seq2PointState(), cfg["mean"], cfg["std"], cfg["max_w"]).eval()
    cpu_model.net.load_state_dict({k: v.cpu() for k, v in net.state_dict().items()})
    torch.onnx.export(cpu_model, torch.zeros(1, WINDOW), str(onnx_path), input_names=["mains_w"],
                      output_names=["appliance_w", "on_prob"],
                      dynamic_axes={"mains_w": {0: "batch"}, "appliance_w": {0: "batch"}, "on_prob": {0: "batch"}},
                      opset_version=17, dynamo=False)
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    probe = rng.choice(test_starts, 2000, replace=False)
    xw = np.stack([test_mains[i:i + WINDOW] for i in probe]).astype(np.float32)
    o = sess.run(None, {"mains_w": xw})[0]
    with torch.no_grad():
        tref = cpu_model(torch.from_numpy(xw))[0].numpy()
    parity = float(np.max(np.abs(o - tref)))
    print(f"[{name}] onnx parity {parity:.4f} W, {onnx_path.stat().st_size / 1e6:.1f} MB", flush=True)

    out = {"appliance": name, "params": int(sum(p.numel() for p in net.parameters())), "test": results,
           "detectP": det_p, "minOnSamples": min_on, "valF1Detector": round(val_f1, 4),
           "trainMinutes": round(train_minutes, 2), "epochs": epoch, "bestVal": round(best, 5), "history": history,
           "onnxParityMaxAbsW": round(parity, 5), "artifactBytes": onnx_path.stat().st_size, "seed": seed,
           "batch": bs, "testStride": TEST_STRIDE, "augment": "busy base-load rectangles" if kettle else "kettle-like rectangles near midpoint",
           "device": torch.cuda.get_device_name(0) if dev.type == "cuda" else "cpu"}
    (RUNS / f"{name}.json").write_text(json.dumps(out, indent=2))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("appliances", nargs="*", default=list(APPLIANCES))
    ap.add_argument("--minutes", type=float, default=9.0)
    ap.add_argument("--steps", type=int, default=300)
    ap.add_argument("--bs", type=int, default=256)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    for name in a.appliances:
        bs = a.bs
        while True:
            try:
                train_one(name, a.minutes, a.steps, bs, a.seed)
                break
            except torch.OutOfMemoryError:
                torch.cuda.empty_cache()
                bs //= 2
                print(f"[{name}] CUDA OOM, retrying with batch {bs}", flush=True)
                if bs < 32:
                    raise


if __name__ == "__main__":
    main()
