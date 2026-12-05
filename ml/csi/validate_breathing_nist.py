"""NIST BreatheSmart v2 breathing-rate evaluation. Run: uv run --project ml/csi python ml/csi/validate_breathing_nist.py
Development (grid over window, top-k, harmonic check, confidence threshold) uses only the dev split; the held-out
split is scored once with the chosen setting. Recordings are deduplicated by CSI content (the archive repeats
many recordings across its tables) and split by recording with a fixed seed."""

import datetime as dt
import hashlib
import importlib.util
import io
import itertools
import json
import pickle
import sys
import tarfile
import zipfile

import numpy as np

from common import ARTIFACTS, RAW, REPO, REPORTS, WORK

spec = importlib.util.spec_from_file_location("breathing", REPO / "engine" / "homeostat" / "csi" / "breathing.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

ZIP = RAW / "nist-breathesmart" / "BreatheSmartv2.zip"
CACHE = WORK / "nist_breathesmart_unique.pkl"
SPLIT = REPORTS / "breathing_nist_split.json"
SEED, HELD_FRAC = 418, 0.4
STEP_S = 4.0
LEGACY_WIN_S = 32.0
GRID = {"win_s": (32.0, 45.0, 60.0), "top_k": (10,), "harmonic_ratio": (0.0, 0.5)}
THRESHOLDS = np.round(np.arange(0.1, 0.61, 0.02), 2)
TARGET_COVERED_MAE = 1.5


def read_csv(t: tarfile.TarFile, suffix: str) -> str:
    m = next(m for m in t.getmembers() if m.isfile() and m.name.endswith(suffix))
    return t.extractfile(m).read().decode()


def parse(text: str, cols: int, dtype=np.float32) -> np.ndarray:
    return np.array([line.split(",")[:cols] for line in text.splitlines() if line.strip()], dtype=dtype)


def load_unique() -> dict[str, dict]:
    if CACHE.exists():
        return pickle.loads(CACHE.read_bytes())
    z = zipfile.ZipFile(ZIP)
    out: dict[str, dict] = {}
    hashes: set[str] = set()
    for name in sorted(n for n in z.namelist() if n.endswith(".tar.gz")):
        t = tarfile.open(fileobj=io.BytesIO(z.read(name)))
        cfg = dict(line.split(",", 1) for line in read_csv(t, "config0001/config0001.csv").splitlines()[1:] if "," in line)
        re_, im = (parse(read_csv(t, s), 1026) for s in ("_csi_real_log.csv", "_csi_imag_log.csv"))
        csi = (re_ + 1j * im).astype(np.complex64)
        h = hashlib.sha1(csi.tobytes()).hexdigest()
        if h in hashes:
            continue
        hashes.add(h)
        ts = parse(read_csv(t, "_csi_status_log.csv"), 1, np.float64)[:, 0]
        ts = ts - ts[0]
        ok = np.concatenate([[True], np.diff(ts) > 1e-3])
        out[name] = {
            "c": csi.reshape(len(ts), 3, 3, 114)[:, :, :2, :56][ok],
            "ts": ts[ok],
            "bpm": float(cfg["bpm"]),
            "fs": float(cfg["msgFreq"]),
            "hash": h,
        }
        print(name, flush=True)
    CACHE.write_bytes(pickle.dumps(out))
    return out


def make_split(recs: dict[str, dict]) -> dict:
    names = sorted(recs)
    perm = np.random.default_rng(SEED).permutation(len(names))
    n_held = int(round(HELD_FRAC * len(names)))
    held = sorted(names[i] for i in perm[:n_held])
    dev = sorted(names[i] for i in perm[n_held:])
    split = {
        "seed": SEED,
        "heldOutFraction": HELD_FRAC,
        "unit": "recording (60 s capture, deduplicated by CSI content sha1)",
        "dev": [{"name": n, "bpm": recs[n]["bpm"], "sha1": recs[n]["hash"]} for n in dev],
        "heldOut": [{"name": n, "bpm": recs[n]["bpm"], "sha1": recs[n]["hash"]} for n in held],
    }
    SPLIT.write_text(json.dumps(split, indent=1), encoding="utf-8")
    return split


def phase_series(r: dict) -> np.ndarray:
    return br.resample_antialiased(br.conj_phase(r["c"]), r["ts"], br.FS_HZ)


def legacy_windows(r: dict) -> list[tuple[float, float]]:
    amp = np.abs(r["c"]).reshape(len(r["ts"]), -1).T.astype(np.float64)
    amp = amp[amp.mean(axis=1) > 1.0]
    fs = r["fs"]
    w, s = int(LEGACY_WIN_S * fs), int(STEP_S * fs)
    out = []
    for i in range(0, amp.shape[1] - w + 1, s):
        e = br.estimate_legacy(amp[:, i : i + w], fs=fs)
        out.append((abs(e.bpm - r["bpm"]), e.confidence))
    return out


def new_windows(x: np.ndarray, ref: float, win_s: float, **kw) -> list[tuple[float, float]]:
    fs = br.FS_HZ
    w, s = int(win_s * fs), int(STEP_S * fs)
    starts = list(range(0, x.shape[1] - w + 1, s)) or [0]
    out = []
    for i in starts:
        e = br.estimate_rate(x[:, i : i + w], fs=fs, **kw)
        out.append((abs(e.bpm - ref), e.confidence))
    return out


def summarise(rows: list[tuple[float, float]], thr: float | None = None) -> dict:
    a = np.array(rows)
    e, c = a[:, 0], a[:, 1]
    out = {
        "windows": int(len(e)),
        "maeBpm": round(float(e.mean()), 3),
        "medianAbsErrBpm": round(float(np.median(e)), 3),
        "within2BpmPct": round(float((e <= 2).mean() * 100), 1),
        "within1BpmPct": round(float((e <= 1).mean() * 100), 1),
    }
    if thr is not None:
        cov = c >= thr
        out.update({
            "confidenceThreshold": thr,
            "coveragePct": round(float(cov.mean() * 100), 1),
            "coveredMaeBpm": round(float(e[cov].mean()), 3) if cov.any() else None,
            "coveredMedianAbsErrBpm": round(float(np.median(e[cov])), 3) if cov.any() else None,
            "coveredWithin2BpmPct": round(float((e[cov] <= 2).mean() * 100), 1) if cov.any() else None,
        })
    return out


def pick_threshold(rows: list[tuple[float, float]]) -> float:
    a = np.array(rows)
    for t in THRESHOLDS:
        cov = a[:, 1] >= t
        if cov.any() and a[cov, 0].mean() <= TARGET_COVERED_MAE:
            return float(t)
    return float(THRESHOLDS[-1])


def main() -> None:
    recs = load_unique()
    split = make_split(recs)
    dev = [recs[d["name"]] for d in split["dev"]]
    held = [recs[d["name"]] for d in split["heldOut"]]
    feats = {id(r): phase_series(r) for r in dev + held}
    grid = []
    for win_s, top_k, harm in itertools.product(*GRID.values()):
        rows = [x for r in dev for x in new_windows(feats[id(r)], r["bpm"], win_s, top_k=top_k, harmonic_ratio=harm)]
        s = summarise(rows)
        grid.append({"winS": win_s, "topK": top_k, "harmonicRatio": harm, **s})
        print(win_s, top_k, harm, s, flush=True)
    best = min(grid, key=lambda g: (g["maeBpm"], -g["winS"]))
    kw = {"top_k": best["topK"], "harmonic_ratio": best["harmonicRatio"]}
    dev_rows = [x for r in dev for x in new_windows(feats[id(r)], r["bpm"], best["winS"], **kw)]
    thr = pick_threshold(dev_rows)
    held_rows = [x for r in held for x in new_windows(feats[id(r)], r["bpm"], best["winS"], **kw)]
    legacy_held = [x for r in held for x in legacy_windows(r)]
    report = {
        "dataset": "NIST BreatheSmart v2 (data.nist.gov mds2-2963, NIST open licence): anatomically correct breathing manikin, programmed rate 3-30 bpm, 60 s per recording at 3-10 CSI frames/s, 802.11n, 3 rx x 2 tx, 56 subcarriers",
        "method": "antenna phase difference (conjugate multiplication), timestamp resampling to 10 Hz, Hampel, detrend, periodicity-ranked top-k spectra, parabolic peak, half-frequency harmonic check, band 0.05-0.7 Hz",
        "split": {"file": "ml/csi/reports/breathing_nist_split.json", "seed": SEED, "dev": len(dev), "heldOut": len(held)},
        "devGrid": grid,
        "chosen": {"winS": best["winS"], "stepS": STEP_S, **kw, "confidenceThreshold": thr, "rule": f"lowest dev MAE; threshold = lowest with dev covered MAE <= {TARGET_COVERED_MAE} bpm"},
        "dev": summarise(dev_rows, thr),
        "heldOut": summarise(held_rows, thr),
        "heldOutLegacy": summarise(legacy_held, 0.5),
    }
    print(json.dumps({k: report[k] for k in ("chosen", "dev", "heldOut", "heldOutLegacy")}, indent=1))
    (REPORTS / "breathing_nist.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if "--no-card" not in sys.argv:
        write_card(report)


def write_card(report: dict) -> None:
    card_path = ARTIFACTS / "breathing.card.json"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    h, old = report["heldOut"], report["heldOutLegacy"]
    dev_n, held_n, thr, best = report["split"]["dev"], report["split"]["heldOut"], report["chosen"]["confidenceThreshold"], report["chosen"]
    if not (h["maeBpm"] < old["maeBpm"] and h["within2BpmPct"] > old["within2BpmPct"]):
        card["report"]["phaseDifferenceAttempt"] = report
        card["phaseDifferenceAttemptNote"] = (
            f"Antenna phase difference estimator (estimate_rate / estimate_csi) not shipped: on {held_n} held-out "
            f"recordings MAE {h['maeBpm']} bpm, {h['within2BpmPct']}% within 2 bpm, {h['coveragePct']}% coverage at "
            f"confidence {thr} with MAE {h['coveredMaeBpm']} bpm there, against the first estimator's MAE "
            f"{old['maeBpm']} bpm, {old['within2BpmPct']}% within 2 bpm on the same split; on the {dev_n} dev "
            f"recordings it scored MAE {report['dev']['maeBpm']} bpm, {report['dev']['within2BpmPct']}% within 2 bpm, "
            "so the dev result did not generalise and its confidence does not separate right from wrong windows."
        )
        card["scripts"] = ["ml/csi/validate_breathing.py", "ml/csi/validate_breathing_nist.py"]
        card["date"] = dt.date.today().isoformat()
        card_path.write_text(json.dumps(card, indent=2), encoding="utf-8")
        return
    if "previous" not in card:
        card["previous"] = {
            "architecture": card["architecture"],
            "split": card["split"],
            "metrics": dict(card["metrics"]),
            "metricNotes": card.get("metricNotes"),
            "date": card.get("date"),
        }
    card["architecture"] = (
        "phase of conjugate products between receive antennas (amplitude when only one antenna), packets resampled "
        "to 10 Hz by timestamp, Hampel outlier filter, detrend, unit variance; channels ranked by in-band "
        "periodicity, top-k normalised spectra averaged (Hann, 16x zero-padding), parabolic peak interpolation, "
        "half-frequency harmonic check, band 0.05-0.7 Hz (3-42 bpm); confidence = share of combined in-band power "
        "within one resolution bin of the peak"
    )
    card["split"] = f"recording-level dev/held-out split (seed {SEED}, {dev_n}/{held_n} unique recordings), sliding {best['winS']:.0f} s windows, {STEP_S:.0f} s step"
    card["metrics"].update({
        "realMaeBpm": h["maeBpm"],
        "realMedianAbsErrBpm": h["medianAbsErrBpm"],
        "realWithin2BpmPct": h["within2BpmPct"],
        "realWithin1BpmPct": h["within1BpmPct"],
        "realCoveragePct": h["coveragePct"],
        "realCoveredMaeBpm": h["coveredMaeBpm"],
        "realCoveredWithin2BpmPct": h["coveredWithin2BpmPct"],
        "confidenceThreshold": thr,
        "windowS": best["winS"],
    })
    card["metricNotes"] = (
        f"real* metrics: NIST BreatheSmart manikin CSI with programmed reference rate (3-30 bpm), {held_n} held-out "
        f"recordings ({h['windows']} windows of {best['winS']:.0f} s) never used for development; window, top-k, "
        f"harmonic check and confidence threshold were chosen on {dev_n} dev recordings. realCoverage* = windows "
        f"with confidence >= {thr}. The subject is a mechanical manikin, not a person: real radio channel and real "
        "chest motion, but no body sway or irregular breathing, so on a person in a normal room the error is "
        "unverified. previous = the first estimator (amplitude, 0.1-0.5 Hz, first principal component); on this "
        f"held-out split it scores MAE {report['heldOutLegacy']['maeBpm']} bpm, {report['heldOutLegacy']['within2BpmPct']}% within 2 bpm."
    )
    card["report"]["realReference"] = report
    card["scripts"] = ["ml/csi/validate_breathing.py", "ml/csi/validate_breathing_nist.py"]
    card["date"] = dt.date.today().isoformat()
    card_path.write_text(json.dumps(card, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if "--card-only" in sys.argv:
        write_card(json.loads((REPORTS / "breathing_nist.json").read_text(encoding="utf-8")))
    else:
        main()
