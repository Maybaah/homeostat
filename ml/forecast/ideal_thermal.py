"""Ground the per-room RC time constants on IDEAL room temperature data.

Reads only the needed members of the 10 GB room_and_appliance_sensors.zip through
HTTP range requests, then fits a free-cooling time constant per room from nights
when the radiator probe says the heating is off.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "ideal"
OUT = ROOT / "engine" / "artifacts" / "energy" / "ideal_rc.json"
ROOMS_URL = "https://datashare.ed.ac.uk/server/api/core/bitstreams/b6e8483c-e5a8-4867-ba5a-1bcf0b4e96e2/content"
META_URL = "https://datashare.ed.ac.uk/server/api/core/bitstreams/1d0a6b9d-cc42-40a7-9f7b-43f28dd44bc5/content"
DATASET_URL = "https://datashare.ed.ac.uk/handle/10283/3647"
LOCATIONS = {
    "Edinburgh": (55.95, -3.19),
    "WestLothian": (55.90, -3.52),
    "EastLothian": (55.95, -2.78),
    "Midlothian": (55.88, -3.10),
    "Fife": (56.20, -3.15),
}
NAME_RE = re.compile(r"home(\d+)_([a-z]+)(\d+)_sensor(c?\d+)_([a-z]+)_?([a-z0-9_-]*)\.csv\.gz$")


class HttpRangeFile(io.RawIOBase):
    def __init__(self, url: str):
        self.url = url
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=60) as r:
            self.size = int(r.headers["Content-Length"])
        self.pos = 0
        self.bytes_read = 0

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self.pos = offset
        elif whence == 1:
            self.pos += offset
        else:
            self.pos = self.size + offset
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.size - self.pos
        if n == 0 or self.pos >= self.size:
            return b""
        end = min(self.pos + n, self.size) - 1
        for attempt in range(3):
            try:
                req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
        self.pos += len(data)
        self.bytes_read += len(data)
        return data

    def readinto(self, b) -> int:
        data = self.read(len(b))
        b[: len(data)] = data
        return len(data)


def load_meta() -> tuple[pd.DataFrame, pd.DataFrame]:
    path = RAW / "metadata_and_surveys.zip"
    if not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(META_URL, path)
    z = zipfile.ZipFile(path)
    homes = pd.read_csv(z.open("metadata/home.csv"), encoding="utf-8-sig")
    rooms = pd.read_csv(z.open("metadata/room.csv"), encoding="utf-8-sig")
    return homes, rooms


def outdoor_hourly(location: str, start: str, end: str) -> pd.Series:
    lat, lon = LOCATIONS.get(location, LOCATIONS["Edinburgh"])
    cache = RAW / f"openmeteo_{location}_{start}_{end}.json"
    if not cache.exists():
        url = (
            "https://archive-api.open-meteo.com/v1/archive?"
            f"latitude={lat}&longitude={lon}&start_date={start}&end_date={end}&hourly=temperature_2m&timezone=UTC"
        )
        with urllib.request.urlopen(url, timeout=60) as r:
            cache.write_bytes(r.read())
    d = json.loads(cache.read_text())
    idx = pd.to_datetime(d["hourly"]["time"], utc=True)
    return pd.Series(d["hourly"]["temperature_2m"], index=idx, dtype=float)


def read_member(z: zipfile.ZipFile, name: str) -> pd.DataFrame:
    raw = z.read(name)
    df = pd.read_csv(io.BytesIO(gzip.decompress(raw)), header=None, names=["time", "value"])
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    s = df.dropna().set_index("time")["value"].astype(float)
    return s / 10.0 if s.median() > 60 else s


def fit_tau(room_c: pd.Series, probe_c: pd.Series | None, out_c: pd.Series) -> dict | None:
    h = room_c.resample("1h").mean()
    df = pd.DataFrame({"t": h})
    df["out"] = out_c.reindex(df.index).interpolate(limit=3)
    if probe_c is not None:
        df["probe"] = probe_c.resample("1h").mean().reindex(df.index)
        off = (df["probe"] - df["t"]) < 1.5
        off &= (df["probe"].shift(-1) - df["t"].shift(-1)) < 1.5
    else:
        hours = df.index.hour
        off = pd.Series((hours >= 0) & (hours < 5), index=df.index)
    df["dT"] = df["t"].shift(-1) - df["t"]
    df["drive"] = df["out"] - df["t"]
    sel = df[off & df["dT"].notna() & df["drive"].notna() & (df["drive"] < -3)]
    sel = sel[sel["dT"] <= 0.05]
    if len(sel) < 48:
        return None
    x = sel["drive"].to_numpy()
    y = sel["dT"].to_numpy()
    k = float(np.sum(x * y) / np.sum(x * x))
    if k <= 0:
        return None
    resid = y - k * x
    return {
        "tauH": 1.0 / k,
        "k": k,
        "n": int(len(sel)),
        "rmseKPerH": float(np.sqrt(np.mean(resid**2))),
        "usedProbe": probe_c is not None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--homes", type=int, default=8)
    ap.add_argument("--max-mb", type=float, default=1500)
    ap.add_argument("--max-min", type=float, default=18)
    args = ap.parse_args()
    t0 = time.time()
    homes, rooms = load_meta()
    f = HttpRangeFile(ROOMS_URL)
    z = zipfile.ZipFile(f)
    members = {}
    for info in z.infolist():
        m = NAME_RE.search(info.filename)
        if m:
            members.setdefault(int(m.group(1)), []).append((info, m.groups()))
    print(f"listed {len(z.infolist())} members, read {f.bytes_read / 1e6:.1f} MB")
    houses = homes[homes["hometype"].astype(str).str.contains("house", case=False)]
    candidates = [
        h
        for h in houses["homeid"].tolist()
        if h in members and any(g[4] == "tempprobe" and g[5] == "radiator-input" for _, g in members[h])
    ]
    results = []
    used_homes = []
    for hid in candidates:
        if len(used_homes) >= args.homes or f.bytes_read / 1e6 > args.max_mb or (time.time() - t0) / 60 > args.max_min:
            break
        entries = members[hid]
        probe_rooms = {g[2] for _, g in entries if g[4] == "tempprobe" and g[5] == "radiator-input"}
        temps = {g[2]: (i, g) for i, g in entries if g[4] == "room" and g[5] == "temperature" and g[2] in probe_rooms}
        probes = {}
        for i, g in entries:
            if g[4] == "tempprobe" and g[5] == "radiator-input":
                probes.setdefault(g[2], []).append((i, g))
        if not temps:
            continue
        hrow = homes[homes["homeid"] == hid].iloc[0]
        home_out = None
        got_any = False
        for roomid, (info, g) in temps.items():
            if info.file_size > 40e6:
                continue
            try:
                room_c = read_member(z, info.filename)
            except Exception as e:
                print("skip", info.filename, e)
                continue
            probe_c = None
            for pinfo, pg in probes.get(roomid, []):
                if pinfo.file_size < 40e6:
                    try:
                        probe_c = read_member(z, pinfo.filename)
                        break
                    except Exception:
                        pass
            if home_out is None:
                start = room_c.index.min().strftime("%Y-%m-%d")
                end = room_c.index.max().strftime("%Y-%m-%d")
                home_out = outdoor_hourly(str(hrow["location"]), start, end)
            fit = fit_tau(room_c, probe_c, home_out)
            meta = rooms[rooms["roomid"] == int(roomid)]
            area = float(meta["floorarea"].iloc[0]) / 10.0 if len(meta) else None
            if fit:
                got_any = True
                results.append(
                    {
                        "home": int(hid),
                        "hometype": str(hrow["hometype"]),
                        "buildEra": str(hrow["build_era"]),
                        "room": g[1],
                        "roomId": int(roomid),
                        "floorAreaM2": area,
                        **fit,
                    }
                )
                print(
                    hid,
                    g[1],
                    f"tau={fit['tauH']:.1f}h n={fit['n']} probe={fit['usedProbe']}  MB={f.bytes_read / 1e6:.0f}",
                )
        if got_any:
            used_homes.append(int(hid))
    by_type = {}
    for r in results:
        by_type.setdefault(r["room"], []).append(r["tauH"])
    summary = {
        k: {
            "medianTauH": float(np.median(v)),
            "p25": float(np.percentile(v, 25)),
            "p75": float(np.percentile(v, 75)),
            "n": len(v),
        }
        for k, v in by_type.items()
    }
    all_tau = [r["tauH"] for r in results]
    out = {
        "dataset": "IDEAL Household Energy Dataset (Pullinger et al. 2021, University of Edinburgh DataShare)",
        "url": DATASET_URL,
        "licence": "CC BY 4.0",
        "method": "free-cooling fit dT/dt = (Tout - T)/tau on hourly room temperature when the room's radiator probe is within 1.5 K of room temperature (or 00-05 h when no probe), outdoor temperature from Open-Meteo ERA5 archive at the home's weather centre",
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "bytesRead": f.bytes_read,
        "elapsedMin": (time.time() - t0) / 60,
        "homes": used_homes,
        "rooms": results,
        "byRoomType": summary,
        "overall": {"medianTauH": float(np.median(all_tau)), "n": len(all_tau)} if all_tau else None,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print(
        json.dumps(out["byRoomType"], indent=1),
        out["overall"],
        f"{out['elapsedMin']:.1f} min, {f.bytes_read / 1e6:.0f} MB",
    )


if __name__ == "__main__":
    main()
