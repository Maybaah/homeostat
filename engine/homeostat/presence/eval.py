from __future__ import annotations

import argparse
import itertools
import json
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from .fixture import ACTIVITY_POSTURE, Day, fixture_devices, full_install, make_day
from .fusion import FusionBank, RoomCommitter, StepEvidence
from .heading import HabitModel, predict_heading
from .motion import pir_bucket
from .pipeline import EvidenceBuilder
from .sim import SYNTHETIC_NOTE, Device, PresenceSim, TruthPerson
from .tables import C_MAX, K_MAX, METHODS, EvidenceTables, fit_confusion, fit_csi, fit_pir

ARTIFACT_DIR = Path(__file__).resolve().parents[2] / "artifacts" / "presence"
WEIGHT_GRID = (0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 1.0, 1.5)
HORIZONS = (10, 30)
ARCHITECTURE = (
    "Per-person HMM forward filter over rooms + away; transition matrix from the room graph (expm of a "
    "dwell/adjacency generator); BLE log-distance path-loss likelihood with wall/floor attenuation (fingerprints in "
    "hardware mode); thermal blob count, PIR decay, CSI, NILM and audio hints shared out by soft data association; "
    "per-method tempering weights fitted so that no method lowers calibration-day accuracy; "
    "heading-to = learned per-person per-hour Dirichlet habits x filter look-ahead."
)


def active_from_installed(installed: dict[str, set[str]]) -> dict[str, set[str]]:
    return {
        "ble": set(installed.get("ble", set())),
        "thermal": set(installed.get("thermal", set())),
        "motion": set(installed.get("motion", set())),
        "csi": set(installed.get("csi", set())),
        "audio": set(installed.get("microphone", set())),
        "nilm": set(installed.get("power", set())),
    }


@dataclass
class PassResult:
    configs: list[dict[str, float]]
    pred: np.ndarray
    ptrue: np.ndarray
    calib: dict = field(default_factory=dict)
    heading: dict = field(default_factory=dict)
    seconds: float = 0.0


def truth_at(day: Day, k: int) -> dict[str, TruthPerson]:
    out = {}
    for pi, p in enumerate(day.people):
        act = day.activities[pi][k]
        posture = day.postures[pi][k] if day.postures is not None else ACTIVITY_POSTURE.get(act, "standing")
        out[p] = TruthPerson(room=day.graph.states[day.rooms[pi, k]], activity=act, posture=posture)
    return out


def run_pass(
    day: Day,
    devices: list[Device],
    installed: dict[str, set[str]],
    configs: list[dict[str, float]],
    tables: EvidenceTables,
    sim_seed: int,
    collect_calib: bool = False,
    habits: HabitModel | None = None,
    heading_config: int | None = None,
    cache: list | None = None,
) -> PassResult:
    g = day.graph
    sim = PresenceSim(g, devices, installed, seed=sim_seed)
    builder = EvidenceBuilder(g, day.people, devices, active_from_installed(installed), tables)
    bank = FusionBank(g, day.people, configs)
    C, P, n = len(configs), len(day.people), day.n_steps
    pred = np.zeros((C, P, n), dtype=np.int8)
    ptrue = np.zeros((C, P, n), dtype=np.float32)
    calib: dict[str, list] = {"thermal": [], "pir": [], "csi": [], "hint": {"nilm": [0, 0], "audio": [0, 0]}}
    committer = RoomCommitter(hold_s=1.0)
    prev_room: dict[str, str | None] = {p: None for p in day.people}
    variants = ("hybrid", "motion_only", "habit_only")
    hpred = {v: np.full((P, n), -1, dtype=np.int16) for v in variants}
    heta = np.full((P, n), np.nan, dtype=np.float32)
    started = time.perf_counter()
    for k in range(n):
        t = day.t0 + k
        truth = truth_at(day, k)
        if cache is not None and len(cache) > k:
            ev = cache[k]
        else:
            readings = sim.step(t, 1.0, truth, day.events.get(k))
            builder.ingest(readings)
            ev = builder.evidence(t)
            if cache is not None:
                ev = StepEvidence(
                    identity={m: a.astype(np.float32) for m, a in ev.identity.items()},
                    anon={m: a.astype(np.float32) for m, a in ev.anon.items()},
                )
                cache.append(ev)
        B = bank.step(1.0, ev)
        tr = day.rooms[:, k]
        pred[:, :, k] = B.argmax(-1)
        ptrue[:, :, k] = B[:, np.arange(P), tr]
        if collect_calib:
            counts = np.bincount(tr[tr != g.away], minlength=g.n_rooms)
            for room, (ts, c, _) in builder.thermal_last.items():
                if ts == t:
                    calib["thermal"].append((int(counts[g.index[room]]), int(c)))
            for room in builder.active.get("motion", set()):
                calib["pir"].append((bool(counts[g.index[room]] > 0), pir_bucket(builder.pir.since(room, t))))
            for h in readings.csi:
                calib["csi"].append((bool(counts[g.index[h.room]] > 0), h.presence_prob))
            for method, room, _ in readings.hints:
                calib["hint"][method][0] += 1
                calib["hint"][method][1] += int(counts[g.index[room]] == 0)
        if heading_config is not None:
            hour = int((t // 3600) % 24)
            for pi, p in enumerate(day.people):
                b = B[heading_config, pi]
                old_since = committer.since.get(p, t)
                cur, old = committer.update(p, b, t)
                cur_s = g.states[cur]
                if old is not None and habits is not None:
                    old_s = g.states[old]
                    habits.observe_dwell(p, old_s, hour, t - old_since, depart_min=(t % 86400) / 60)
                    prev_room[p] = habits.observe_path(p, hour, prev_room[p], g.path(old_s, cur_s))
                elapsed = t - committer.since[p]
                for v in variants:
                    hb = None if v == "motion_only" else habits
                    mw = 0.0 if v == "habit_only" else 1.0
                    h = predict_heading(
                        g, hb, p, hour, prev_room[p], cur_s, b, elapsed, motion_weight=mw, minute=(t % 86400) / 60
                    )
                    if h is not None:
                        hpred[v][pi, k] = g.index[h.room]
                        if v == "hybrid":
                            heta[pi, k] = h.eta_s
    res = PassResult(configs=configs, pred=pred, ptrue=ptrue, seconds=time.perf_counter() - started)
    if collect_calib:
        res.calib = calib
    if heading_config is not None:
        res.heading = {"pred": hpred, "eta": heta}
    return res


def accuracy(day: Day, res: PassResult) -> np.ndarray:
    return (res.pred == day.rooms[None]).mean(axis=(1, 2))


def log_score(res: PassResult) -> np.ndarray:
    return np.log(np.maximum(res.ptrue, 1e-6)).mean(axis=(1, 2))


def objective(day: Day, res: PassResult) -> np.ndarray:
    """Weight-fitting score: half overall room accuracy, half accuracy in the 30 s after each room change,
    with the log score as a small tie-breaker."""
    return 0.5 * accuracy(day, res) + 0.5 * transition_accuracy(day, res) + 1e-3 * log_score(res)


def change_points(day: Day, min_stay_s: int = 20) -> list[tuple[int, int, int]]:
    out = []
    for pi in range(len(day.people)):
        r = day.rooms[pi]
        ch = np.flatnonzero(r[1:] != r[:-1]) + 1
        bounds = list(ch) + [len(r)]
        for a, b in zip(ch, bounds[1:], strict=False):
            if b - a >= min_stay_s:
                out.append((pi, int(a), int(r[a])))
    return out


def latency(day: Day, res: PassResult, cap_s: int = 120) -> list[dict]:
    cps = change_points(day)
    out = []
    for c in range(len(res.configs)):
        lats = []
        missed = 0
        for pi, k, room in cps:
            seg = res.pred[c, pi, k : k + cap_s]
            hit = np.flatnonzero(seg == room)
            if len(hit):
                lats.append(int(hit[0]))
            else:
                missed += 1
        out.append(
            {
                "medianS": float(np.median(lats)) if lats else None,
                "p90S": float(np.percentile(lats, 90)) if lats else None,
                "missedPct": 100.0 * missed / max(1, len(cps)),
                "changes": len(cps),
            }
        )
    return out


def transition_accuracy(day: Day, res: PassResult, window_s: int = 30) -> np.ndarray:
    mask = np.zeros(day.rooms.shape, dtype=bool)
    for pi in range(len(day.people)):
        r = day.rooms[pi]
        for k in np.flatnonzero(r[1:] != r[:-1]) + 1:
            mask[pi, k : k + window_s] = True
    return np.array([(res.pred[c][mask] == day.rooms[mask]).mean() for c in range(len(res.configs))])


def heading_metrics(day: Day, res: PassResult) -> dict:
    g = day.graph
    P, n = day.rooms.shape
    out: dict = {}
    for H in HORIZONS:
        row: dict = {}
        hits = {v: [] for v in res.heading["pred"]}
        chance = []
        eta_err = []
        for pi in range(P):
            r = day.rooms[pi]
            ch = np.flatnonzero(r[1:] != r[:-1]) + 1
            for j, k_c in enumerate(ch):
                lo = max(int(ch[j - 1]) if j > 0 else 0, k_c - H)
                target = int(r[k_c])
                cur = int(r[k_c - 1])
                for k in range(lo, k_c):
                    for v, arr in res.heading["pred"].items():
                        hits[v].append(int(arr[pi, k] == target))
                    chance.append(1.0 / max(1, len(g.neighbors(g.states[cur]))))
                    e = res.heading["eta"][pi, k]
                    if np.isfinite(e):
                        eta_err.append(abs(float(e) - (k_c - k)))
        for v, h in hits.items():
            row[v] = float(np.mean(h)) if h else None
        row["chance"] = float(np.mean(chance)) if chance else None
        row["samples"] = len(chance)
        row["etaMedianAbsErrS"] = float(np.median(eta_err)) if eta_err else None
        out[f"{H}s"] = row
    return out


def fit_tables(calib: dict, base: EvidenceTables) -> EvidenceTables:
    t = EvidenceTables(**{k: v for k, v in base.__dict__.items()})
    if calib["thermal"]:
        t.thermal = fit_confusion(calib["thermal"], K_MAX + 1, C_MAX + 1)
    if calib["pir"]:
        t.pir = fit_pir(calib["pir"])
    if calib["csi"]:
        t.csi = fit_csi(calib["csi"])
    hf = {}
    for m, (n, empty) in calib["hint"].items():
        hf[m] = (empty + 1) / (n + 2) if n else base.hint_false.get(m, 0.2)
    t.hint_false = hf
    return t


def name_of(cfg: dict[str, float]) -> str:
    return "+".join(m for m in METHODS if cfg.get(m, 0) > 0)


def subset_configs(
    weights: dict[str, float], methods: tuple[str, ...] = METHODS, max_size: int = 3
) -> list[dict[str, float]]:
    out = []
    for size in range(1, max_size + 1):
        for combo in itertools.combinations(methods, size):
            out.append({m: weights[m] for m in combo})
    out.append({m: weights[m] for m in methods})
    return out


@dataclass
class EvalSetup:
    calib_day: Day
    test_day: Day
    train_days: list[Day]
    devices: list[Device]
    installed: dict[str, set[str]]
    source: str
    split: str = ""


def fixture_setup(hours: float = 24.0, train_days: int = 7, start_h: float = 0.0) -> EvalSetup:
    return EvalSetup(
        calib_day=make_day(101, start_h=start_h, hours=hours),
        test_day=make_day(0, start_h=start_h, hours=hours),
        train_days=[make_day(200 + i) for i in range(train_days)],
        devices=fixture_devices(),
        installed=full_install(make_day(0, hours=0.01).graph),
        source="presence fixture day (own 7-room terrace, activity chains)",
        split=f"tables and weights on fixture seed 101; habits from {train_days} fixture days; test fixture seed 0",
    )


def train_habits_from_truth(days: list[Day]) -> HabitModel:
    habits = HabitModel(days[0].graph)
    for day in days:
        g = day.graph
        for pi, p in enumerate(day.people):
            r = day.rooms[pi]
            ch = np.flatnonzero(r[1:] != r[:-1]) + 1
            prev = None
            since = 0
            for k in ch:
                a, b = g.states[r[k - 1]], g.states[r[k]]
                hour = int(((day.t0 + k) // 3600) % 24)
                habits.observe_dwell(p, a, hour, k - since, depart_min=((day.t0 + k) % 86400) / 60)
                prev = habits.observe_path(p, hour, prev, g.path(a, b))
                since = k
    return habits


ADD_FACTORS = (0.05, 0.15, 0.35, 0.7, 1.0)


def fit_non_degrading(setup: EvalSetup, tables: EvidenceTables, base: dict[str, float], cache: list, log) -> dict:
    """Pick the hybrid weights so that no method can lower calibration-day room accuracy.

    1. Every subset (size 1-3 and all six) at the base weights; the most accurate one is the core.
    2. Each method outside the core is added alone at a tempering factor in ADD_FACTORS; the factor with the best
       objective among those that keep accuracy >= the core's is kept, otherwise the method gets weight 0.
    3. The combined config, plus each addition dropped in turn, is checked once more; the most accurate config
       that is still >= the core wins (ties go to the one with more methods)."""
    day = setup.calib_day

    def run(cfgs: list[dict[str, float]]) -> tuple[np.ndarray, np.ndarray]:
        r = run_pass(day, setup.devices, setup.installed, cfgs, tables, sim_seed=11, cache=cache)
        return accuracy(day, r), objective(day, r)

    subsets = subset_configs(base)
    acc_a, obj_a = run(subsets)
    core_i = max(range(len(subsets)), key=lambda i: (round(float(acc_a[i]), 4), obj_a[i]))
    core = subsets[core_i]
    core_acc = float(acc_a[core_i])
    log(f"  core subset {name_of(core)} calib acc {core_acc:.4f}")
    rest = [m for m in METHODS if m not in core]
    if not rest:
        return {m: core.get(m, 0.0) for m in METHODS}
    adds = [(m, f) for m in rest for f in ADD_FACTORS]
    acc_b, obj_b = run([{**core, m: base[m] * f} for m, f in adds])
    chosen: dict[str, float] = {}
    for m in rest:
        ok = [i for i, (mm, _) in enumerate(adds) if mm == m and acc_b[i] >= core_acc]
        if ok:
            best = max(ok, key=lambda i: obj_b[i])
            chosen[m] = base[m] * adds[best][1]
        log(f"  add {m}: {'x%.2f' % (chosen[m] / base[m]) if m in chosen else 'hurts at every factor, weight 0'}")
    if not chosen:
        return {m: core.get(m, 0.0) for m in METHODS}
    finals = [{**core, **chosen}] + [{**core, **{k: v for k, v in chosen.items() if k != m}} for m in chosen]
    acc_c, obj_c = run(finals)
    ok = [i for i in range(len(finals)) if acc_c[i] >= core_acc]
    pick = max(ok, key=lambda i: (round(float(acc_c[i]), 4), len(finals[i]), obj_c[i])) if ok else None
    final = finals[pick] if pick is not None else core
    log(f"  final calib acc {float(acc_c[pick]) if pick is not None else core_acc:.4f} ({name_of(final)})")
    return {m: final.get(m, 0.0) for m in METHODS}


def evaluate(setup: EvalSetup, log=lambda *a: print(*a, flush=True)) -> dict:
    t_start = time.perf_counter()
    defaults = EvidenceTables()
    log("calibration pass (fit sensor tables)")
    cal = run_pass(
        setup.calib_day, setup.devices, setup.installed, [defaults.weights], defaults, sim_seed=11, collect_calib=True
    )
    tables = fit_tables(cal.calib, defaults)
    log(f"  {cal.seconds:.0f}s")
    singles = [{m: w} for m in METHODS for w in WEIGHT_GRID]
    log("single-method weight search")
    cache: list = []
    r1 = run_pass(setup.calib_day, setup.devices, setup.installed, singles, tables, sim_seed=11, cache=cache)
    ls = objective(setup.calib_day, r1)
    single_w = {}
    for m in METHODS:
        idx = [i for i, c in enumerate(singles) if m in c]
        best = max(idx, key=lambda i: ls[i])
        single_w[m] = singles[best][m]
    tables.single_weights = single_w
    log(f"  {r1.seconds:.0f}s single weights {single_w}")
    scales = (0.25, 0.4, 0.55, 0.7, 0.85, 1.0)
    hyb = [{m: single_w[m] * s for m in METHODS} for s in scales]
    r2 = run_pass(setup.calib_day, setup.devices, setup.installed, hyb, tables, sim_seed=11, cache=cache)
    best_scale = scales[int(np.argmax(objective(setup.calib_day, r2)))]
    base = {m: single_w[m] * best_scale for m in METHODS}
    weights = fit_non_degrading(setup, tables, base, cache, log)
    tables.weights = weights
    tables.fitted_on = setup.source + " (calibration day, seed 101)"
    log(f"  hybrid weights {weights}")

    habits = train_habits_from_truth(setup.train_days) if setup.train_days else HabitModel(setup.test_day.graph)
    log(f"habits trained on {len(setup.train_days)} days ({habits.transitions} transitions)")

    configs = [{m: single_w[m]} for m in METHODS]
    sub_w = {m: weights[m] if weights[m] > 0 else base[m] for m in METHODS}
    configs += [{m: sub_w[m] for m in combo} for size in (2, 3) for combo in itertools.combinations(METHODS, size)]
    configs.append(dict(weights))
    hybrid_idx = len(configs) - 1
    log(f"test pass ({len(configs)} configurations)")
    test = run_pass(
        setup.test_day,
        setup.devices,
        setup.installed,
        configs,
        tables,
        sim_seed=23,
        habits=habits,
        heading_config=hybrid_idx,
    )
    log(f"  {test.seconds:.0f}s")
    acc = accuracy(setup.test_day, test)
    tacc = transition_accuracy(setup.test_day, test)
    lat = latency(setup.test_day, test)
    lsc = log_score(test)
    rows = []
    for i, cfg in enumerate(configs):
        rows.append(
            {
                "methods": name_of(cfg),
                "size": len([m for m in cfg if cfg[m] > 0]),
                "accuracy": round(float(acc[i]), 4),
                "transitionAccuracy": round(float(tacc[i]), 4),
                "logScore": round(float(lsc[i]), 4),
                "latency": lat[i],
            }
        )
    head = heading_metrics(setup.test_day, test)
    best_single = max(rows[: len(METHODS)], key=lambda r: r["accuracy"])
    best_pair = max([r for r in rows if r["size"] == 2], key=lambda r: r["accuracy"])
    best_triple = max([r for r in rows if r["size"] == 3], key=lambda r: r["accuracy"])
    return {
        "tables": tables,
        "habits": habits,
        "rows": rows,
        "heading": head,
        "summary": {
            "bestSingle": best_single,
            "bestPair": best_pair,
            "bestTriple": best_triple,
            "hybrid": rows[hybrid_idx],
            "bestSubset": max(rows[:hybrid_idx], key=lambda r: r["accuracy"]),
        },
        "seconds": time.perf_counter() - t_start,
        "steps": int(setup.test_day.n_steps),
        "people": setup.test_day.people,
    }


def write_card(result: dict, setup: EvalSetup, out_dir: Path = ARTIFACT_DIR) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    result["tables"].save(out_dir / "tables.json")
    (out_dir / "habits.json").write_text(json.dumps(result["habits"].to_json()))
    s = result["summary"]
    singles = {r["methods"]: r["accuracy"] for r in result["rows"] if r["size"] == 1}
    metrics = {f"acc_{k}": v for k, v in singles.items()}
    metrics.update(
        {
            "acc_best_pair": s["bestPair"]["accuracy"],
            "acc_best_triple": s["bestTriple"]["accuracy"],
            "acc_hybrid": s["hybrid"]["accuracy"],
            "acc_best_subset": s["bestSubset"]["accuracy"],
            "transition_acc_hybrid": s["hybrid"]["transitionAccuracy"],
            "latency_median_s_hybrid": s["hybrid"]["latency"]["medianS"],
            "heading_top1_10s": result["heading"]["10s"]["hybrid"],
            "heading_top1_30s": result["heading"]["30s"]["hybrid"],
            "heading_chance_10s": result["heading"]["10s"]["chance"],
        }
    )
    card = {
        "architecture": ARCHITECTURE,
        "params": int(sum(len(v) for v in result["habits"].to_json()["c2"])),
        "trainedOn": setup.source,
        "split": setup.split,
        "metrics": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in metrics.items()},
        "artifact": "engine/artifacts/presence/tables.json",
        "date": date.today().isoformat(),
        "source": {
            "kind": "synthetic",
            "name": "Simulated BLE/thermal/PIR/CSI/hint readings from twin truth",
            "note": SYNTHETIC_NOTE,
        },
        "table": result["rows"],
        "heading": result["heading"],
        "steps": result["steps"],
        "people": result["people"],
        "bestSubset": s["bestSubset"]["methods"],
        "hybridMethods": s["hybrid"]["methods"],
        "weights": result["tables"].weights,
        "singleWeights": result["tables"].single_weights,
        "runtimeS": round(result["seconds"], 1),
    }
    (out_dir / "card.json").write_text(json.dumps(card, indent=1))
    return card


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["fixture", "twin"], default="twin")
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--train-days", type=int, default=7)
    ap.add_argument("--out", type=Path, default=ARTIFACT_DIR)
    a = ap.parse_args()
    if a.source == "twin":
        from .twin_days import twin_setup

        setup = twin_setup(hours=a.hours, train_days=a.train_days, start_h=a.start)
    else:
        setup = fixture_setup(hours=a.hours, train_days=a.train_days, start_h=a.start)
    result = evaluate(setup)
    card = write_card(result, setup, a.out)
    print(json.dumps({k: card[k] for k in ("metrics", "heading", "weights")}, indent=1))


if __name__ == "__main__":
    main()
