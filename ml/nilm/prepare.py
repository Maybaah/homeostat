import hashlib
import json

import numpy as np
import pandas as pd

from common import GAP_S, HOUSE_METERS, PREPARED, RAW

SIG = RAW / "hf_haystack" / "signals"
SOHAM = RAW / "hf_soham_h1_2017" / "data"
TOL_NS = 12 * 10**9


def load_meter(house: int, meter: int) -> tuple[np.ndarray, np.ndarray]:
    v = np.load(SIG / f"h{house}" / f"m{meter}.npy", allow_pickle=False)
    t = np.load(SIG / f"h{house}" / f"m{meter}.t.npy", allow_pickle=False)
    return t.astype(np.int64), v.astype(np.float32)


def align(tm: np.ndarray, ta: np.ndarray, va: np.ndarray) -> np.ndarray:
    idx = np.searchsorted(ta, tm, side="right") - 1
    out = np.full(len(tm), np.nan, dtype=np.float32)
    ok = idx >= 0
    ok[ok] &= (tm[ok] - ta[idx[ok]]) <= TOL_NS
    out[ok] = va[idx[ok]]
    return out


def main() -> None:
    PREPARED.mkdir(parents=True, exist_ok=True)
    summary = {}
    for house, info in HOUSE_METERS.items():
        tm, vm = load_meter(house, 1)
        order = np.argsort(tm, kind="stable")
        tm, vm = tm[order], vm[order]
        breaks = np.zeros(len(tm), dtype=np.uint8)
        breaks[1:] = np.diff(tm) > GAP_S * 10**9
        arrays = {"t": tm, "mains": vm, "breaks": breaks}
        for meter in info["meters"]:
            ta, va = load_meter(house, meter)
            arrays[f"m{meter}"] = align(tm, ta, va)
        if house == 1:
            df = pd.read_parquet(SOHAM / "channel_10-00000-of-00001.parquet", columns=["timestamp", "power"])
            ta = df["timestamp"].to_numpy(np.int64) * 10**9
            arrays["kettle_h1_2017"] = align(tm, ta, df["power"].to_numpy(np.float32))
        np.savez(PREPARED / f"h{house}.npz", **arrays)
        summary[house] = {
            "samples": int(len(tm)),
            "start": str(pd.Timestamp(int(tm[0]), tz="UTC")),
            "end": str(pd.Timestamp(int(tm[-1]), tz="UTC")),
            "gaps": int(breaks.sum()),
            "coverage": {k: round(float(np.mean(~np.isnan(v))), 4) for k, v in arrays.items() if k not in ("t", "mains", "breaks")},
        }
        print(house, summary[house], flush=True)
    (PREPARED / "summary.json").write_text(json.dumps(summary, indent=2))


def checksums() -> None:
    out = {}
    for p in sorted(RAW.glob("hf_*/**/*")):
        if p.is_file():
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 22), b""):
                    h.update(chunk)
            out[str(p.relative_to(RAW)).replace("\\", "/")] = {"bytes": p.stat().st_size, "sha256": h.hexdigest()}
    (RAW / "checksums.json").write_text(json.dumps(out, indent=2))
    print("total bytes", sum(v["bytes"] for v in out.values()))


if __name__ == "__main__":
    main()
    checksums()
