import csv
import json
from pathlib import Path

import numpy as np

from common import RAW, WORK

ROOT = RAW / "wallhack1.8k" / "x" / "wallhack1.8k"
SUBCARRIERS = list(range(6, 32)) + list(range(33, 59))


def load_recording(path: Path) -> tuple[np.ndarray, np.ndarray]:
    amps, ts = [], []
    csv.field_size_limit(1 << 24)
    with open(path, newline="") as f:
        r = csv.DictReader(f)
        for row in r:
            vals = json.loads(row["data"])
            if not isinstance(vals, list) or len(vals) < 2 * 59:
                continue
            h = np.asarray(vals[: 2 * 64], dtype=np.float32)
            if h.size < 128:
                continue
            a = np.hypot(h[0::2], h[1::2])[SUBCARRIERS]
            amps.append(a)
            ts.append(float(row["local_timestamp"]))
    return np.stack(amps).T.astype(np.float32), np.asarray(ts, dtype=np.float64)


def main() -> None:
    out = {}
    for scen in ("LOS", "NLOS"):
        for system in ("BQ", "PIFA"):
            for p in sorted((ROOT / scen / system).glob("*.csv")):
                a, t = load_recording(p)
                key = f"{scen}_{system}_{p.stem}"
                out[key] = a.astype(np.float16)
                out[key + "__t"] = t
                print(key, a.shape, f"{(t[-1] - t[0]) / 1e6:.1f}s", flush=True)
    np.savez(WORK / "wallhack.npz", **out)


if __name__ == "__main__":
    main()
