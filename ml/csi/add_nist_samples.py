"""Add NIST BreatheSmart manikin recordings (held-out split, with programmed reference rate) to the CSI sample
library with their expected output from the runtime. Run after validate_breathing_nist.py:
cd ml/csi && uv run --project ../../engine python add_nist_samples.py (needs the engine runtime)"""

import json
import sys

import numpy as np

from common import ARTIFACTS, REPO, REPORTS
from validate_breathing_nist import br, load_unique

QUANTILES = (0.1, 0.3, 0.5, 0.7, 0.9)
SOURCE = {
    "dataset": "NIST BreatheSmart v2",
    "licence": "NIST open licence (data.nist.gov mds2-2963)",
    "hardware": "802.11n 5.2 GHz, 3 rx x 2 tx, 56 subcarriers, 10 frames/s",
    "subject": "breathing manikin with programmed rate, not a person; ",
}


def main() -> None:
    recs = load_unique()
    split = json.loads((REPORTS / "breathing_nist_split.json").read_text(encoding="utf-8"))
    held = sorted((d for d in split["heldOut"] if recs[d["name"]]["fs"] == 10.0), key=lambda d: (d["bpm"], d["name"]))
    picks = []
    for q in QUANTILES:
        d = held[min(len(held) - 1, int(q * len(held)))]
        if d not in picks:
            picks.append(d)
    lib_path = ARTIFACTS / "library.json"
    lib = json.loads(lib_path.read_text(encoding="utf-8"))
    lib["sources"]["nist"] = SOURCE
    lib["samples"] = [s for s in lib["samples"] if s["family"] != "nist"]
    for d in picks:
        r = recs[d["name"]]
        amp = br.resample_uniform(np.abs(r["c"][:, 0, 0, :]).T.astype(np.float64), r["ts"], br.FS_HZ)
        n = amp.shape[1]
        sid = "nist-" + d["name"].replace(".tar.gz", "").replace(" ", "").replace("/", "-").lower()
        np.savez_compressed(ARTIFACTS / "samples" / f"{sid}.npz", amp=amp.astype(np.float16))
        lib["samples"].append({
            "id": sid,
            "file": f"samples/{sid}.npz",
            "family": "nist",
            "activity": "breathing manikin",
            "model": "breathing",
            "split": "held-out (ml/csi/reports/breathing_nist_split.json)",
            "recording": d["name"],
            "subcarriers": int(amp.shape[0]),
            "samples": int(n),
            "sampleRateHz": br.FS_HZ,
            "durationS": round(n / br.FS_HZ, 1),
            "rateNote": "packets resampled to 10 Hz by timestamp; amplitude of rx 1 / tx 1, 56 subcarriers",
            "referenceBpm": d["bpm"],
            "expected": {"label": "still", "bpm": 0.0, "confidence": 0.0},
        })
    lib_path.write_text(json.dumps(lib, indent=2), encoding="utf-8")
    sys.path.insert(0, str(REPO / "engine"))
    from homeostat.csi.runtime import CsiRuntime

    rt = CsiRuntime()
    for s in lib["samples"]:
        if s["family"] != "nist":
            continue
        w = rt.infer(s["id"], step=0)
        s["expected"].update({
            "label": w.inference.activity.label,
            "bpm": round(w.inference.breathing.bpm, 3),
            "confidence": round(w.inference.breathing.confidence, 4),
        })
        print(s["id"], s.get("referenceBpm"), s["expected"])
    lib_path.write_text(json.dumps(lib, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
