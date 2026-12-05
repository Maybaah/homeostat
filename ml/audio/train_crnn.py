"""Second pass: retrain the head and a causal CRNN on the extended data, compare them with the shipped model on the
same held-out clips (clean and stage/room-simulated), tune stage thresholds, measure false alarms per hour.

Writes .cache/compare.json; with --ship also exports ONNX, thresholds.json and the card (only if the best new model
beats the shipped model's held-out clip macro-F1 on the same clips).
"""

import argparse
import json
import shutil
from datetime import date

import features as F
import numpy as np
import onnxruntime as ort
import torch
import torch.nn.functional as Fn
from dataset import CLASSES, all_clips, extra_clips
from pipeline import Detector
from sklearn.metrics import precision_recall_fscore_support
from torch import nn
from train import (
    ART,
    CACHE,
    OTHER,
    PUB,
    SPEECH,
    HeadExport,
    K,
    choose_thresholds,
    class_weights,
    hysteresis_config,
    run_detector,
    selection,
    train_head,
)

HOP_S = F.PATCH_HOP / 100.0
ALERTS = [c for c in CLASSES if c not in ("speech", "other")]
DEMO = ("running_water", "impact")
NONTARGET = {"speech", "other:Music", "other:Laughter", "other:Clapping", "laughing", "clapping", "crying_baby",
             "coughing", "sneezing", "breathing", "snoring", "fa:Applause", "fa:Music", "fa:Crowd", "fa:Cheering", "fa:Speech"}
D_PROJ, D_HID = 64, 64
STATE = 2 * D_PROJ + D_HID
torch.manual_seed(4180)
torch.set_num_threads(3)


class CRNN(nn.Module):
    """Frozen YAMNet trunk -> per-window projection -> causal conv (3 windows, no look-ahead) -> GRU -> frame logits."""

    def __init__(self):
        super().__init__()
        self.proj = nn.Sequential(nn.Dropout(0.2), nn.Linear(1024, D_PROJ), nn.ReLU())
        self.conv = nn.Conv1d(D_PROJ, D_PROJ, 3)
        self.gru = nn.GRU(D_PROJ, D_HID, batch_first=True)
        self.drop = nn.Dropout(0.2)
        self.out = nn.Linear(D_HID, K)

    def forward(self, x, h=None):
        z = self.proj(x)
        zc = torch.relu(self.conv(Fn.pad(z.transpose(1, 2), (2, 0)))).transpose(1, 2) + z
        y, h = self.gru(zc, h)
        return self.out(self.drop(y)), h


class CRNNStep(nn.Module):
    """Streaming form: state = [z(t-2), z(t-1), GRU hidden], one 0.96 s window per call."""

    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, embedding, state):
        z = self.m.proj(embedding)
        p2, p1, h = state[:, 0, :D_PROJ], state[:, 0, D_PROJ:2 * D_PROJ], state[:, :, 2 * D_PROJ:]
        zc = torch.relu(self.m.conv(torch.stack([p2, p1, z], dim=2)))[:, :, 0] + z
        y, h2 = self.m.gru(zc[:, None, :], h)
        return torch.softmax(self.m.out(y[:, 0]), dim=-1), torch.cat([p1, z, h2[0]], dim=-1)[:, None, :]


def load_all():
    old = np.load(CACHE / "embeddings.npz")
    base = np.load(CACHE / "embeddings_room_base.npz")
    extra = np.load(CACHE / "embeddings_room_extra.npz")
    parts = []
    for z, is_old in ((old, True), (base, False), (extra, False)):
        p = {k: z[k] for k in ("emb", "rms", "label", "clip", "patch", "version", "split")}
        p["speech_as"] = z["scores"][:, 0].astype(np.float32)
        parts.append(p)
    d = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    clips = all_clips() + extra_clips()
    assert list(extra["clip_ids"]) == [c.id for c in clips], "manifest changed since embed_room.py"
    return d, clips


def groups(d, mask):
    idx = np.flatnonzero(mask)
    key = d["clip"][idx].astype(np.int64) * 8 + d["version"][idx]
    order = np.lexsort((d["patch"][idx], key))
    idx, key = idx[order], key[order]
    cuts = np.flatnonzero(np.diff(key)) + 1
    return {int(k[0]): g for k, g in zip(np.split(key, cuts), np.split(idx, cuts))}


def train_crnn(d, target, tr_groups, va_groups, epochs, rng):
    m = CRNN()
    opt = torch.optim.AdamW(m.parameters(), 2e-3, weight_decay=1e-3)
    lossf = nn.CrossEntropyLoss(weight=class_weights(target[np.concatenate(list(tr_groups.values()))]), ignore_index=-100)
    keys = list(tr_groups)
    emb = d["emb"]
    best, best_state = -1.0, None
    for ep in range(epochs):
        m.train()
        for _ in range(60):
            xs, ys = [], []
            for _ in range(64):
                seq = []
                for _ in range(rng.integers(1, 4)):
                    g = tr_groups[keys[rng.integers(len(keys))]]
                    n = int(rng.integers(4, 17))
                    s = int(rng.integers(0, max(1, len(g) - n + 1)))
                    seq.append(g[s:s + n])
                seq = np.concatenate(seq)[:32]
                xs.append(np.pad(emb[seq].astype(np.float32), ((0, 32 - len(seq)), (0, 0))))
                ys.append(np.pad(target[seq], (0, 32 - len(seq)), constant_values=-100))
            logits, _ = m(torch.tensor(np.stack(xs)))
            loss = lossf(logits.reshape(-1, K), torch.tensor(np.stack(ys)).reshape(-1))
            opt.zero_grad()
            loss.backward()
            opt.step()
        m.eval()
        vp = crnn_probs(m, d, va_groups)
        f1 = clip_scores(vp, d, va_groups)["macroF1"]
        if f1 > best:
            best, best_state = f1, {k: v.clone() for k, v in m.state_dict().items()}
        print("crnn epoch", ep, round(f1, 4), flush=True)
    m.load_state_dict(best_state)
    m.eval()
    return m, best


def crnn_probs(m, d, gs):
    out = {}
    with torch.no_grad():
        for k, g in gs.items():
            y, _ = m(torch.tensor(d["emb"][g].astype(np.float32))[None])
            out[k] = torch.softmax(y[0], -1).numpy()
    return out


def frame_probs(fn, d, gs):
    allidx = np.concatenate(list(gs.values()))
    p = fn(d["emb"][allidx].astype(np.float32))
    out, i = {}, 0
    for k, g in gs.items():
        out[k] = p[i:i + len(g)]
        i += len(g)
    return out


def ema(p, a=0.5):
    out = p.copy()
    for t in range(1, len(p)):
        out[t] = a * p[t] + (1 - a) * out[t - 1]
    return out


def clip_scores(probs, d, gs):
    """Clip label = argmax of (max over non-silent windows, 'other' = mean), the protocol of the first pass."""
    ys, ps = [], []
    for k, g in gs.items():
        pr = probs[k]
        loud = d["rms"][g] >= -55.0
        pr = pr[loud] if loud.any() else pr
        s = pr.max(0)
        s[OTHER] = pr[:, OTHER].mean()
        ys.append(int(d["label"][g[0]]))
        ps.append(int(s.argmax()))
    ys, ps = np.array(ys), np.array(ps)
    prec, rec, f1, sup = precision_recall_fscore_support(ys, ps, labels=list(range(K)), zero_division=0)
    return {"clips": len(ys), "accuracy": round(float((ys == ps).mean()), 4), "macroF1": round(float(f1.mean()), 4),
            "perClass": {CLASSES[c]: {"precision": round(float(prec[c]), 3), "recall": round(float(rec[c]), 3),
                                      "f1": round(float(f1[c]), 3), "support": int(sup[c])} for c in range(K)}}


def stream(probs, d, gs, cfg, head_speech=None):
    """Run the browser detector over all groups back to back (speech gate as in the browser); count alerts."""
    det = Detector()
    t_ms, starts, fired = 0.0, 0, {}
    for k, g in gs.items():
        pr = probs[k]
        for i, idx in enumerate(g):
            t_ms += HOP_S * 1000
            hs = head_speech[k][i] if head_speech is not None else pr[i, SPEECH]
            if d["speech_as"][idx] >= 0.5 or hs >= 0.5:
                continue
            started, _ = det.step(t_ms, {c: float(pr[i, CLASSES.index(c)]) for c in cfg}, cfg)
            for cid, _ in started:
                starts += 1
                fired.setdefault(k, set()).add(cid)
    return starts, t_ms / 3.6e6, fired


def stability(probs_fn, d, gs, cfg, rng, n=300, length=24):
    keys = list(gs)
    seqs = []
    for _ in range(n):
        idx = []
        while len(idx) < length:
            idx += list(gs[keys[rng.integers(len(keys))]])
        seqs.append(idx[:length])
    seqs = np.array(seqs)
    p = probs_fn(seqs)
    act = run_detector(p, cfg)
    toggles = np.abs(np.diff(act.astype(np.int8), axis=1)).sum()
    return round(float(toggles / (seqs.size * HOP_S / 60.0)), 2)


def tune(probs_va, d, va_groups, target, nontarget_groups, nontarget_probs, head_speech_nt):
    yv = np.concatenate([target[g] for g in va_groups.values()])
    pv = np.concatenate([probs_va[k] for k in va_groups])
    keep = yv >= 0
    th = choose_thresholds(pv[keep], yv[keep])
    cfg = hysteresis_config(th)
    for c in ALERTS:
        for _ in range(30):
            starts, hours, _ = stream(nontarget_probs, d, nontarget_groups, {c: cfg[c]}, head_speech_nt)
            if starts / max(hours, 1e-9) <= 2.0 or cfg[c]["on"] >= 0.95:
                break
            cfg[c]["on"] = round(min(0.95, cfg[c]["on"] + 0.025), 3)
            cfg[c]["off"] = round(max(0.15, cfg[c]["on"] * 0.6), 3)
    return cfg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--crnn-epochs", type=int, default=15)
    ap.add_argument("--ship", action="store_true")
    args = ap.parse_args()
    rng = np.random.default_rng(4180)
    d, clips = load_all()
    n_base = int(np.load(CACHE / "embeddings_room_extra.npz")["n_base"])
    target, silent = selection(d)
    split, ver = d["split"], d["version"]
    detail = np.array([c.detail for c in clips])

    tr = (split == 0) & (target >= 0)
    drop = np.flatnonzero(silent & tr)
    rng.shuffle(drop)
    tr[drop[int(0.15 * (tr & (target == OTHER) & ~silent).sum()):]] = False
    va_mask = (split == 1) & np.isin(ver, (0, 3))
    print("train patches", int(tr.sum()), np.bincount(target[tr], minlength=K).tolist(), flush=True)

    head, _ = train_head(d["emb"][tr].astype(np.float32), target[tr], d["emb"][va_mask & (target >= 0)].astype(np.float32),
                         target[va_mask & (target >= 0)], args.epochs)

    def head_fn(x):
        with torch.no_grad():
            return torch.softmax(head(torch.tensor(x)), -1).numpy()

    old_head = ort.InferenceSession(str(CACHE / "shipped_v1" / "home_head.onnx"), providers=["CPUExecutionProvider"])
    old_tmp = ort.InferenceSession(str(CACHE / "shipped_v1" / "home_temporal.onnx"), providers=["CPUExecutionProvider"])

    def old_fn(x):
        return np.concatenate([old_head.run(None, {"embeddings": x[i:i + 4096]})[0] for i in range(0, len(x), 4096)])

    def old_gru_probs(gs):
        out = {}
        for k, g in gs.items():
            st = np.zeros((1, 1, 64), np.float32)
            rows = []
            for e in d["emb"][g].astype(np.float32):
                p, st = old_tmp.run(None, {"embedding": e[None], "state": st})
                rows.append(p[0])
            out[k] = np.array(rows)
        return out

    tr_groups = groups(d, (split == 0) & np.isin(ver, (0, 1, 2, 3)))
    va_groups = groups(d, va_mask)
    crnn, _ = train_crnn(d, target, tr_groups, va_groups, args.crnn_epochs, rng)

    models = {
        "shipped (v1 head)": lambda gs: frame_probs(old_fn, d, gs),
        "shipped (v1 GRU)": old_gru_probs,
        "new head": lambda gs: frame_probs(head_fn, d, gs),
        "new CRNN": lambda gs: crnn_probs(crnn, d, gs),
    }
    test_sets = {}
    for vname, v in (("clean", 0), ("noisy", 3)):
        g_all = groups(d, (split == 2) & (ver == v))
        test_sets[f"heldout_v1_{vname}"] = {k: g for k, g in g_all.items() if k // 8 < n_base}
        test_sets[f"heldout_v2_{vname}"] = g_all
    results = {name: {s: clip_scores(fn(gs), d, gs) for s, gs in test_sets.items()} for name, fn in models.items()}
    for name in results:
        print(name, {s: (r["accuracy"], r["macroF1"]) for s, r in results[name].items()}, flush=True)

    nt_va = groups(d, va_mask & np.isin(d["clip"], np.flatnonzero(np.isin(detail, list(NONTARGET)))))
    fa_sets = {"clean": groups(d, (split == 3) & (ver == 0)), "noisy": groups(d, (split == 3) & (ver == 3))}
    stage = {}
    cfgs = {}
    for name in ("shipped (v1 head)", "new head", "new CRNN"):
        fn = models[name]
        hs_fn = models["new head"] if name != "shipped (v1 head)" else fn
        pv = fn(va_groups)
        if name == "new head":
            pv = {k: ema(v) for k, v in pv.items()}
        p_nt = fn(nt_va)
        if name == "new head":
            p_nt = {k: ema(v) for k, v in p_nt.items()}
        hs_nt = {k: v[:, SPEECH] for k, v in hs_fn(nt_va).items()}
        cfg = tune(pv, d, va_groups, target, nt_va, p_nt, hs_nt)
        cfgs[name] = cfg
        row = {}
        for vname, gs in fa_sets.items():
            p = fn(gs)
            if name == "new head":
                p = {k: ema(v) for k, v in p.items()}
            hs = {k: v[:, SPEECH] for k, v in hs_fn(gs).items()}
            starts, hours, _ = stream(p, d, gs, {c: cfg[c] for c in ALERTS}, hs)
            row[f"falseAlarmsPerHour_{vname}"] = round(starts / hours, 2)
            row[f"nonTargetHours_{vname}"] = round(hours, 3)
        for vname in ("clean", "noisy"):
            gs = test_sets[f"heldout_v2_{vname}"]
            p = fn(gs)
            if name == "new head":
                p = {k: ema(v) for k, v in p.items()}
            hs = {k: v[:, SPEECH] for k, v in hs_fn(gs).items()}
            for c in DEMO:
                sub = {k: g for k, g in gs.items() if CLASSES[d["label"][g[0]]] == c}
                fired = 0
                for k, g in sub.items():
                    _, _, f = stream({k: p[k]}, d, {k: g}, {c: cfg[c]}, {k: hs[k]})
                    fired += int(c in f.get(k, set()))
                row[f"{c}_fires_{vname}"] = round(fired / max(len(sub), 1), 3)
            if name == "new CRNN":
                row[f"togglesPerMinute_{vname}"] = stability(
                    lambda s: np.stack([crnn_probs(crnn, d, {0: q})[0] for q in s]), d, gs, cfg, np.random.default_rng(1))
            else:
                f = old_fn if name.startswith("shipped") else head_fn
                row[f"togglesPerMinute_{vname}"] = stability(
                    lambda s, f=f: np.stack([ema(f(d["emb"][q].astype(np.float32))) for q in s]), d, gs, cfg,
                    np.random.default_rng(1))
        stage[name] = row
        print(name, row, flush=True)

    out = {"results": results, "stage": stage, "thresholds": cfgs,
           "trainPatches": int(tr.sum()), "trainClips": len({k // 8 for k in tr_groups})}
    (CACHE / "compare.json").write_text(json.dumps(out, indent=1))
    torch.save({"head": head.state_dict(), "crnn": crnn.state_dict()}, CACHE / "v2_models.pt")
    if args.ship:
        ship(out, head, crnn)


def ship(out, head, crnn):
    v1 = out["results"]["shipped (v1 head)"]["heldout_v2_clean"]["macroF1"]
    cand = {n: out["results"][n]["heldout_v2_clean"]["macroF1"] for n in ("new head", "new CRNN")}
    best = max(cand, key=cand.get)
    if cand[best] <= v1:
        print("not shipping: best new", cand, "<= shipped", v1)
        return
    torch.onnx.export(HeadExport(head), (torch.zeros(2, 1024),), str(ART / "home_head.onnx"), input_names=["embeddings"],
                      output_names=["probs"], dynamic_axes={"embeddings": {0: "n"}, "probs": {0: "n"}}, opset_version=17, dynamo=False)
    torch.onnx.export(CRNNStep(crnn), (torch.zeros(1, 1024), torch.zeros(1, 1, STATE)), str(ART / "home_temporal.onnx"),
                      input_names=["embedding", "state"], output_names=["probs", "state_out"], opset_version=17, dynamo=False)
    for f in ("home_head.onnx", "home_temporal.onnx"):
        shutil.copy(ART / f, PUB / f)
    th = json.loads((ART / "thresholds.json").read_text())
    use_temporal = best == "new CRNN"
    th["hysteresis"] = out["thresholds"][best]
    th["temporalState"] = STATE
    th["useTemporal"] = use_temporal
    th["model"] = {"ships": best, "version": 2, "date": str(date.today())}
    for p in (ART / "thresholds.json", PUB / "thresholds.json"):
        p.write_text(json.dumps(th, indent=1))
    card = json.loads((ART / "card.json").read_text())
    prev = {k: v for k, v in card.items() if k != "previous"}
    r = out["results"]
    card.update({
        "previous": prev,
        "ships": best,
        "metrics": {"clipAccuracy": r[best]["heldout_v2_clean"]["accuracy"], "clipMacroF1": r[best]["heldout_v2_clean"]["macroF1"],
                    "clipMacroF1Noisy": r[best]["heldout_v2_noisy"]["macroF1"], "testClips": r[best]["heldout_v2_clean"]["clips"]},
        "comparison": {"protocol": "clip label = argmax(max over non-silent windows; 'other' = mean). heldout_v1 = the 1279 "
                                   "clips of the first pass; heldout_v2 = v1 + new FSD50K eval clips for weak classes. noisy = the "
                                   "same clips through room.stage (synthetic RIR, laptop band-limit, held-out domestic noise 0-20 dB SNR, gain).",
                       "rows": {n: {s: {"accuracy": v["accuracy"], "macroF1": v["macroF1"]} for s, v in rs.items()} for n, rs in r.items()},
                       "perClass": {n: rs["heldout_v2_clean"]["perClass"] for n, rs in r.items()},
                       "perClassNoisy": {n: rs["heldout_v2_noisy"]["perClass"] for n, rs in r.items()}},
        "stage": out["stage"],
    })
    (ART / "card.json").write_text(json.dumps(card, indent=1))
    print("shipped", best, cand)


if __name__ == "__main__":
    main()
