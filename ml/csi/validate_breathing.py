import datetime as dt
import importlib.util
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from common import ARTIFACTS, RAW, REPO, REPORTS

spec = importlib.util.spec_from_file_location("breathing", REPO / "engine" / "homeostat" / "csi" / "breathing.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

INTEL = RAW / "intel-resp"
PREFIX = "CSI_complex1_aligned_fixedPiOffset_20MHz_"
WIN_S, STEP_S = 32.0, 4.0
SEED = 3


def load(name: str) -> tuple[np.ndarray, float]:
    d = np.genfromtxt(INTEL / f"{PREFIX}{name}.csv", delimiter=",", skip_header=1)
    t = d[:, 0] - d[0, 0]
    amp = np.abs(d[:, 2::2] + 1j * d[:, 3::2]).T
    return br.resample_uniform(amp, t), t[-1]


def windows(a: np.ndarray):
    w, s = int(WIN_S * br.FS_HZ), int(STEP_S * br.FS_HZ)
    for i in range(0, a.shape[1] - w + 1, s):
        yield a[:, i:i + w]


def chest_motion(n: int, fs: float, bpm: float, rng) -> np.ndarray:
    t = np.arange(n) / fs
    f = bpm / 60.0 * (1 + 0.04 * np.sin(2 * np.pi * 0.02 * t + rng.uniform(0, 6.28)))
    phase = 2 * np.pi * np.cumsum(f) / fs + rng.uniform(0, 6.28)
    inhale = 0.5 * (1 - np.cos(phase))
    return inhale ** 1.5 - np.mean(inhale ** 1.5)


def main() -> None:
    rng = np.random.default_rng(SEED)
    report = {"real": {}, "synthetic": {}}
    empty_names = ["Empty", "Empty_for_WiSENSE26Paper"]
    sit_names = ["OneSitting_for_WiSENSE26Paper", "OneSitting_IFcomputer", "OneSitting_IFcomputer_for_WiSENSE26Paper"]
    conf = {"empty": [], "sitting": []}
    for group, names in (("empty", empty_names), ("sitting", sit_names)):
        for nm in names:
            a, dur = load(nm)
            ests = [br.estimate(w) for w in windows(a)]
            conf[group] += [e.confidence for e in ests]
            report["real"][nm] = {
                "durationS": round(float(dur), 1),
                "windows": len(ests),
                "bpmMedian": round(float(np.median([e.bpm for e in ests])), 2),
                "bpmIqr": [round(float(q), 2) for q in np.percentile([e.bpm for e in ests], [25, 75])],
                "confidenceMedian": round(float(np.median([e.confidence for e in ests])), 3),
            }
            print(nm, report["real"][nm])
    y = np.r_[np.zeros(len(conf["empty"])), np.ones(len(conf["sitting"]))]
    auc = float(roc_auc_score(y, np.r_[conf["empty"], conf["sitting"]]))
    report["real"]["confidenceAucSittingVsEmpty"] = round(auc, 4)
    report["real"]["note"] = "Intel Wi-Fi CSI Respiratory Sensing Dataset has no reference respiration rate: these are estimates, not errors."

    empties = [load(nm)[0] for nm in empty_names]
    errs, rows = [], []
    for trial in range(400):
        base = empties[trial % len(empties)]
        w = int(WIN_S * br.FS_HZ)
        i0 = rng.integers(0, base.shape[1] - w)
        seg = base[:, i0:i0 + w]
        bpm = rng.uniform(8, 24)
        depth = float(np.exp(rng.uniform(np.log(0.001), np.log(0.03))))
        s = chest_motion(w, br.FS_HZ, bpm, rng)
        gains = depth * rng.normal(0, 1, (seg.shape[0], 1))
        est = br.estimate(seg * (1 + gains * s[None, :] / (np.abs(s).max() + 1e-9)))
        errs.append(abs(est.bpm - bpm))
        rows.append((depth, abs(est.bpm - bpm), est.confidence))
    errs = np.array(errs)
    rows = np.array(rows)
    hi = rows[:, 2] >= 0.5
    report["synthetic"] = {
        "description": "Modelled chest-motion modulation (8-24 bpm, +-4% rate drift, depth 0.1-3% of amplitude, log-uniform, random per-subcarrier gain) multiplied onto real empty-room CSI from the Intel dataset; 400 random 32 s windows.",
        "maeBpm": round(float(errs.mean()), 3),
        "medianAbsErrBpm": round(float(np.median(errs)), 3),
        "within1BpmPct": round(float((errs <= 1).mean() * 100), 1),
        "maeBpmWhenConfidence>=0.5": round(float(rows[hi, 1].mean()), 3) if hi.any() else None,
        "shareConfidence>=0.5": round(float(hi.mean()), 3),
        "maeByDepth": {
            f"{lo * 100:.1f}-{up * 100:.1f}%": round(float(rows[(rows[:, 0] >= lo) & (rows[:, 0] < up), 1].mean()), 3)
            for lo, up in ((0.001, 0.003), (0.003, 0.01), (0.01, 0.03))
        },
    }
    print(report["synthetic"])
    card = {
        "id": "csi.breathing",
        "task": "breathing rate from Wi-Fi CSI amplitude",
        "architecture": "resample to 10 Hz, per-subcarrier normalise + detrend, Butterworth band-pass 0.1-0.5 Hz (order 2, zero phase), first principal component across subcarriers, Hann-windowed FFT peak in band -> bpm; confidence = clip((log10(peak / off-peak mean) - 0.3) / 0.9, 0, 1)",
        "trainedOn": "no training; validated on the Intel Wi-Fi CSI Respiratory Sensing Dataset (Zenodo 20122379, CC BY 4.0, 20 MHz, 52 subcarriers)",
        "split": f"sliding {WIN_S:.0f} s windows, {STEP_S:.0f} s step",
        "metrics": {
            "syntheticMaeBpm": report["synthetic"]["maeBpm"],
            "syntheticWithin1BpmPct": report["synthetic"]["within1BpmPct"],
            "realConfidenceAucSittingVsEmpty": report["real"]["confidenceAucSittingVsEmpty"],
        },
        "metricNotes": "syntheticMaeBpm is measured on a modelled breathing signal (synthetic) over real empty-room CSI; the real recordings have no reference rate, so only the sitting-vs-empty confidence AUC is a real-data figure.",
        "report": report,
        "script": "ml/csi/validate_breathing.py",
        "seed": SEED,
        "date": dt.date.today().isoformat(),
    }
    (ARTIFACTS / "breathing.card.json").write_text(__import__("json").dumps(card, indent=2), encoding="utf-8")
    (REPORTS / "breathing.json").write_text(__import__("json").dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
