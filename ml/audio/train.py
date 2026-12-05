"""Train the home-event head (MLP) and the streaming GRU smoother on YAMNet embeddings; export ONNX, thresholds and card."""

import argparse
import json
import shutil
import time
from datetime import date
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, roc_auc_score

import features as F
from dataset import CLASSES, EVENT_LIKE, HOME_EVENT, LABELS, all_clips

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CACHE = HERE / ".cache"
ART = REPO / "engine" / "artifacts" / "audio"
PUB = REPO / "frontend" / "public" / "models" / "audio"
SILENCE_DB = -55.0
OTHER = CLASSES.index("other")
SPEECH = CLASSES.index("speech")
K = len(CLASSES)
torch.manual_seed(418)


def selection(d):
    """Per-patch training label: event-like clips keep their loudest third, silent patches become 'other'."""
    label = d["label"].astype(np.int64).copy()
    rms = d["rms"]
    silent = rms < SILENCE_DB
    keep = np.ones(len(label), bool)
    key = d["clip"].astype(np.int64) * 8 + d["version"]
    order = np.argsort(key, kind="stable")
    bounds = np.flatnonzero(np.diff(key[order])) + 1
    for grp in np.split(order, bounds):
        cls = CLASSES[label[grp[0]]]
        loud = grp[~silent[grp]]
        if cls in EVENT_LIKE and len(loud):
            k = max(1, int(np.ceil(0.34 * len(loud))))
            top = loud[np.argsort(-rms[loud])[:k]]
            keep[loud] = False
            keep[top] = True
    label[silent] = OTHER
    target = np.where(keep, label, -100)
    return target, silent


class Head(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Dropout(0.1), nn.Linear(1024, 256), nn.ReLU(), nn.Dropout(0.3), nn.Linear(256, K))

    def forward(self, x):
        return self.net(x)


class Temporal(nn.Module):
    def __init__(self):
        super().__init__()
        self.inp = nn.Sequential(nn.Dropout(0.1), nn.Linear(1024, 128), nn.ReLU())
        self.gru = nn.GRU(128, 64, batch_first=True)
        self.out = nn.Linear(64, K)

    def forward(self, x, h=None):
        y, h = self.gru(self.inp(x), h)
        return self.out(y), h


class HeadExport(nn.Module):
    def __init__(self, head):
        super().__init__()
        self.head = head

    def forward(self, embeddings):
        return torch.softmax(self.head(embeddings), dim=-1)


class TemporalStep(nn.Module):
    def __init__(self, t):
        super().__init__()
        self.t = t

    def forward(self, embedding, state):
        y, h = self.t(embedding[:, None, :], state)
        return torch.softmax(y[:, 0], dim=-1), h


def class_weights(y):
    counts = np.bincount(y[y >= 0], minlength=K).astype(np.float64)
    w = 1.0 / np.sqrt(np.maximum(counts, 1))
    return torch.tensor(w / w.mean(), dtype=torch.float32)


def macro_f1(y, p, labels):
    return float(np.mean(precision_recall_fscore_support(y, p, labels=labels, zero_division=0)[2]))


def train_head(X, y, Xv, yv, epochs):
    m = Head()
    opt = torch.optim.AdamW(m.parameters(), 1e-3, weight_decay=1e-3)
    lossf = nn.CrossEntropyLoss(weight=class_weights(y))
    Xt, yt = torch.tensor(X), torch.tensor(y)
    best, best_state = -1, None
    for ep in range(epochs):
        m.train()
        perm = torch.randperm(len(Xt))
        for i in range(0, len(perm), 256):
            b = perm[i:i + 256]
            opt.zero_grad()
            lossf(m(Xt[b]), yt[b]).backward()
            opt.step()
        m.eval()
        with torch.no_grad():
            pv = m(torch.tensor(Xv)).argmax(1).numpy()
        f1 = macro_f1(yv, pv, list(range(K)))
        if f1 > best:
            best, best_state = f1, {k: v.clone() for k, v in m.state_dict().items()}
    m.load_state_dict(best_state)
    m.eval()
    return m, best


def make_sequences(d, target, idx_mask, n_seq, length, rng):
    key = d["clip"].astype(np.int64) * 8 + d["version"]
    sel = np.flatnonzero(idx_mask)
    order = sel[np.lexsort((d["patch"][sel], key[sel]))]
    bounds = np.flatnonzero(np.diff(key[order])) + 1
    groups = [g for g in np.split(order, bounds) if (target[g] >= 0).any()]
    by_cls = {}
    for g in groups:
        by_cls.setdefault(int(d["label"][g[0]]), []).append(g)
    classes = sorted(by_cls)
    seqs = []
    for _ in range(n_seq):
        parts, total = [], 0
        while total < length:
            c = classes[rng.integers(len(classes))] if rng.random() < 0.7 else OTHER
            pool = by_cls.get(c) or by_cls[classes[0]]
            g = pool[rng.integers(len(pool))]
            g = g[: rng.integers(2, 9)]
            parts.append(g)
            total += len(g)
        seqs.append(np.concatenate(parts)[:length])
    return np.stack(seqs)


def train_temporal(d, target, train_seq, val_seq, epochs):
    m = Temporal()
    opt = torch.optim.AdamW(m.parameters(), 1e-3, weight_decay=1e-3)
    lossf = nn.CrossEntropyLoss(weight=class_weights(target[train_seq.ravel()]), ignore_index=-100)
    E = torch.tensor(d["emb"].astype(np.float32))
    T = torch.tensor(target)
    best, best_state = -1, None
    for ep in range(epochs):
        m.train()
        perm = np.random.default_rng(ep).permutation(len(train_seq))
        for i in range(0, len(perm), 64):
            s = torch.tensor(train_seq[perm[i:i + 64]])
            opt.zero_grad()
            out, _ = m(E[s])
            lossf(out.reshape(-1, K), T[s].reshape(-1)).backward()
            opt.step()
        m.eval()
        with torch.no_grad():
            pv = m(E[torch.tensor(val_seq)])[0].argmax(-1).numpy().ravel()
        yv = target[val_seq.ravel()]
        ok = yv >= 0
        f1 = macro_f1(yv[ok], pv[ok], list(range(K)))
        if f1 > best:
            best, best_state = f1, {k: v.clone() for k, v in m.state_dict().items()}
    m.load_state_dict(best_state)
    m.eval()
    return m, best


def seq_probs_temporal(m, d, seqs):
    with torch.no_grad():
        return torch.softmax(m(torch.tensor(d["emb"][seqs].astype(np.float32)))[0], -1).numpy()


def seq_probs_head(m, d, seqs, alpha=None):
    with torch.no_grad():
        p = torch.softmax(m(torch.tensor(d["emb"][seqs].astype(np.float32))), -1).numpy()
    if alpha is None:
        return p
    out = p.copy()
    for t in range(1, p.shape[1]):
        out[:, t] = alpha * p[:, t] + (1 - alpha) * out[:, t - 1]
    return out


def choose_thresholds(p, y):
    th = {}
    for c in range(K):
        if c in (OTHER, SPEECH):
            continue
        pos = y == c
        best = (0.0, 0.6)
        if pos.sum() >= 3:
            for t in np.arange(0.3, 0.96, 0.025):
                pred = p[:, c] >= t
                tp = (pred & pos).sum()
                prec = tp / max(pred.sum(), 1)
                rec = tp / pos.sum()
                f1 = 2 * prec * rec / max(prec + rec, 1e-9)
                score = f1 if prec >= 0.7 else f1 * 0.5
                if score > best[0]:
                    best = (score, float(t))
        th[CLASSES[c]] = round(best[1], 3)
    return th


def hysteresis_config(th):
    return {c: {"on": t, "off": round(max(0.15, t * 0.6), 3), "minOnFrames": 1 if c in EVENT_LIKE else 2,
                "holdMs": 2500 if c in EVENT_LIKE else 4000, "cooldownMs": 3000 if c in EVENT_LIKE else 1000}
            for c, t in th.items()}


def run_detector(p, cfg):
    """Mirror of the browser Detector: thresholds + hysteresis, one active state per class."""
    S, T, _ = p.shape
    active = np.zeros((S, T, K), bool)
    for c in range(K):
        name = CLASSES[c]
        if name not in cfg:
            continue
        h = cfg[name]
        for s in range(S):
            on, run = False, 0
            for t in range(T):
                v = p[s, t, c]
                if not on:
                    run = run + 1 if v >= h["on"] else 0
                    if run >= h["minOnFrames"]:
                        on = True
                elif v < h["off"]:
                    on, run = False, 0
                active[s, t, c] = on
    return active


def detector_stats(p, seqs, target, cfg):
    act = run_detector(p, cfg)
    y = target[seqs]
    toggles = np.abs(np.diff(act.astype(np.int8), axis=1)).sum()
    minutes = seqs.size * F.PATCH_HOP / 100.0 / 60.0
    tp = fp = fn = 0
    for c in range(K):
        if CLASSES[c] not in cfg:
            continue
        lab = y == c
        tp += int((act[..., c] & lab).sum())
        fp += int((act[..., c] & (y >= 0) & ~lab).sum())
        fn += int((~act[..., c] & lab).sum())
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    return {"togglesPerMinute": round(float(toggles / minutes), 2), "precision": round(prec, 4), "recall": round(rec, 4)}


def fridge_anomaly(clips, d, rng):
    def profile(c):
        x = F.load_wav_16k(c.path)[: 12 * F.SAMPLE_RATE]
        lm = F.log_mel(x)
        return lm.mean(0) if len(lm) else None

    fr = [c for c in clips if c.cls == "fridge_hum"]
    train = [p for p in (profile(c) for c in fr if c.split != "test") if p is not None]
    test_norm = [p for p in (profile(c) for c in fr if c.split == "test") if p is not None]
    others = [c for c in clips if c.split == "test" and c.cls in ("washing_machine", "kettle", "running_water")]
    rng.shuffle(others)
    test_anom = [p for p in (profile(c) for c in others[:40]) if p is not None]
    if len(train) < 5:
        return None
    base = np.stack(train)
    mu, sd = base.mean(0), base.std(0) + 0.25

    def score(p):
        z = (p - p.mean()) - (mu - mu.mean())
        return float(np.mean(np.abs(z) / sd))

    res = {"experimental": True, "baselineClips": len(train), "mu": mu.round(4).tolist(), "sd": sd.round(4).tolist(),
           "note": "Spectral-profile deviation from a fridge-hum baseline. Only a proxy evaluation exists: held-out fridge clips vs other appliance/water clips. There is no recording of a failing fridge."}
    if len(test_norm) >= 2 and len(test_anom) >= 2:
        s = [score(p) for p in test_norm] + [score(p) for p in test_anom]
        res["proxyAuroc"] = round(float(roc_auc_score([0] * len(test_norm) + [1] * len(test_anom), s)), 4)
        res["proxyTestClips"] = {"fridge": len(test_norm), "otherAppliance": len(test_anom)}
        res["suggestedThreshold"] = round(float(np.percentile([score(p) for p in train], 95)), 3)
    return res


def fewshot_eval(d, clips, rng):
    """5-shot prototypes on ESC-50 fold 5 (never used for head training): cosine detection per class."""
    esc_test = [i for i, c in enumerate(clips) if c.source == "ESC-50" and c.split == "test"]
    by_cat = {}
    for i in esc_test:
        by_cat.setdefault(clips[i].detail, []).append(i)
    clean = d["version"] == 0
    loud = d["rms"] >= SILENCE_DB
    emb = d["emb"].astype(np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True) + 1e-9

    def clip_emb(ci):
        m = clean & (d["clip"] == ci)
        m2 = m & loud
        return emb[m2 if m2.any() else m]

    cache = {ci: clip_emb(ci) for i in by_cat.values() for ci in i}
    rows = []
    for cat, ids in by_cat.items():
        ids = list(ids)
        rng.shuffle(ids)
        shots, queries = ids[:5], ids[5:]
        proto = np.mean([cache[ci].mean(0) for ci in shots], 0)
        proto /= np.linalg.norm(proto)
        for ci in esc_test:
            if ci in shots:
                continue
            rows.append((float((cache[ci] @ proto).max()), ci in queries))
    s = np.array([r[0] for r in rows])
    y = np.array([r[1] for r in rows])
    best = (0, 0.8, 0, 0)
    for t in np.arange(0.5, 0.98, 0.01):
        pred = s >= t
        tp = (pred & y).sum()
        prec = tp / max(pred.sum(), 1)
        rec = tp / max(y.sum(), 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        if f1 > best[0]:
            best = (f1, float(t), prec, rec)
    return {"protocol": "ESC-50 fold 5, 50 classes x 8 clips: 5 support clips per class, query = remaining clips of all classes, score = max patch cosine to the mean-embedding prototype",
            "auroc": round(float(roc_auc_score(y, s)), 4), "threshold": round(best[1], 3), "precision": round(float(best[2]), 4),
            "recall": round(float(best[3]), 4), "f1": round(float(best[0]), 4), "queries": int(len(s))}


def export(head, temporal):
    ART.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(HeadExport(head), (torch.zeros(2, 1024),), str(ART / "home_head.onnx"), input_names=["embeddings"],
                      output_names=["probs"], dynamic_axes={"embeddings": {0: "n"}, "probs": {0: "n"}}, opset_version=17, dynamo=False)
    torch.onnx.export(TemporalStep(temporal), (torch.zeros(1, 1024), torch.zeros(1, 1, 64)), str(ART / "home_temporal.onnx"),
                      input_names=["embedding", "state"], output_names=["probs", "state_out"], opset_version=17, dynamo=False)
    for f in ("home_head.onnx", "home_temporal.onnx"):
        shutil.copy(ART / f, PUB / f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=40)
    args = ap.parse_args()
    t0 = time.time()
    rng = np.random.default_rng(418)
    raw = np.load(CACHE / "embeddings.npz")
    d = {k: raw[k] for k in raw.files}
    clips = all_clips()
    assert [c.id for c in clips] == list(d["clip_ids"]), "manifest changed since embed.py; rerun it"
    target, silent = selection(d)
    split = d["split"]
    tr = (split == 0) & (target >= 0)
    va = (split == 1) & (target >= 0) & (d["version"] == 0)
    te = (split == 2) & (target >= 0) & (d["version"] == 0)
    sil_other = silent & tr
    drop = np.flatnonzero(sil_other)
    rng.shuffle(drop)
    keep_sil = int(0.15 * (tr & (target == OTHER) & ~silent).sum())
    tr[drop[keep_sil:]] = False
    X = d["emb"][tr].astype(np.float32)
    y = target[tr]
    print("train patches", len(y), np.bincount(y, minlength=K).tolist(), flush=True)
    head, val_f1 = train_head(X, y, d["emb"][va].astype(np.float32), target[va], args.epochs)
    with torch.no_grad():
        pt = torch.softmax(head(torch.tensor(d["emb"][te].astype(np.float32))), -1).numpy()
    yt = target[te]
    pp = pt.argmax(1)
    prec, rec, f1, sup = precision_recall_fscore_support(yt, pp, labels=list(range(K)), zero_division=0)
    patch_metrics = {"accuracy": round(float((pp == yt).mean()), 4), "macroF1": round(float(f1.mean()), 4)}

    test_clip_idx = sorted(set(d["clip"][te].tolist()))
    cy, cp = [], []
    with torch.no_grad():
        for ci in test_clip_idx:
            m = (d["clip"] == ci) & (d["version"] == 0)
            m2 = m & ~silent
            pr = torch.softmax(head(torch.tensor(d["emb"][m2 if m2.any() else m].astype(np.float32))), -1).numpy()
            score = pr.max(0)
            score[OTHER] = pr[:, OTHER].mean()
            cy.append(int(d["label"][m][0]))
            cp.append(int(score.argmax()))
    cy, cp = np.array(cy), np.array(cp)
    cprec, crec, cf1, csup = precision_recall_fscore_support(cy, cp, labels=list(range(K)), zero_division=0)
    cm = confusion_matrix(cy, cp, labels=list(range(K)))

    train_seq = make_sequences(d, target, split == 0, 6000, 24, rng)
    val_seq = make_sequences(d, target, (split == 1) & (d["version"] == 0), 600, 24, rng)
    test_seq = make_sequences(d, target, (split == 2) & (d["version"] == 0), 800, 24, rng)
    temporal, tval = train_temporal(d, target, train_seq, val_seq, max(10, args.epochs // 2))

    def seq_eval(p, seqs):
        yy = target[seqs].ravel()
        pr = p.reshape(-1, K).argmax(1)
        ok = yy >= 0
        return {"accuracy": round(float((pr[ok] == yy[ok]).mean()), 4), "macroF1": round(macro_f1(yy[ok], pr[ok], list(range(K))), 4)}

    p_head = seq_probs_head(head, d, test_seq)
    p_ema = seq_probs_head(head, d, test_seq, alpha=0.5)
    p_gru = seq_probs_temporal(temporal, d, test_seq)
    pv_gru = seq_probs_temporal(temporal, d, val_seq).reshape(-1, K)
    yv_seq = target[val_seq].ravel()
    ok = yv_seq >= 0
    th = choose_thresholds(pv_gru[ok], yv_seq[ok])
    hyst = hysteresis_config(th)
    no_hyst = {c: {"on": t, "off": t, "minOnFrames": 1, "holdMs": 0, "cooldownMs": 0} for c, t in th.items()}
    temporal_metrics = {
        "protocol": "800 synthetic test sequences of 24 windows (0.48 s hop) spliced from held-out clips; window-level labels",
        "headOnly": seq_eval(p_head, test_seq), "headEma0.5": seq_eval(p_ema, test_seq), "gru": seq_eval(p_gru, test_seq),
        "detectorWithoutHysteresis": detector_stats(p_head, test_seq, target, no_hyst),
        "detectorGruWithHysteresis": detector_stats(p_gru, test_seq, target, hyst),
    }
    export(head, temporal)

    counts = {c: {s: 0 for s in ("train", "val", "test")} for c in CLASSES}
    for c in clips:
        counts[c.cls][c.split] += 1
    low = [c for c in CLASSES if counts[c]["test"] < 15 or counts[c]["train"] < 40]
    fridge = fridge_anomaly(clips, d, rng)
    fewshot = fewshot_eval(d, clips, np.random.default_rng(7))
    sources = sorted({c.source for c in clips})
    per_class = {CLASSES[i]: {"precision": round(float(cprec[i]), 4), "recall": round(float(crec[i]), 4), "f1": round(float(cf1[i]), 4),
                              "testClips": int(csup[i]), "patchF1": round(float(f1[i]), 4), "testPatches": int(sup[i])} for i in range(K)}
    card = {
        "id": "audio.home-head",
        "date": date.today().isoformat(),
        "architecture": "YAMNet (MobileNetV1, AudioSet 521 classes, 1024-d embedding; Google weights ported to ONNX) -> MLP head 1024-256-12 per 0.96 s window; streaming GRU(128->64) smoother over consecutive windows",
        "params": int(sum(p.numel() for p in head.parameters())),
        "temporalParams": int(sum(p.numel() for p in temporal.parameters())),
        "trainedOn": " + ".join(sources),
        "split": "clip-disjoint: ESC-50 folds 1-3 train / 4 val / 5 test; FSD50K dev-train train / dev-val val / eval test",
        "classes": [{"id": c, "label": LABELS[c], "homeEvent": HOME_EVENT[c]} for c in CLASSES],
        "clipCounts": counts,
        "lowDataClasses": low,
        "lowDataNote": "These classes have too few real clips for trustworthy metrics; treat their numbers as indicative only.",
        "metrics": {"clipAccuracy": round(float((cp == cy).mean()), 4), "clipMacroF1": round(float(cf1.mean()), 4),
                    "patchAccuracy": patch_metrics["accuracy"], "patchMacroF1": patch_metrics["macroF1"],
                    "valPatchMacroF1": round(val_f1, 4), "testClips": int(len(cy))},
        "perClass": per_class,
        "confusionMatrix": {"labels": CLASSES, "rowsTrueColsPred": cm.tolist(), "level": "clip"},
        "clipRule": "clip prediction = argmax over classes of the max window probability (mean for 'other') over non-silent windows",
        "temporal": temporal_metrics,
        "temporalNote": "GRU vs head-only and detector toggles with/without hysteresis are reported above as measured; see the numbers before claiming the GRU helps accuracy.",
        "fewShot": fewshot,
        "fridgeAnomaly": fridge,
        "augmentation": "train clips x3: clean + 2 copies with random time shift (<0.48 s), background mix from ESC-50 train ambience at 3-20 dB SNR or low-level synthetic noise, gain -18..+6 dB",
        "labelNotes": {
            "washing_done": "Freesound clips tagged beep/bleep; cannot tell a washing machine's end-of-cycle beep from other appliance beeps.",
            "smoke_alarm": "FSD50K 'Alarm' clips (smoke/fire-alarm tagged where available) + ESC-50 clock_alarm; a generic beeping-alarm class used as the smoke-alarm proxy.",
            "fridge_hum": "Freesound clips tagged fridge/refrigerator/freezer (uploader tags, not FSD50K ground truth).",
            "washing_machine": "ESC-50 washing_machine + Freesound clips tagged washing machine/washer/laundry (uploader tags).",
            "kettle": "FSD50K 'Boiling' + clips tagged kettle.",
        },
        "trainSeconds": round(time.time() - t0, 1),
        "artifact": "engine/artifacts/audio/home_head.onnx, engine/artifacts/audio/home_temporal.onnx",
        "verification": "YAMNet ONNX + numpy frontend vs official Google TF.js YAMNet (tfhub google/yamnet/tfjs/1) on 3 ESC-50 clips: min cosine 1.000000, max score diff < 1e-5 (ml/audio/verify/tfjs_reference.mjs)",
    }
    thresholds = {"classes": CLASSES, "labels": LABELS, "homeEvent": HOME_EVENT, "hysteresis": hyst,
                  "speech": {"audiosetIndex": 0, "threshold": 0.5, "headThreshold": 0.5},
                  "silenceDb": SILENCE_DB, "fewShotThreshold": fewshot["threshold"],
                  "fridgeAnomaly": None if fridge is None else {k: fridge[k] for k in ("mu", "sd", "suggestedThreshold") if k in fridge}}
    (ART / "card.json").write_text(json.dumps(card, indent=1))
    (ART / "thresholds.json").write_text(json.dumps(thresholds, indent=1))
    shutil.copy(ART / "thresholds.json", PUB / "thresholds.json")
    print(json.dumps({"metrics": card["metrics"], "temporal": temporal_metrics, "fewShot": fewshot, "low": low,
                      "fridgeAuroc": None if fridge is None else fridge.get("proxyAuroc"), "thresholds": th}, indent=1))


if __name__ == "__main__":
    main()
