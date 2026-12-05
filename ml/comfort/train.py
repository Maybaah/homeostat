import argparse
import hashlib
import json
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupShuffleSplit
from torch import nn

from pmv import pmv

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "ashrae" / "db_measurements_v2.1.0.csv.gz"
OUT = ROOT / "engine" / "artifacts" / "comfort"

RAW_FEATURES = ["ta", "clo", "met", "rh", "vel", "t_out", "t_out_known", "season_summer", "season_winter",
                "season_hotwet", "season_cooldry"]
CONTEXTS = {
    "climate": (["t_out"], ["t_out_known", "season_summer", "season_winter", "season_hotwet", "season_cooldry"]),
    "climate+ta": (["ta", "rh", "t_out"], ["t_out_known", "season_summer", "season_winter", "season_hotwet",
                                            "season_cooldry"]),
}
PREF_CLASSES = ["cooler", "no change", "warmer"]
LATENT_DIM = 6
HIDDEN = 32
GAMMA_SCALE = 0.5
MIN_SUBJECT_ROWS = 5
BATCH = 1024


def load() -> pd.DataFrame:
    d = pd.read_csv(RAW, low_memory=False)
    d = d.dropna(subset=["ta", "clo", "met", "rh", "thermal_sensation"]).copy()
    d["ta"] = d["ta"].clip(10, 40)
    d["clo"] = d["clo"].clip(0.0, 2.5)
    d["met"] = d["met"].clip(0.7, 3.0)
    d["rh"] = d["rh"].clip(0, 100)
    d["vel"] = d["vel"].fillna(0.1).clip(0, 2.0)
    d["tr_used"] = d["tr"].fillna(d["ta"]).clip(5, 50)
    d["pmv_feat"] = np.clip(pmv(d.ta, d.tr_used, d.vel, d.rh, d.met, d.clo), -4, 4)
    tout = d["t_out"].fillna(d["t_out_isd"]).fillna(d["t_out_monthly"])
    d["t_out_known"] = tout.notna().astype(float)
    season = d["season"].fillna("")
    fill = {"summer": 24.0, "winter": 8.0, "hot/wet": 28.0, "cool/dry": 22.0, "spring": 15.0, "autumn": 13.0}
    d["t_out"] = tout.fillna(season.map(fill)).fillna(15.0).clip(-20, 45)
    d["season_summer"] = (season == "summer").astype(float)
    d["season_winter"] = (season == "winter").astype(float)
    d["season_hotwet"] = (season == "hot/wet").astype(float)
    d["season_cooldry"] = (season == "cool/dry").astype(float)
    d["pref"] = d["thermal_preference"].map({c: i for i, c in enumerate(PREF_CLASSES)}).fillna(-1).astype(int)
    subj = d["subject_id"].astype("string")
    key = d["building_id"].astype(int).astype(str) + ":" + subj.fillna("")
    counts = key.map(key.value_counts())
    is_subject = subj.notna() & (counts >= MIN_SUBJECT_ROWS)
    d["group"] = np.where(is_subject, "s:" + key, "b:" + d["building_id"].astype(int).astype(str))
    d["ts"] = pd.to_datetime(d["timestamp"], errors="coerce", utc=True)
    return d.reset_index(drop=True)


class StructuredNet(nn.Module):
    """sensation = w * (1 + 0.5 tanh(gamma(c, z))) * PMV(ta, tr, vel, rh, met, clo) + beta(c, z).
    Clothing and metabolic rate enter only through Fanger's PMV with a positive learned slope, so their effect has
    the physical sign; the person latent z sets a personal offset (beta) and sensitivity (gamma)."""

    def __init__(self, n_ctx: int, n_groups: int):
        super().__init__()
        self.emb = nn.Embedding(n_groups, LATENT_DIM)
        nn.init.normal_(self.emb.weight, std=0.01)
        self.l1 = nn.Linear(n_ctx + LATENT_DIM, HIDDEN)
        self.l2 = nn.Linear(HIDDEN, HIDDEN)
        self.out = nn.Linear(HIDDEN, 2)
        self.pref = nn.Linear(HIDDEN, 3)
        self.v = nn.Parameter(torch.tensor([1.0, 0.0, -1.0]))
        self.omega = nn.Parameter(torch.tensor(0.5))

    def forward_z(self, pmv_x: torch.Tensor, c: torch.Tensor, z: torch.Tensor):
        h = torch.tanh(self.l1(torch.cat([c, z], dim=-1)))
        h = torch.tanh(self.l2(h))
        o = self.out(h)
        w = nn.functional.softplus(self.omega)
        s = w * (1 + GAMMA_SCALE * torch.tanh(o[:, 0])) * pmv_x + o[:, 1]
        logits = self.pref(h) + s.unsqueeze(-1) * self.v
        return s, logits


class FreeNet(nn.Module):
    def __init__(self, n_in: int, n_groups: int):
        super().__init__()
        self.emb = nn.Embedding(n_groups, LATENT_DIM)
        nn.init.normal_(self.emb.weight, std=0.01)
        self.l1 = nn.Linear(n_in + LATENT_DIM, 64)
        self.l2 = nn.Linear(64, 64)
        self.sens = nn.Linear(64, 1)
        self.pref = nn.Linear(64, 3)

    def forward_z(self, pmv_x, x, z):
        h = torch.tanh(self.l1(torch.cat([x, z], dim=-1)))
        h = torch.tanh(self.l2(h))
        return self.sens(h).squeeze(-1), self.pref(h)


def train(net, pm, c, y, p, g, epochs, emb_l2, emb_drop):
    opt = torch.optim.AdamW(
        [
            {"params": [q for n, q in net.named_parameters() if not n.startswith("emb")], "weight_decay": 1e-4},
            {"params": net.emb.parameters(), "weight_decay": 0.0},
        ],
        lr=3e-3,
    )
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    PM, C, Y, P, G = (torch.tensor(a) for a in (pm, c, y, p, g))
    n = len(C)
    for _ in range(epochs):
        perm = torch.randperm(n)
        for i in range(0, n, BATCH):
            idx = perm[i : i + BATCH]
            z = net.emb(G[idx])
            keep = (torch.rand(len(idx), 1) > emb_drop).float()
            s, logits = net.forward_z(PM[idx], C[idx], z * keep)
            mask = P[idx] >= 0
            loss = nn.functional.smooth_l1_loss(s, Y[idx])
            if mask.any():
                loss = loss + 0.5 * nn.functional.cross_entropy(logits[mask], P[idx][mask])
            loss = loss + emb_l2 * (z**2).sum(-1).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
        sched.step()
    net.eval()
    return net


def adapt_latents(net, pm, c, y, p, gid, n_groups, prior, steps=60, lr=0.1):
    """MAP latent per group, all groups at once (the loss separates by group and Adam is elementwise)."""
    z = torch.zeros(n_groups, LATENT_DIM, requires_grad=True)
    PM, C, Y, P, G = (torch.tensor(a) for a in (pm, c, y, p, gid))
    opt = torch.optim.Adam([z], lr=lr)
    m = P >= 0
    for _ in range(steps):
        s, logits = net.forward_z(PM, C, z[G])
        loss = ((s - Y) ** 2).sum()
        if m.any():
            loss = loss + 0.5 * nn.functional.cross_entropy(logits[m], P[m], reduction="sum")
        loss = loss + prior * (z**2).sum()
        opt.zero_grad()
        loss.backward()
        opt.step()
    return z.detach()


def predict(net, pm, c, z=None):
    with torch.no_grad():
        zz = torch.zeros(len(c), LATENT_DIM) if z is None else z.expand(len(c), -1)
        s, logits = net.forward_z(torch.tensor(pm), torch.tensor(c), zz)
    return s.numpy(), logits.argmax(-1).numpy()


def metrics(s_pred, y, p_pred, p):
    m = p >= 0
    return {
        "sensationMAE": float(np.mean(np.abs(s_pred - y))),
        "sensationRMSE": float(np.sqrt(np.mean((s_pred - y) ** 2))),
        "preferenceAccuracy": float(np.mean(p_pred[m] == p[m])),
        "preferenceMacroF1": float(f1_score(p[m], p_pred[m], average="macro")),
    }


def personalise(net, te, pm, c, y, p, gbm_pred, k, order, prior, seed):
    rng = np.random.default_rng(seed)
    fits, evs = [], []
    for _, grp in te.groupby("group"):
        if len(grp) < 2 * k:
            continue
        idx = (grp.sort_values("ts", kind="stable").index.to_numpy() if order == "time"
               else rng.permutation(grp.index.to_numpy()))
        fits.append(idx[:k])
        evs.append(idx[k:])
    n = len(fits)
    fit = np.concatenate(fits)
    fit_g = np.repeat(np.arange(n), [len(f) for f in fits])
    Z = adapt_latents(net, pm[fit], c[fit], y[fit], p[fit], fit_g, n, prior)
    e0, e1, h0, h1, a0, a1 = [], [], [], [], [], []
    for g, (f, ev) in enumerate(zip(fits, evs, strict=True)):
        s0, l0 = predict(net, pm[ev], c[ev])
        s1, l1 = predict(net, pm[ev], c[ev], Z[g : g + 1])
        e0.append(np.abs(s0 - y[ev]))
        e1.append(np.abs(s1 - y[ev]))
        pmask = p[ev] >= 0
        a0.append((l0 == p[ev])[pmask])
        a1.append((l1 == p[ev])[pmask])
        off = float(np.mean(y[f] - gbm_pred[f]))
        h0.append(np.abs(gbm_pred[ev] - y[ev]))
        h1.append(np.abs(gbm_pred[ev] + off - y[ev]))
    cat = np.concatenate
    return {
        "latentZeroMAE": round(float(cat(e0).mean()), 4),
        "latentAdaptedMAE": round(float(cat(e1).mean()), 4),
        "latentZeroPrefAcc": round(float(cat(a0).mean()), 4),
        "latentAdaptedPrefAcc": round(float(cat(a1).mean()), 4),
        "gbmNoOffsetMAE": round(float(cat(h0).mean()), 4),
        "gbmMeanOffsetMAE": round(float(cat(h1).mean()), 4),
        "groups": n,
        "rows": int(sum(len(e) for e in e0)),
        "shots": k,
        "order": order,
        "prior": round(prior, 3),
    }


def clo_effect(net, ctx_cols, mean, std):
    """Model's neutral temperature for T-shirt vs hoodie in a UK winter context, z = 0."""
    temps = np.arange(14, 30.01, 0.05)
    res = {}
    for clo in (0.5, 0.9):
        raw = pd.DataFrame({"ta": temps, "clo": clo, "met": 1.1, "rh": 45.0, "vel": 0.1, "t_out": 8.0,
                            "t_out_known": 1.0, "season_summer": 0.0, "season_winter": 1.0, "season_hotwet": 0.0,
                            "season_cooldry": 0.0})
        pm = np.clip(pmv(raw.ta, raw.ta, raw.vel, raw.rh, raw.met, raw.clo), -4, 4).astype(np.float32)
        s, _ = predict(net, pm, encode(raw, ctx_cols, mean, std))
        res[clo] = float(temps[np.argmin(np.abs(s))])
    return {"idealTshirt": round(res[0.5], 2), "idealHoodie": round(res[0.9], 2),
            "hoodieShift": round(res[0.9] - res[0.5], 2)}


def encode(df, cols, mean, std):
    cont, flags = cols
    x = (df[cont].to_numpy(np.float32) - mean) / std
    return np.concatenate([x, df[flags].to_numpy(np.float32)], axis=1).astype(np.float32)


def golden(net, pm, c):
    rng = np.random.default_rng(0)
    idx = rng.choice(len(c), 16, replace=False)
    z = torch.tensor(rng.normal(0, 0.3, (16, LATENT_DIM)).astype(np.float32), requires_grad=True)
    s, logits = net.forward_z(torch.tensor(pm[idx]), torch.tensor(c[idx]), z)
    gs = torch.autograd.grad(s.sum(), z)[0]
    return {"pmv": pm[idx].tolist(), "context": c[idx].tolist(), "z": z.detach().numpy().tolist(),
            "sensation": s.detach().numpy().tolist(), "prefLogits": logits.detach().numpy().tolist(),
            "dSensation_dz": gs.numpy().tolist()}


def export(net, ctx_cols, mean, std, emb):
    lin = lambda m: {"W": m.weight.detach().numpy().tolist(), "b": m.bias.detach().numpy().tolist()}  # noqa: E731
    return {
        "kind": "pmv-structured",
        "formula": "s = w*(1+gammaScale*tanh(o0))*PMV + o1; logits = pref(h) + s*v; o = out(h); "
                   "h = tanh(l2(tanh(l1([context, z]))))",
        "contextContinuous": ctx_cols[0],
        "contextFlags": ctx_cols[1],
        "mean": mean.tolist(),
        "std": std.tolist(),
        "latentDim": LATENT_DIM,
        "hidden": HIDDEN,
        "gammaScale": GAMMA_SCALE,
        "w": float(nn.functional.softplus(net.omega).item()),
        "v": net.v.detach().numpy().tolist(),
        "prefClasses": PREF_CLASSES,
        "pmv": "ISO 7730 Fanger PMV; training uses measured mean radiant temperature where present, else ta; "
               "runtime assumes tr = ta",
        "layers": {"l1": lin(net.l1), "l2": lin(net.l2), "out": lin(net.out), "pref": lin(net.pref)},
        "latentStd": emb.std(0).tolist(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--emb-l2", type=float, default=0.01)
    ap.add_argument("--emb-drop", type=float, default=0.3)
    ap.add_argument("--context", choices=list(CONTEXTS), default="climate+ta")
    ap.add_argument("--fast", action="store_true", help="skip baselines and the unconstrained MLP")
    ap.add_argument("--dry", action="store_true", help="do not write artifacts")
    args = ap.parse_args()
    torch.set_num_threads(2)
    torch.manual_seed(args.seed)
    t0 = time.time()
    d = load()
    tr_idx, te_idx = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=args.seed)
                          .split(d, groups=d["building_id"]))
    tr, te = d.iloc[tr_idx].reset_index(drop=True), d.iloc[te_idx].reset_index(drop=True)
    assert not set(tr.building_id) & set(te.building_id)
    ctx_cols = CONTEXTS[args.context]
    mean = tr[ctx_cols[0]].to_numpy(np.float32).mean(0)
    std = tr[ctx_cols[0]].to_numpy(np.float32).std(0)
    ctr, cte = encode(tr, ctx_cols, mean, std), encode(te, ctx_cols, mean, std)
    pmtr, pmte = tr.pmv_feat.to_numpy(np.float32), te.pmv_feat.to_numpy(np.float32)
    ytr, yte = tr.thermal_sensation.to_numpy(np.float32), te.thermal_sensation.to_numpy(np.float32)
    ptr, pte = tr.pref.to_numpy(np.int64), te.pref.to_numpy(np.int64)
    gnames = sorted(tr.group.unique())
    gtr = tr.group.map({g: i for i, g in enumerate(gnames)}).to_numpy(np.int64)

    net = train(StructuredNet(ctr.shape[1], len(gnames)), pmtr, ctr, ytr, ptr, gtr, args.epochs, args.emb_l2,
                args.emb_drop)
    s, pl = predict(net, pmte, cte)
    model_m = metrics(s, yte, pl, pte)
    shift = clo_effect(net, ctx_cols, mean, std)
    print("structured", model_m, shift, flush=True)

    emb = net.emb.weight.detach().numpy()
    with torch.no_grad():
        s_tr, _ = net.forward_z(torch.tensor(pmtr), torch.tensor(ctr), net.emb(torch.tensor(gtr)))
    prior = float(np.mean((s_tr.numpy() - ytr) ** 2)) / float(np.mean(emb.var(0)))

    m = ptr >= 0
    raw_tr, raw_te = tr[RAW_FEATURES].to_numpy(np.float32), te[RAW_FEATURES].to_numpy(np.float32)
    hgb_r = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=args.seed).fit(raw_tr, ytr)
    hgb_pred = hgb_r.predict(raw_te)
    sweep = {}
    for k, order in [(5, "time"), (5, "random"), (10, "time"), (20, "time")]:
        sweep[f"k{k}_{order}"] = personalise(net, te, pmte, cte, yte, pte, hgb_pred, k, order, prior, args.seed)
        print(k, order, sweep[f"k{k}_{order}"], flush=True)
    if args.fast:
        return

    hgb_c = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=args.seed).fit(raw_tr[m], ptr[m])
    hgb = metrics(hgb_pred, yte, hgb_c.predict(raw_te), pte)
    rf_r = RandomForestRegressor(200, min_samples_leaf=5, n_jobs=-1, random_state=args.seed).fit(raw_tr, ytr)
    rf_c = RandomForestClassifier(200, min_samples_leaf=5, n_jobs=-1, random_state=args.seed).fit(raw_tr[m], ptr[m])
    rf = metrics(rf_r.predict(raw_te), yte, rf_c.predict(raw_te), pte)
    pmv_only = metrics(pmte, yte, np.where(pmte > 0.5, 0, np.where(pmte < -0.5, 2, 1)), pte)
    dummy = metrics(np.full_like(yte, np.median(ytr)), yte, np.full_like(pte, np.bincount(ptr[m]).argmax()), pte)

    free_cols = (["ta", "clo", "met", "rh", "vel", "t_out"], CONTEXTS["climate"][1])
    fmean = tr[free_cols[0]].to_numpy(np.float32).mean(0)
    fstd = tr[free_cols[0]].to_numpy(np.float32).std(0)
    ftr, fte = encode(tr, free_cols, fmean, fstd), encode(te, free_cols, fmean, fstd)
    free = train(FreeNet(ftr.shape[1], len(gnames)), pmtr, ftr, ytr, ptr, gtr, args.epochs, args.emb_l2, args.emb_drop)
    fs, fp = predict(free, pmte, fte)
    free_m = metrics(fs, yte, fp, pte)
    free_shift = clo_effect(free, free_cols, fmean, fstd)
    print("free", free_m, free_shift, flush=True)

    if args.dry:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    spec = export(net, ctx_cols, mean, std, emb)
    spec["golden"] = golden(net, pmte, cte)
    path = OUT / "thermal_model.json"
    path.write_text(json.dumps(spec))
    n_params = sum(q.numel() for n, q in net.named_parameters() if not n.startswith("emb"))
    r4 = lambda v: round(v, 4)  # noqa: E731
    card = {
        "architecture": "PMV-structured MLP: sensation = w*(1+0.5*tanh(gamma))*PMV(ta,tr,vel,rh,met,clo) + beta, "
                        f"with gamma, beta and the preference logits from a 2x{HIDDEN} tanh MLP over "
                        f"[{', '.join(ctx_cols[0] + ctx_cols[1])}] + a {LATENT_DIM}-d person latent",
        "params": int(n_params),
        "trainedOn": f"ASHRAE Global Thermal Comfort Database II v2.1.0 (CBE, UC Berkeley): {len(d)} rows with ta, "
                     "clo, met, rh and thermal sensation",
        "split": f"GroupShuffleSplit by building_id 80/20, seed {args.seed}: {tr.building_id.nunique()} train "
                 f"buildings ({len(tr)} rows), {te.building_id.nunique()} held-out buildings ({len(te)} rows); no "
                 "subject or building appears in both; held-out rows are scored with latent z = 0 (unknown person)",
        "metrics": {
            "sensationMAE": r4(model_m["sensationMAE"]),
            "sensationRMSE": r4(model_m["sensationRMSE"]),
            "preferenceAccuracy": r4(model_m["preferenceAccuracy"]),
            "preferenceMacroF1": r4(model_m["preferenceMacroF1"]),
            "gbmSensationMAE": r4(hgb["sensationMAE"]),
            "gbmPreferenceAccuracy": r4(hgb["preferenceAccuracy"]),
            "rfSensationMAE": r4(rf["sensationMAE"]),
            "rfPreferenceAccuracy": r4(rf["preferenceAccuracy"]),
            "freeMlpSensationMAE": r4(free_m["sensationMAE"]),
            "freeMlpPreferenceAccuracy": r4(free_m["preferenceAccuracy"]),
            "pmvOnlySensationMAE": r4(pmv_only["sensationMAE"]),
            "constantSensationMAE": r4(dummy["sensationMAE"]),
            "adapted5SensationMAE": sweep["k5_time"]["latentAdaptedMAE"],
            "unadapted5SensationMAE": sweep["k5_time"]["latentZeroMAE"],
            "hoodieShiftC": shift["hoodieShift"],
        },
        "artifact": "engine/artifacts/comfort/thermal_model.json",
        "artifactSha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "date": date.today().isoformat(),
        "latent": {
            "dim": LATENT_DIM,
            "groups": len(gnames),
            "groupRule": f"a subject (building_id + subject_id) with >= {MIN_SUBJECT_ROWS} votes gets its own latent; "
                         "every other vote shares its building's latent",
            "regularisation": f"L2 {args.emb_l2} on the latent and latent dropout {args.emb_drop}, so z = 0 is the "
                              "population mean and an unknown person starts there",
            "adaptationPrior": round(prior, 3),
        },
        "details": {
            "deployed": model_m,
            "deployedClothingEffect": shift,
            "unconstrainedMlp": {**free_m, "clothingEffect": free_shift,
                                 "note": "raw ta/clo/met MLP; trained the same way; reported for comparison"},
            "histGradientBoosting": hgb,
            "randomForest": rf,
            "pmvOnly": pmv_only,
            "constantBaseline": dummy,
            "personalisation": sweep,
            "personalisationProtocol": "held-out groups with >= 2k votes: fit only the latent (MAP with Gaussian "
                                       "prior, precision = train residual variance / train latent variance) on k "
                                       "votes (first k in time order, or random), score the rest; GBM gets the mean "
                                       "residual of the same k votes as an offset",
            "context": args.context,
            "epochs": args.epochs,
            "batch": BATCH,
            "trainSeconds": round(time.time() - t0, 1),
        },
    }
    (OUT / "card.json").write_text(json.dumps(card, indent=2))
    print(json.dumps(card["metrics"], indent=2))


if __name__ == "__main__":
    main()
