import json
from datetime import UTC, datetime
from pathlib import Path

from common import AGG_MEAN, AGG_STD, APPLIANCES, ARTIFACTS, SAMPLE_S, WINDOW

RUNS = Path(__file__).resolve().parent / "runs"


def main() -> None:
    apps = {}
    for name in APPLIANCES:
        p = RUNS / f"{name}.json"
        if not p.exists():
            continue
        r = json.loads(p.read_text())
        test = r["test"]["h2"]
        entry = {
            "label": r["label"], "artifact": r["artifact"], "artifactBytes": r["artifactBytes"], "params": r["params"],
            "onW": r["onW"], "maxW": r["maxW"], "norm": r["norm"],
            "trainedOn": {f"house {k}": v for k, v in r["train"].items()},
            "testedOn": "house 2 (" + test["start"][:10] + " to " + test["end"][:10] + ")",
            "metrics": {"maeW": test["maeW"], "sae": test["sae"], "f1": test["f1"], "precision": test["precision"],
                        "recall": test["recall"], "testWindows": test["windows"], "onFractionTruth": test["onFractionTruth"]},
            "trainMinutes": r["trainMinutes"], "epochs": r["epochs"], "onnxParityMaxAbsW": r["onnxParityMaxAbsW"],
        }
        po = RUNS / f"{name}_online.json"
        if po.exists():
            o = json.loads(po.read_text())
            entry["onlineMetrics"] = {mode: {k: o[f"h2_{mode}"][k] for k in ("maeW", "sae", "f1", "precision", "recall", "windows")}
                                      for mode in ("offline", "reflect-0", "reflect-5", "reflect-10", "hold") if f"h2_{mode}" in o}
            entry["onlineMetrics"]["stride"] = o["stride"]
        pd_ = RUNS / f"{name}_detect.json"
        if pd_.exists():
            d = json.loads(pd_.read_text())
            entry["detectW"] = d["detectW"]
            entry["detector"] = d
        apps[name] = entry
    card = {
        "architecture": f"seq2point (Zhang et al. 2018): 5 conv layers 30x10, 30x8, 40x6, 50x5, 50x5, dense 128, window {WINDOW} samples at {SAMPLE_S} s",
        "data": "UK-DALE (Kelly & Knottenbelt 2015, CC BY 4.0) via Hugging Face mirror nz00shuuuu/uk-dale-haystack (1:1 float32 export of ukdale.h5) "
                "and SohamKarandikar-eaton/uk-dale-disaggregated-2017 (house 1 kettle, channel 10, 2017-01 to 2017-04)",
        "split": "train houses 1 and 5 (last 10% of each house in time used for early stopping), test house 2 (never seen in training)",
        "metricsNote": "MAE in watts per 6 s sample, SAE = |sum(pred) - sum(truth)| / sum(truth) over the whole test period, "
                       "F1 of on/off with the per-appliance onW threshold applied to both prediction and truth. "
                       "metrics: offline midpoint window over every valid test window (torch, ONNX parity checked). "
                       "onlineMetrics: deployed ONNX on every stride-th test window; 'reflect-L' = runtime mode whose window is "
                       "centred L samples (L x 6 s) before the newest reading, with the unseen future mirrored about the newest "
                       "reading (reflect-0 = zero latency); 'hold' = future filled with the latest reading.",
        "runtimeMode": "reflect-5",
        "detectorNote": "detectW: on/off threshold for the runtime detector, chosen to maximise F1 on the validation part of the "
                        "training houses (reflect-5 mode), never on house 2; detector.testF1AtDetectW is that threshold on house 2 "
                        "(random sample of test windows), testF1AtOnW the standard threshold on the same sample.",
        "inputNorm": {"aggMean": AGG_MEAN, "aggStd": AGG_STD},
        "io": {"input": "mains_w float32 [batch, 599] raw watts", "output": "appliance_w float32 [batch] watts at the window midpoint"},
        "sampleS": SAMPLE_S, "window": WINDOW,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "trainingScript": "ml/nilm/train.py", "appliances": apps,
    }
    (ARTIFACTS / "card.json").write_text(json.dumps(card, indent=2))
    print(json.dumps({k: (v["metrics"], v.get("onlineMetrics", {}).get("reflect-0")) for k, v in apps.items()}, indent=1))


if __name__ == "__main__":
    main()
