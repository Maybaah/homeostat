from __future__ import annotations

import argparse
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger("homeostat.energy.market")

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "energy"
MARKET_DIR = ARTIFACTS / "market"

DEMO_DAY = "2026-12-04"
CONTEXT_DAYS = 28
REGION = "C"
CARBON_REGION_ID = 13
CARBON_REGION_NAME = "London"
LAT, LON = 51.51, -0.13
SLOTS = 48
GAS_PRODUCT = "VAR-22-11-01"
GAS_CARBON_G_PER_KWH = 182.9
GAS_CARBON_REF = "UK Government GHG Conversion Factors 2024, natural gas, gross CV: 0.18290 kgCO2e/kWh"

OCTOPUS = "https://api.octopus.energy/v1"
CARBON = "https://api.carbonintensity.org.uk"
METEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
METEO_FORECAST = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "homeostat-demo/0.1"


def _get_json(url: str, attempts: int = 3) -> Any:
    last: Exception | None = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
            last = e
            log.warning("fetch failed (%s/%s) %s: %s", i + 1, attempts, url, e)
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"unreachable after {attempts} attempts: {url}: {last}")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _day_bounds(day: str) -> tuple[datetime, datetime]:
    d0 = datetime.fromisoformat(day).replace(tzinfo=UTC)
    return d0, d0 + timedelta(days=1)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def current_agile_product() -> str:
    data = _get_json(f"{OCTOPUS}/products/?page_size=200")
    codes = [
        p
        for p in data["results"]
        if p["code"].startswith("AGILE-") and p.get("direction") == "IMPORT" and "OUTGOING" not in p["code"]
    ]
    if not codes:
        raise RuntimeError("no current Agile import product listed")
    codes.sort(key=lambda p: p["available_from"] or "")
    return codes[-1]["code"]


def fetch_agile(start: datetime, end: datetime, region: str = REGION) -> dict:
    product = current_agile_product()
    tariff = f"E-1R-{product}-{region}"
    query = f"period_from={_iso(start)}&period_to={_iso(end)}&page_size=1500"
    url = f"{OCTOPUS}/products/{product}/electricity-tariffs/{tariff}/standard-unit-rates/?{query}"
    results: list[dict] = []
    urls = []
    next_url: str | None = url
    while next_url:
        urls.append(next_url)
        page = _get_json(next_url)
        results.extend(page["results"])
        next_url = page.get("next")
    return {
        "fetchedAt": _now(),
        "product": product,
        "tariff": tariff,
        "region": region,
        "urls": urls,
        "periodFrom": _iso(start),
        "periodTo": _iso(end),
        "results": results,
    }


def fetch_gas(day: datetime, region: str = REGION, product: str = GAS_PRODUCT) -> dict:
    tariff = f"G-1R-{product}-{region}"
    nxt = day + timedelta(days=1)
    query = f"period_from={_iso(day)}&period_to={_iso(nxt)}"
    url = f"{OCTOPUS}/products/{product}/gas-tariffs/{tariff}/standard-unit-rates/?{query}"
    data = _get_json(url)
    return {
        "fetchedAt": _now(),
        "product": product,
        "tariff": tariff,
        "region": region,
        "url": url,
        "results": data["results"],
    }


def _chunks(start: datetime, end: datetime, days: int = 7):
    cur = start
    while cur < end:
        nxt = min(cur + timedelta(days=days), end)
        yield cur, nxt
        cur = nxt


def fetch_carbon_national(start: datetime, end: datetime) -> dict:
    data, urls = [], []
    for a, b in _chunks(start, end):
        url = f"{CARBON}/intensity/{_iso(a)}/{_iso(b)}"
        urls.append(url)
        data.extend(_get_json(url)["data"])
    return {"fetchedAt": _now(), "urls": urls, "periodFrom": _iso(start), "periodTo": _iso(end), "data": data}


def fetch_carbon_regional(start: datetime, end: datetime, region_id: int = CARBON_REGION_ID) -> dict:
    data, urls, meta = [], [], {}
    for a, b in _chunks(start, end):
        url = f"{CARBON}/regional/intensity/{_iso(a)}/{_iso(b)}/regionid/{region_id}"
        urls.append(url)
        d = _get_json(url)["data"]
        meta = {k: d[k] for k in ("regionid", "dnoregion", "shortname") if k in d}
        data.extend(d["data"])
    return {"fetchedAt": _now(), "urls": urls, "periodFrom": _iso(start), "periodTo": _iso(end), **meta, "data": data}


def fetch_weather(start_day: str, end_day: str) -> dict:
    hourly = "hourly=temperature_2m,shortwave_radiation&timezone=UTC"
    params = f"latitude={LAT}&longitude={LON}&start_date={start_day}&end_date={end_day}&{hourly}"
    url = f"{METEO_ARCHIVE}?{params}"
    d = _get_json(url)
    temps = d.get("hourly", {}).get("temperature_2m", [])
    if not temps or any(v is None for v in temps[-24:]):
        url = f"{METEO_FORECAST}?{params}"
        d = _get_json(url)
    return {"fetchedAt": _now(), "url": url, "latitude": LAT, "longitude": LON, "response": d}


def refresh(day: str = DEMO_DAY, context_days: int = CONTEXT_DAYS, region: str = REGION) -> dict[str, str]:
    MARKET_DIR.mkdir(parents=True, exist_ok=True)
    d0, d1 = _day_bounds(day)
    start = d0 - timedelta(days=context_days)
    status: dict[str, str] = {}
    jobs = {
        "agile.json": lambda: fetch_agile(start, d1, region),
        "carbon_national.json": lambda: fetch_carbon_national(start, d1),
        "carbon_regional.json": lambda: fetch_carbon_regional(start, d1),
        "weather.json": lambda: fetch_weather(start.strftime("%Y-%m-%d"), day),
        "gas.json": lambda: fetch_gas(d0, region),
    }
    for name, job in jobs.items():
        try:
            payload = job()
            payload["demoDay"] = day
            (MARKET_DIR / name).write_text(json.dumps(payload, separators=(",", ":")))
            status[name] = "fetched"
        except Exception as e:
            log.error("refresh %s failed: %s", name, e)
            status[name] = f"failed: {e}"
    meta = {"demoDay": day, "contextDays": context_days, "region": region, "refreshedAt": _now(), "status": status}
    (MARKET_DIR / "meta.json").write_text(json.dumps(meta, indent=1))
    return status


@dataclass
class Source:
    kind: str
    name: str
    note: str | None = None

    def to_json(self) -> dict:
        d = {"kind": self.kind, "name": self.name}
        if self.note:
            d["note"] = self.note
        return d


@dataclass
class MarketData:
    demo_day: str
    region: str
    product: str
    start: datetime
    price_p: np.ndarray
    carbon_g: np.ndarray
    carbon_national_g: np.ndarray
    outdoor_c: np.ndarray
    price_source: Source
    carbon_source: Source
    weather_source: Source
    gas_p: float = 8.15
    gas_source: Source = field(default_factory=lambda: Source("synthetic", "Gas unit rate placeholder"))
    fetched_at: dict[str, str] = field(default_factory=dict)

    @property
    def days(self) -> int:
        return len(self.price_p) // SLOTS

    def slot_times(self) -> list[datetime]:
        return [self.start + timedelta(minutes=30 * i) for i in range(len(self.price_p))]

    def day_index(self, day: str | None = None) -> slice:
        d = datetime.fromisoformat(day or self.demo_day).replace(tzinfo=UTC)
        i = int((d - self.start).total_seconds() // 1800)
        return slice(i, i + SLOTS)

    def day(self, day: str | None = None) -> dict[str, np.ndarray]:
        s = self.day_index(day)
        return {
            "price": self.price_p[s],
            "carbon": self.carbon_g[s],
            "carbonNational": self.carbon_national_g[s],
            "outdoor": self.outdoor_c[s],
        }


def _series(records: list[tuple[str, float | None]], start: datetime, n: int) -> np.ndarray:
    out = np.full(n, np.nan)
    for t, v in records:
        if v is None:
            continue
        ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
        i = int((ts - start).total_seconds() // 1800)
        if 0 <= i < n:
            out[i] = float(v)
    return out


def _fill(a: np.ndarray) -> tuple[np.ndarray, int]:
    missing = int(np.isnan(a).sum())
    if missing and missing < len(a):
        idx = np.arange(len(a))
        good = ~np.isnan(a)
        a = a.copy()
        a[~good] = np.interp(idx[~good], idx[good], a[good])
    return a, missing


def parse_agile(raw: dict, start: datetime, n: int) -> np.ndarray:
    return _series([(r["valid_from"], r["value_inc_vat"]) for r in raw["results"]], start, n)


def parse_carbon(raw: dict, start: datetime, n: int, prefer_actual: bool = True) -> np.ndarray:
    recs = []
    for r in raw["data"]:
        inten = r["intensity"]
        v = inten.get("actual") if prefer_actual else None
        if v is None:
            v = inten.get("forecast")
        recs.append((r["from"], v))
    return _series(recs, start, n)


def parse_weather(raw: dict, start: datetime, n: int) -> np.ndarray:
    h = raw["response"]["hourly"]
    times = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in h["time"]]
    vals = np.array([np.nan if v is None else v for v in h["temperature_2m"]], dtype=float)
    hours = np.array([(t - start).total_seconds() / 3600 for t in times])
    slot_h = np.arange(n) * 0.5 + 0.25
    good = ~np.isnan(vals)
    return np.interp(slot_h, hours[good], vals[good])


def load_market(path: Path = MARKET_DIR) -> MarketData:
    meta_path = path / "meta.json"
    if not meta_path.exists():
        return representative_market()
    meta = json.loads(meta_path.read_text())
    day = meta["demoDay"]
    d0, d1 = _day_bounds(day)
    start = d0 - timedelta(days=meta["contextDays"])
    n = int((d1 - start).total_seconds() // 1800)
    agile = json.loads((path / "agile.json").read_text())
    nat = json.loads((path / "carbon_national.json").read_text())
    reg = json.loads((path / "carbon_regional.json").read_text())
    wx = json.loads((path / "weather.json").read_text())
    price, miss_p = _fill(parse_agile(agile, start, n))
    carbon, miss_c = _fill(parse_carbon(reg, start, n, prefer_actual=False))
    carbon_nat, _ = _fill(parse_carbon(nat, start, n))
    outdoor = parse_weather(wx, start, n)
    gas_p, gas_source = 8.15, Source("synthetic", "Gas unit rate placeholder", "gas.json missing")
    gas_path = path / "gas.json"
    if gas_path.exists():
        gas = json.loads(gas_path.read_text())
        dd = [r for r in gas["results"] if r.get("payment_method") in ("DIRECT_DEBIT", None)] or gas["results"]
        gas_p = float(dd[0]["value_inc_vat"])
        gas_source = Source(
            "cache",
            f"Octopus {gas['tariff']} gas unit rate inc. VAT (direct debit)",
            f"api.octopus.energy, fetched {gas['fetchedAt']}",
        )
    return MarketData(
        demo_day=day,
        region=f"{agile['region']} ({CARBON_REGION_NAME})",
        product=agile["product"],
        start=start,
        price_p=price,
        carbon_g=carbon,
        carbon_national_g=carbon_nat,
        outdoor_c=outdoor,
        price_source=Source(
            "cache",
            f"Octopus Agile {agile['tariff']} unit rates inc. VAT",
            f"api.octopus.energy, fetched {agile['fetchedAt']}"
            + (f", {miss_p} missing slots interpolated" if miss_p else ""),
        ),
        carbon_source=Source(
            "cache",
            f"Carbon Intensity API, {reg.get('shortname', CARBON_REGION_NAME)} regional (forecast series)",
            f"api.carbonintensity.org.uk, fetched {reg['fetchedAt']}"
            + (f", {miss_c} missing slots interpolated" if miss_c else ""),
        ),
        weather_source=Source("cache", "Open-Meteo archive 2 m air temperature, London", f"fetched {wx['fetchedAt']}"),
        gas_p=gas_p,
        gas_source=gas_source,
        fetched_at={
            "agile": agile["fetchedAt"],
            "carbonNational": nat["fetchedAt"],
            "carbonRegional": reg["fetchedAt"],
            "weather": wx["fetchedAt"],
        },
    )


def representative_market(day: str = DEMO_DAY) -> MarketData:
    d0, _ = _day_bounds(day)
    h = np.arange(SLOTS) / 2
    price = 15 + 6 * np.cos((h - 3) / 24 * 2 * np.pi) * -1 + np.where((h >= 16) & (h < 19), 18, 0)
    carbon = 180 + 40 * np.sin((h - 9) / 24 * 2 * np.pi)
    outdoor = 6 + 3 * np.sin((h - 9) / 24 * 2 * np.pi)
    note = "API unreachable and no cache; shape only, not market data"
    return MarketData(
        day,
        f"{REGION}",
        "representative",
        d0,
        price,
        carbon,
        carbon.copy(),
        outdoor,
        Source("synthetic", "Representative Agile-shaped profile", note),
        Source("synthetic", "Representative carbon profile", note),
        Source("synthetic", "Representative winter temperature", note),
    )


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m homeostat.energy.market")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh")
    r.add_argument("--day", default=DEMO_DAY)
    r.add_argument("--context-days", type=int, default=CONTEXT_DAYS)
    r.add_argument("--region", default=REGION)
    sub.add_parser("show")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.cmd == "refresh":
        print(json.dumps(refresh(args.day, args.context_days, args.region), indent=1))
    m = load_market()
    d = m.day()
    print(

            f"{m.demo_day} {m.product} {m.region}: price {d['price'].min():.2f}-{d['price'].max():.2f} p/kWh, carbon "
            f"{d['carbon'].min():.0f}-{d['carbon'].max():.0f} g/kWh, outdoor "
            f"{d['outdoor'].min():.1f}-{d['outdoor'].max():.1f} C, {m.days} days"

    )


if __name__ == "__main__":
    main()
