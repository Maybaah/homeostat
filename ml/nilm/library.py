import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from common import APPLIANCES, ARTIFACTS, REPO, SAMPLE_S, load_house

HOUSE = 2
PER_APPLIANCE = 40
BASE_DAYS = 3
FIXTURE = REPO / "engine" / "tests" / "nilm" / "data" / "h2_kettle_segment.npz"

ACTIVATION = {
    "kettle": {"min_on_s": 12, "min_off_s": 0},
    "microwave": {"min_on_s": 12, "min_off_s": 30},
    "fridge": {"min_on_s": 60, "min_off_s": 12},
    "dishwasher": {"min_on_s": 1800, "min_off_s": 1800},
    "washing_machine": {"min_on_s": 1800, "min_off_s": 160},
}
PAD = 2


def segments(h: dict) -> list[tuple[int, int]]:
    cut = np.flatnonzero(h["breaks"])
    edges = np.concatenate([[0], cut, [len(h["t"])]])
    return [(int(a), int(b)) for a, b in zip(edges[:-1], edges[1:]) if b - a > 10]


def activations(y: np.ndarray, segs, on_w: float, min_on: int, min_off: int) -> list[tuple[int, int]]:
    out = []
    for a, b in segs:
        seg = y[a:b]
        on = np.nan_to_num(seg, nan=0.0) >= on_w
        d = np.diff(np.concatenate([[0], on.astype(np.int8), [0]]))
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        runs = []
        for s, e in zip(starts, ends):
            if runs and s - runs[-1][1] < min_off:
                runs[-1][1] = e
            else:
                runs.append([s, e])
        for s, e in runs:
            if e - s < min_on:
                continue
            s0, e0 = max(0, s - PAD), min(len(seg), e + PAD)
            if np.isnan(seg[s0:e0]).any():
                continue
            out.append((a + s0, a + e0))
    return out


def main() -> None:
    h = load_house(HOUSE)
    segs = segments(h)
    t_s = h["t"] // 10**9
    arrays: dict[str, np.ndarray] = {}
    meta: dict = {"source": {"kind": "dataset", "name": "UK-DALE house 2 (held-out test house)"},
                  "sampleS": SAMPLE_S, "house": HOUSE, "appliances": {}, "base": {}}
    truths = {}
    for name, cfg in APPLIANCES.items():
        meter = cfg["test"][HOUSE]
        y = h[f"m{meter}"]
        truths[name] = y
        p = ACTIVATION[name]
        acts = activations(y, segs, cfg["on_w"], max(1, p["min_on_s"] // SAMPLE_S), p["min_off_s"] // SAMPLE_S)
        pick = np.linspace(0, len(acts) - 1, min(PER_APPLIANCE, len(acts))).round().astype(int) if acts else []
        chosen = [acts[i] for i in pick]
        traces = [np.clip(np.round(y[a:b]), 0, 32767).astype(np.int16) for a, b in chosen]
        arrays[f"{name}_w"] = np.concatenate(traces) if traces else np.zeros(0, np.int16)
        arrays[f"{name}_offsets"] = np.cumsum([0] + [len(x) for x in traces]).astype(np.int64)
        arrays[f"{name}_start_unix"] = np.array([t_s[a] for a, _ in chosen], dtype=np.int64)
        if name == "fridge":
            gaps = [(acts[i + 1][0] - acts[i][1]) * SAMPLE_S for i in range(len(acts) - 1)
                    if 0 < acts[i + 1][0] - acts[i][1] < 3 * 3600 // SAMPLE_S]
            arrays["fridge_off_s"] = np.array(gaps, dtype=np.int32)
        durs = [(b - a) * SAMPLE_S for a, b in chosen]
        meta["appliances"][name] = {"label": cfg["label"], "meter": meter, "found": len(acts), "kept": len(chosen),
                                    "onW": cfg["on_w"], "minOnS": p["min_on_s"], "minOffS": p["min_off_s"],
                                    "medianDurationS": float(np.median(durs)) if durs else 0.0,
                                    "medianPeakW": float(np.median([x.max() for x in traces])) if traces else 0.0}
        print(name, meta["appliances"][name], flush=True)

    local = pd.to_datetime(h["t"], utc=True).tz_convert("Europe/London")
    day_key = local.normalize()
    complete = np.ones(len(h["t"]), dtype=bool)
    for y in truths.values():
        complete &= ~np.isnan(y)
    complete &= ~np.isnan(h["mains"])
    days = []
    for d in pd.unique(day_key):
        idx = np.flatnonzero(day_key == d)
        if len(idx) < 14000 or not complete[idx].all() or h["breaks"][idx[1:]].any():
            continue
        days.append((d, idx))
    step = max(1, len(days) // BASE_DAYS)
    chosen_days = days[::step][:BASE_DAYS]
    base, dates, clipped = [], [], []
    for d, idx in chosen_days:
        resid = h["mains"][idx] - sum(truths[n][idx] for n in truths)
        clipped.append(float(np.mean(resid < 0)))
        tod = (local[idx].hour * 3600 + local[idx].minute * 60 + local[idx].second).to_numpy()
        grid = np.arange(0, 86400, SAMPLE_S)
        base.append(np.interp(grid, tod, np.clip(resid, 0, None)).round().astype(np.int16))
        dates.append(str(d.date()))
    arrays["base_days"] = np.stack(base)
    meta["base"] = {"dates": dates, "fractionClippedNegative": clipped, "candidateDays": len(days),
                    "note": "mains minus the five metered target appliances, local time, 6 s grid",
                    "meanW": [float(b.mean()) for b in base]}
    print("base", meta["base"], flush=True)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(ARTIFACTS / "library.npz", **arrays)
    meta["created"] = datetime.now(UTC).isoformat(timespec="seconds")
    meta["bytes"] = (ARTIFACTS / "library.npz").stat().st_size
    (ARTIFACTS / "library.json").write_text(json.dumps(meta, indent=2))
    print("library bytes", meta["bytes"])

    kettle = truths["kettle"]
    others = sum(truths[n] for n in truths if n != "kettle")
    ka = activations(kettle, segs, APPLIANCES["kettle"]["on_w"], 2, 0)
    for a, b in ka[len(ka) // 3:]:
        mid = (a + b) // 2
        s, e = mid - 900, mid + 900
        win = slice(s, e)
        if s < 0 or e > len(kettle) or h["breaks"][s + 1:e].any():
            continue
        if np.isnan(h["mains"][win]).any() or np.isnan(kettle[win]).any() or np.isnan(others[win]).any():
            continue
        if np.sum(kettle[win] >= 2000) > b - a + 4 or np.nanmax(others[win]) > 1500:
            continue
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(FIXTURE, mains_w=h["mains"][win].astype(np.float32), kettle_w=kettle[win].astype(np.float32),
                            t_unix=t_s[win], house=np.array(HOUSE))
        print("fixture", FIXTURE, "start", datetime.fromtimestamp(int(t_s[s]), UTC), "kettle peak", float(kettle[win].max()))
        break


if __name__ == "__main__":
    main()
