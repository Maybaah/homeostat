import datetime as dt
import importlib.util
import io
import json
import tarfile
import zipfile

import numpy as np

from common import ARTIFACTS, RAW, REPO, REPORTS

spec = importlib.util.spec_from_file_location("breathing", REPO / "engine" / "homeostat" / "csi" / "breathing.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

ZIP = RAW / "nist-breathesmart" / "BreatheSmartv2.zip"
TUNE = ["Table 5/Att10dB"]
HELD_OUT = ["Table 5/Att0dB", "Table 5/Att20dB", "Table 5/Att30dB"]
BANDS = [(0.05, 0.5), (0.08, 0.5), (0.1, 0.5), (0.1, 0.6)]
WIN_S, STEP_S = 32.0, 4.0


def read_csv(t: tarfile.TarFile, suffix: str) -> str:
    m = next(m for m in t.getmembers() if m.isfile() and m.name.endswith(suffix))
    return t.extractfile(m).read().decode()


def parse_matrix(text: str, cols: int = 1026) -> np.ndarray:
    rows = [line.split(",")[:cols] for line in text.splitlines() if line.strip()]
    return np.array(rows, dtype=np.float64)


def load_recording(raw: bytes) -> tuple[np.ndarray, float, float]:
    t = tarfile.open(fileobj=io.BytesIO(raw))
    cfg = dict(line.split(",", 1) for line in read_csv(t, "config0001/config0001.csv").splitlines()[1:] if "," in line)
    re_, im = (parse_matrix(read_csv(t, suffix)) for suffix in ("_csi_real_log.csv", "_csi_imag_log.csv"))
    amp = np.abs(re_ + 1j * im)
    amp = amp[:, amp.mean(axis=0) > 1.0].T
    return amp, float(cfg["bpm"]), float(cfg["msgFreq"])


def load_group(z: zipfile.ZipFile, group: str) -> list[dict]:
    out = []
    for name in sorted(n for n in z.namelist() if n.startswith(group + "/") and n.endswith(".tar.gz")):
        amp, bpm, fs = load_recording(z.read(name))
        out.append({"name": name, "amp": amp, "bpm": bpm, "fs": fs})
    print(group, len(out), flush=True)
    return out


def windows(a: np.ndarray, fs: float):
    w, s = int(WIN_S * fs), int(STEP_S * fs)
    for i in range(0, a.shape[1] - w + 1, s):
        yield a[:, i:i + w]


_cache: dict[tuple[str, tuple[float, float]], list[tuple[float, float]]] = {}


def estimates(r: dict, band: tuple[float, float]) -> list[tuple[float, float]]:
    key = (r["name"], band)
    if key not in _cache:
        _cache[key] = [
            (abs(e.bpm - r["bpm"]), e.confidence)
            for e in (br.estimate(w, fs=r["fs"], band=band) for w in windows(r["amp"], r["fs"]))
        ]
    return _cache[key]


def evaluate(recs: list[dict], band: tuple[float, float], lo_bpm: float = 0.0) -> dict:
    rows = [x for r in recs if r["bpm"] >= lo_bpm for x in estimates(r, band)]
    errs, confs = np.array([e for e, _ in rows]), np.array([c for _, c in rows])
    hi = confs >= 0.5
    return {
        "windows": int(len(errs)),
        "maeBpm": round(float(errs.mean()), 3),
        "medianAbsErrBpm": round(float(np.median(errs)), 3),
        "within2BpmPct": round(float((errs <= 2).mean() * 100), 1),
        "within1BpmPct": round(float((errs <= 1).mean() * 100), 1),
        "shareConfidence>=0.5": round(float(hi.mean()), 3),
        "maeBpmWhenConfidence>=0.5": round(float(errs[hi].mean()), 3) if hi.any() else None,
    }


def main() -> None:
    z = zipfile.ZipFile(ZIP)
    tune = [r for g in TUNE for r in load_group(z, g)]
    held = {g: load_group(z, g) for g in HELD_OUT}
    all_held = [r for rs in held.values() for r in rs]
    in_band_lo = br.BAND_HZ[0] * 60
    tuning = {f"{b[0]}-{b[1]} Hz": evaluate(tune, b)["maeBpm"] for b in BANDS}
    best = min(BANDS, key=lambda b: tuning[f"{b[0]}-{b[1]} Hz"])
    print("tuning", tuning, "best", best)
    report = {
        "dataset": "NIST BreatheSmart v2 (data.nist.gov mds2-2963, NIST open licence): anatomically correct breathing manikin, programmed rate 3-30 bpm, 60 s per recording at 10 CSI frames/s, 802.11n 3x3, 40 MHz",
        "tuneSplit": TUNE,
        "heldOutSplit": HELD_OUT,
        "tuningMaeBpmByBand": tuning,
        "bestBandOnTuneSplit": list(best),
        "heldOut": {
            "defaultBand": {
                "allRates": evaluate(all_held, br.BAND_HZ),
                "ratesInBand": evaluate(all_held, br.BAND_HZ, in_band_lo),
                "byGroup": {g: evaluate(rs, br.BAND_HZ, in_band_lo) for g, rs in held.items()},
            },
            "tunedBand": {
                "allRates": evaluate(all_held, best),
                "ratesInBand": evaluate(all_held, best, in_band_lo),
            },
        },
        "recordingsHeldOut": len(all_held),
        "recordingsTune": len(tune),
    }
    print(json.dumps(report["heldOut"], indent=1))
    (REPORTS / "breathing_nist.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    card_path = ARTIFACTS / "breathing.card.json"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    d = report["heldOut"]["defaultBand"]["ratesInBand"]
    card["metrics"].update({
        "realMaeBpm": d["maeBpm"],
        "realWithin2BpmPct": d["within2BpmPct"],
        "realWithin1BpmPct": d["within1BpmPct"],
    })
    card["trainedOn"] = (
        "no training; validated on NIST BreatheSmart v2 (mds2-2963, real CSI of a breathing manikin with programmed reference rate) "
        "and on the Intel Wi-Fi CSI Respiratory Sensing Dataset (Zenodo 20122379, CC BY 4.0, human, no reference rate)"
    )
    card["metricNotes"] = (
        f"realMaeBpm / realWithin2BpmPct are measured on real CSI with a reference rate: NIST BreatheSmart manikin recordings "
        f"held out from tuning ({', '.join(HELD_OUT)}), rates {in_band_lo:.0f}-30 bpm (the estimator's band), {d['windows']} windows of "
        f"{WIN_S:.0f} s. The subject is a mechanical manikin, not a person: real radio channel and real chest motion, but no body sway. "
        "syntheticMaeBpm is a modelled breathing signal over real empty-room CSI. realConfidenceAucSittingVsEmpty is on human Intel recordings."
    )
    card["report"]["realReference"] = report
    card["scripts"] = ["ml/csi/validate_breathing.py", "ml/csi/validate_breathing_nist.py"]
    card["date"] = dt.date.today().isoformat()
    card_path.write_text(json.dumps(card, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
