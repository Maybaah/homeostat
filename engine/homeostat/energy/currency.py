from __future__ import annotations

import argparse
import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.demo import DEMO_DAY
from .market import MARKET_DIR, USER_AGENT

log = logging.getLogger("homeostat.energy.currency")

NBP = "https://api.nbp.pl/api/exchangerates/rates/a/gbp"
NBP_CACHE = MARKET_DIR / "nbp_gbp.json"
TARIFF_CURRENCY = "GBP"
SUPPORTED = ("PLN", "GBP")
DEFAULT_CURRENCY = "PLN"
FALLBACK_RATE = 5.32
FALLBACK_NOTE = (
    "fixed fallback rate 1 GBP = 5.32 zł (close to the NBP mid of early December 2026), used because the NBP API "
    "was unreachable and no cached fixing exists"
)
NBSP = " "


def parse_nbp(raw: dict) -> tuple[float, str, str]:
    rates = raw.get("rates") or []
    if not rates:
        raise ValueError("NBP response has no rates")
    last = max(rates, key=lambda r: r["effectiveDate"])
    return float(last["mid"]), str(last["effectiveDate"]), str(last.get("no", ""))


def _get(url: str, attempts: int = 3) -> dict | None:
    last: Exception | None = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
            last = e
        log.warning("NBP fetch failed (%s/%s) %s: %s", i + 1, attempts, url, last)
        time.sleep(1.0 * (i + 1))
    raise RuntimeError(f"NBP unreachable after {attempts} attempts: {url}: {last}")


def fetch_nbp(day: str = DEMO_DAY) -> dict:
    url = f"{NBP}/{day}/?format=json"
    raw = _get(url)
    if raw is None:
        start = (date.fromisoformat(day) - timedelta(days=14)).isoformat()
        url = f"{NBP}/{start}/{day}/?format=json"
        raw = _get(url)
        if raw is None:
            raise RuntimeError(f"NBP has no GBP fixing in the 14 days up to {day}")
    return {"day": day, "url": url, "fetchedAt": datetime.now(UTC).isoformat(timespec="seconds"), "raw": raw}


def refresh_nbp(day: str = DEMO_DAY, path: Path = NBP_CACHE) -> dict:
    doc = fetch_nbp(day)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc


@dataclass(frozen=True)
class Rate:
    rate: float
    date: str
    source: dict


def load_rate(day: str = DEMO_DAY, path: Path = NBP_CACHE, fetch: bool = True) -> Rate:
    doc = None
    if path.exists():
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("day") != day:
            doc = None
    kind = "cache"
    if doc is None and fetch:
        try:
            doc = refresh_nbp(day, path)
            kind = "api"
        except Exception as e:
            log.warning("NBP rate unavailable: %s", e)
    if doc is None:
        return Rate(
            FALLBACK_RATE,
            day,
            {"kind": "synthetic", "name": f"Fixed fallback rate {FALLBACK_RATE:.2f}", "note": FALLBACK_NOTE},
        )
    mid, eff, no = parse_nbp(doc["raw"])
    note = f"table {no}, fetched {doc.get('fetchedAt')}" + ("" if eff == day else f"; no fixing on {day}")
    return Rate(mid, eff, {"kind": kind, "name": f"NBP table A, GBP mid rate {eff}", "note": note})


def resolve_code(code: str | None) -> str:
    c = (code or os.environ.get("HOMEOSTAT_CURRENCY") or DEFAULT_CURRENCY).strip().upper()
    return c if c in SUPPORTED else DEFAULT_CURRENCY


@dataclass(frozen=True)
class Currency:
    code: str
    rate: float
    rate_date: str
    source: dict

    @classmethod
    def of(cls, code: str, rate: Rate) -> Currency:
        if code == TARIFF_CURRENCY:
            return cls(code, 1.0, rate.date, {"kind": "synthetic", "name": "Tariff currency, no conversion"})
        return cls(code, rate.rate, rate.date, rate.source)

    @property
    def symbol(self) -> str:
        return "zł" if self.code == "PLN" else "£"

    @property
    def minor(self) -> str:
        return "gr" if self.code == "PLN" else "p"

    @property
    def unit_price(self) -> str:
        return "zł/kWh" if self.code == "PLN" else "p/kWh"

    def money(self, gbp: float, nd: int = 3) -> float:
        return round(gbp * self.rate, nd)

    def unit(self, pence: float, nd: int = 4) -> float:
        return round(pence / 100 * self.rate, nd)

    def fmt(self, amount: float, signed: bool = False) -> str:
        sign = ("-" if amount < 0 else "+") if signed else ("-" if amount < 0 else "")
        if self.code == "PLN":
            return f"{sign}{abs(amount):.2f}".replace(".", ",") + f"{NBSP}zł"
        return f"{sign}£{abs(amount):.2f}"

    def fmt_unit(self, pence: float) -> str:
        if self.code == "PLN":
            return f"{pence / 100 * self.rate:.2f}".replace(".", ",") + f"{NBSP}zł/kWh"
        return f"{pence:.1f}p/kWh"

    def wire(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "symbol": self.symbol,
            "minor": self.minor,
            "unitPrice": self.unit_price,
            "rate": self.rate,
            "rateDate": self.rate_date,
            "base": TARIFF_CURRENCY,
            "source": self.source,
        }


GBP = Currency(TARIFF_CURRENCY, 1.0, DEMO_DAY, {"kind": "synthetic", "name": "Tariff currency, no conversion"})


def convert_flows(graph: dict, cur: Currency) -> dict:
    rates = graph.get("rates")
    if rates:
        rates["costPerH"] = cur.money(rates["costGbpPerH"], 4)
        rates["price"] = cur.unit(rates["priceP"])
    for a in graph.get("attribution") or []:
        a["costPerH"] = cur.money(a["costGbpPerH"], 4)
    graph["currency"] = cur.wire()
    return graph


def main() -> None:
    ap = argparse.ArgumentParser(description="Fetch and cache the NBP GBP mid rate for the demo day")
    ap.add_argument("--day", default=DEMO_DAY)
    a = ap.parse_args()
    doc = refresh_nbp(a.day)
    mid, eff, no = parse_nbp(doc["raw"])
    print(f"NBP {no} {eff}: 1 GBP = {mid} PLN -> {NBP_CACHE}")


if __name__ == "__main__":
    main()
