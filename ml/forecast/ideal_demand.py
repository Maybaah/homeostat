"""Download a few IDEAL homes' whole-house electricity and gas and resample to half-hourly kWh.

Only the selected members of household_sensors.zip are read, through HTTP range requests.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import zipfile
from datetime import datetime, timezone

import pandas as pd

from ideal_thermal import RAW, HttpRangeFile, load_meta

HOUSEHOLD_URL = "https://datashare.ed.ac.uk/server/api/core/bitstreams/32316855-78ab-4279-8543-2992b12d322f/content"


def to_halfhour_kwh(raw: bytes, kind: str) -> pd.Series:
    df = pd.read_csv(io.BytesIO(gzip.decompress(raw)), header=None, names=["time", "value"])
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    s = df.dropna().set_index("time")["value"].astype(float).sort_index()
    if kind == "electric":
        w = s.resample("1min").mean()
        kwh = w.resample("30min").mean() * 0.5 / 1000.0
        cover = w.resample("30min").count() / 30.0
        return kwh.where(cover >= 0.8)
    wh = s.resample("30min").sum()
    return wh / 1000.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--homes", type=int, default=2)
    ap.add_argument("--max-mb", type=float, default=900)
    args = ap.parse_args()
    homes, _ = load_meta()
    f = HttpRangeFile(HOUSEHOLD_URL)
    z = zipfile.ZipFile(f)
    by_home: dict[int, dict[str, zipfile.ZipInfo]] = {}
    for info in z.infolist():
        name = info.filename.split("/")[-1]
        if not name.startswith("home"):
            continue
        hid = int(name.split("_")[0][4:])
        if name.endswith("electric-mains_electric-combined.csv.gz"):
            by_home.setdefault(hid, {})["electric"] = info
        elif name.endswith("gas-pulse_gas.csv.gz"):
            by_home.setdefault(hid, {})["gas"] = info
    h = homes.copy()
    h["start"] = pd.to_datetime(h["starttime"], dayfirst=True, errors="coerce")
    h["end"] = pd.to_datetime(h["endtime"], dayfirst=True, errors="coerce")
    h["days"] = (h["end"] - h["start"]).dt.days
    h = h[
        h["hometype"].astype(str).str.contains("house", case=False)
        & h["homeid"].isin([k for k, v in by_home.items() if len(v) == 2])
    ]
    h = h.sort_values("days", ascending=False)
    done = []
    for _, row in h.iterrows():
        if len(done) >= args.homes or f.bytes_read / 1e6 > args.max_mb:
            break
        hid = int(row["homeid"])
        infos = by_home[hid]
        if infos["electric"].file_size > 160e6:
            continue
        out = {}
        for kind, info in infos.items():
            out[kind] = to_halfhour_kwh(z.read(info.filename), kind)
            print(hid, kind, info.filename, f"{info.file_size / 1e6:.0f} MB", f"total read {f.bytes_read / 1e6:.0f} MB")
        df = pd.DataFrame({"electricity_kwh": out["electric"], "gas_kwh": out["gas"]})
        df.index.name = "start"
        path = RAW / f"halfhourly_home{hid}.csv"
        df.to_csv(path)
        done.append(
            {
                "home": hid,
                "hometype": str(row["hometype"]),
                "residents": int(row["residents"]),
                "location": str(row["location"]),
                "buildEra": str(row["build_era"]),
                "from": str(df.index.min()),
                "to": str(df.index.max()),
                "rows": int(len(df)),
                "file": path.name,
            }
        )
    meta = {
        "dataset": "IDEAL Household Energy Dataset (household_sensors.zip)",
        "url": "https://datashare.ed.ac.uk/handle/10283/3647",
        "licence": "CC BY 4.0",
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "bytesRead": f.bytes_read,
        "homes": done,
    }
    (RAW / "halfhourly_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
