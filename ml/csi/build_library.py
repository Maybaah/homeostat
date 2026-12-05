import datetime as dt
import importlib.util
import json

import numpy as np
import onnxruntime as ort

from common import ARTIFACTS, NTU_CLASSES, RAW, REPO, UT_CLASSES, WORK
from train_activity import load_uthar

SEED = 5
PER_CLASS = 3
OUT = ARTIFACTS / "samples"

spec = importlib.util.spec_from_file_location("breathing", REPO / "engine" / "homeostat" / "csi" / "breathing.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

SOURCES = {
    "ntufi": {
        "dataset": "NTU-Fi HAR",
        "licence": "research use, SenseFi distribution (github.com/xyanchen/WiFi-CSI-Sensing-Benchmark)",
        "hardware": "Atheros CSI tool, TP-Link N750, 5 GHz 40 MHz, 3 antennas x 114 subcarriers",
    },
    "uthar": {
        "dataset": "UT-HAR",
        "licence": "research use, SenseFi distribution of Yousefi et al. 2017",
        "hardware": "Intel 5300, 3 antennas x 30 subcarriers",
    },
    "wallhack": {
        "dataset": "Wallhack1.8k",
        "licence": "CC BY 4.0 (Zenodo 13950918)",
        "hardware": "ESP32-S3, 52 L-LTF subcarriers, 100 Hz",
    },
    "intel": {
        "dataset": "Intel Wi-Fi CSI Respiratory Sensing Dataset",
        "licence": "CC BY 4.0 (Zenodo 20122379)",
        "hardware": "Intel Wi-Fi, 20 MHz, 52 subcarriers, ~55 Hz",
    },
}


def softmax(z):
    e = np.exp(z - z.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def run(sess, x):
    return softmax(sess.run(None, {"csi": x[None].astype(np.float32)})[0])[0]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.npz"):
        old.unlink()
    rng = np.random.default_rng(SEED)
    entries = []

    def save(sid, arrays, **meta):
        np.savez_compressed(OUT / f"{sid}.npz", **{k: v.astype(np.float16) for k, v in arrays.items()})
        entries.append({"id": sid, "file": f"samples/{sid}.npz", **meta})

    sess = ort.InferenceSession(str(ARTIFACTS / "activity_ntufi.onnx"), providers=["CPUExecutionProvider"])
    d = np.load(WORK / "ntufi_har.npz", allow_pickle=False)
    te = np.where(d["split"] == "test")[0]
    for c, cls in enumerate(NTU_CLASSES):
        for k in rng.choice(te[d["y"][te] == c], PER_CLASS, replace=False):
            x = d["x"][k].astype(np.float32)
            p = run(sess, x)
            save(
                f"ntufi-{d['ids'][k]}", {"amp": x}, family="ntufi", activity=cls, model="activity_ntufi",
                split="test", recording=f"NTU-Fi_HAR/test_amp/{cls}/{d['ids'][k]}.mat", subcarriers=342,
                samples=500, sampleRateHz=125.0, durationS=4.0,
                rateNote="2000 packets at the 500 Hz stated by EfficientFi, averaged by 4",
                expected={"label": NTU_CLASSES[int(p.argmax())], "probs": [round(float(v), 5) for v in p]},
            )

    sess = ort.InferenceSession(str(ARTIFACTS / "activity_uthar.onnx"), providers=["CPUExecutionProvider"])
    x, y, _, _, te, _, _ = load_uthar()
    for c, cls in enumerate(UT_CLASSES):
        for k in rng.choice(te[y[te] == c], PER_CLASS, replace=False):
            xx = x[k].astype(np.float32)
            p = run(sess, xx)
            save(
                f"uthar-{cls}-{int(k - te[0])}", {"amp": xx}, family="uthar", activity=cls, model="activity_uthar",
                split="test", recording=f"UT_HAR/data/X_test.csv[{int(k - te[0])}]", subcarriers=90, samples=250,
                sampleRateHz=None, durationS=None,
                rateNote="time base not documented in the SenseFi distribution",
                expected={"label": UT_CLASSES[int(p.argmax())], "probs": [round(float(v), 5) for v in p]},
            )

    sess = ort.InferenceSession(str(ARTIFACTS / "presence_wallhack.onnx"), providers=["CPUExecutionProvider"])
    w = np.load(WORK / "wallhack.npz", allow_pickle=False)
    for setup in ("LOS_BQ", "NLOS_BQ", "LOS_PIFA"):
        b = w[f"{setup}_b1"].astype(np.float32)
        n = b.shape[1]
        i0 = int(rng.integers(int(0.86 * n), n - 400))
        clips = [("empty", f"{setup}/b1.csv", b[:, i0:i0 + 400])]
        for kind, act in (("w5", "walking"), ("ww5", "walking_waving")):
            a = w[f"{setup}_{kind}"].astype(np.float32)
            j = int(rng.integers(0, a.shape[1] - 400))
            clips.append((act, f"{setup}/{kind}.csv", a[:, j:j + 400]))
        for act, rec, clip in clips:
            p = run(sess, clip)
            save(
                f"wallhack-{setup.lower()}-{act}", {"amp": clip}, family="wallhack", activity=act,
                model="presence_wallhack", split="test", recording=f"wallhack1.8k/{rec}", subcarriers=52, samples=400,
                sampleRateHz=100.0, durationS=4.0, rateNote="100 Hz packet rate (dataset readme)",
                expected={"label": ["empty", "occupied"][int(p.argmax())], "probs": [round(float(v), 5) for v in p]},
            )

    prefix = "CSI_complex1_aligned_fixedPiOffset_20MHz_"
    for name, act in (("Empty_for_WiSENSE26Paper", "empty"), ("OneSitting_for_WiSENSE26Paper", "sitting"), ("OneSitting_IFcomputer", "sitting")):
        raw = np.genfromtxt(RAW / "intel-resp" / f"{prefix}{name}.csv", delimiter=",", skip_header=1)
        t = raw[:, 0] - raw[0, 0]
        amp = np.abs(raw[:, 2::2] + 1j * raw[:, 3::2]).T
        a10 = br.resample_uniform(amp, t, 10.0)[:, :600].astype(np.float16).astype(np.float32)
        a100 = br.resample_uniform(amp, t, 100.0)[:, 1000:1400].astype(np.float16).astype(np.float32)
        e = br.estimate(a10[:, :320])
        pp = run(sess, a100.astype(np.float32))
        save(
            f"intel-{act}-{name.split('_')[0].lower()}{len([x for x in entries if x['family'] == 'intel'])}",
            {"amp": a10, "amp100": a100}, family="intel", activity=act, model="breathing", split="none (no training)",
            recording=f"{prefix}{name}.csv", subcarriers=52, samples=600, sampleRateHz=10.0, durationS=60.0,
            rateNote="~55 Hz irregular packets resampled to 10 Hz (breathing) and 100 Hz (presence window)",
            expected={"label": act, "bpm": round(e.bpm, 3), "confidence": round(e.confidence, 4),
                      "presenceProbs": [round(float(v), 5) for v in pp]},
        )

    lib = {
        "version": 1,
        "date": dt.date.today().isoformat(),
        "script": "ml/csi/build_library.py",
        "seed": SEED,
        "selection": "random clips (seeded) from each dataset's held-out test split; not filtered by correctness",
        "classes": {"activity_ntufi": NTU_CLASSES, "activity_uthar": UT_CLASSES, "presence_wallhack": ["empty", "occupied"]},
        "sources": SOURCES,
        "samples": entries,
    }
    (ARTIFACTS / "library.json").write_text(json.dumps(lib, indent=1), encoding="utf-8")
    total = sum(f.stat().st_size for f in OUT.glob("*.npz"))
    correct = sum(1 for e in entries if e["family"] in ("ntufi", "uthar") and e["expected"]["label"] == e["activity"])
    n_act = sum(1 for e in entries if e["family"] in ("ntufi", "uthar"))
    print(len(entries), "samples", round(total / 1e6, 2), "MB", f"activity clips correct {correct}/{n_act}")
    for e in entries:
        if e["family"] == "wallhack" or e["family"] == "intel":
            print(e["id"], e["expected"])


if __name__ == "__main__":
    main()
