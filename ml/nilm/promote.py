"""Replace a card entry and its ONNX with the train_state.py candidate only if it beats the card on house 2.

Rule (fixed before the candidates were evaluated): the runtime-mode (reflect-5) on/off F1 must be higher than the
card's, and the offline on/off F1 must not drop by more than 0.02; if the runtime F1 is within 0.005, the lower
offline MAE wins. An appliance whose house-2 on/off F1 stays below 0.5 in either mode is marked degraded.
"""
import json
import shutil
from pathlib import Path

from common import ARTIFACTS

RUNS = Path(__file__).resolve().parent / "runs" / "state"
SUPPRESSED_BY_KETTLE = ("washing_machine", "dishwasher", "microwave")
DEGRADED_BELOW = 0.5


def better(new: dict, old: dict) -> bool:
    nr, orr = new["test"]["reflect-5"]["f1AtDetectP"], old["onlineMetrics"]["reflect-5"]["f1"]
    no, oo = new["test"]["offline"]["f1AtDetectP"], old["metrics"]["f1"]
    if no < oo - 0.02:
        return False
    if abs(nr - orr) <= 0.005:
        return new["test"]["offline"]["maeW"] < old["metrics"]["maeW"]
    return nr > orr


def main() -> None:
    card_path = ARTIFACTS / "card.json"
    card = json.loads(card_path.read_text())
    for name, info in card["appliances"].items():
        cand_path = RUNS / f"{name}.json"
        if cand_path.exists() and "previous" not in info:
            new = json.loads(cand_path.read_text())
            ok = better(new, info) and new["artifactBytes"] < 25e6
            print(name, "replace" if ok else "keep", "new offline/runtime F1",
                  new["test"]["offline"]["f1AtDetectP"], new["test"]["reflect-5"]["f1AtDetectP"],
                  "old", info["metrics"]["f1"], info["onlineMetrics"]["reflect-5"]["f1"])
            if ok:
                off, rt = new["test"]["offline"], new["test"]["reflect-5"]
                previous = {k: info[k] for k in ("metrics", "onlineMetrics", "detector", "params", "trainMinutes", "epochs")
                            if k in info}
                previous["architecture"] = "seq2point, power output thresholded at detectW"
                shutil.copyfile(RUNS / f"{name}.onnx", ARTIFACTS / info["artifact"])
                info.update({
                    "params": new["params"], "artifactBytes": new["artifactBytes"],
                    "architecture": "seq2point trunk with a power head and an on/off head; power gated by on-probability",
                    "trainingScript": "ml/nilm/train_state.py",
                    "augment": new["augment"],
                    "metrics": {"maeW": off["maeW"], "sae": off["sae"], "f1": off["f1AtDetectP"], "f1Watts": off["f1Watts"],
                                "testWindows": off["windows"], "onFractionTruth": off["onFractionTruth"]},
                    "onlineMetrics": {"offline": {"maeW": off["maeW"], "sae": off["sae"], "f1": off["f1AtDetectP"],
                                                  "windows": off["windows"]},
                                      "reflect-5": {"maeW": rt["maeW"], "sae": rt["sae"], "f1": rt["f1AtDetectP"],
                                                    "windows": rt["windows"]},
                                      "stride": 1},
                    "trainMinutes": new["trainMinutes"], "epochs": new["epochs"],
                    "onnxParityMaxAbsW": new["onnxParityMaxAbsW"],
                    "detectP": new["detectP"], "minOnSamples": new["minOnSamples"],
                    "detector": {"mode": "reflect-5", "detectP": new["detectP"], "minOnSamples": new["minOnSamples"],
                                 "valF1Detector": new["valF1Detector"], "testF1Detector": rt["f1Detector"],
                                 "testF1AtDetectP": rt["f1AtDetectP"], "testWindows": rt["windows"]},
                    "previous": previous,
                })
        if name in SUPPRESSED_BY_KETTLE:
            info["suppressedBy"] = ["kettle"]
        worst = min(info["metrics"]["f1"], info["onlineMetrics"]["reflect-5"]["f1"])
        if worst < DEGRADED_BELOW:
            info["status"] = "degraded"
            info["statusNote"] = f"on/off F1 {worst:.2f} on unseen house 2"
        else:
            info.pop("status", None)
            info.pop("statusNote", None)
    card["detectorNote"] = ("on = on-probability >= detectP (models with an on/off head) or power >= detectW, confirmed "
                            "for minOnSamples samples, both tuned on houses 1/5 validation in reflect-5 mode; washer, "
                            "dishwasher and microwave cannot switch on while the kettle is on (suppressedBy)")
    card_path.write_text(json.dumps(card, indent=2))


if __name__ == "__main__":
    main()
