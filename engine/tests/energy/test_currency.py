import json

import pytest
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.energy.currency import FALLBACK_RATE, GBP, NBP_CACHE, Currency, Rate, load_rate, parse_nbp

RAW = {
    "table": "A",
    "code": "GBP",
    "rates": [
        {"no": "234/A/NBP/2026", "effectiveDate": "2026-12-02", "mid": 5.30},
        {"no": "235/A/NBP/2026", "effectiveDate": "2026-12-03", "mid": 5.31},
    ],
}


def test_parse_nbp_takes_last_fixing():
    assert parse_nbp(RAW) == (5.31, "2026-12-03", "235/A/NBP/2026")
    with pytest.raises(ValueError):
        parse_nbp({"rates": []})


def test_cached_rate_is_real_and_offline():
    doc = json.loads(NBP_CACHE.read_text(encoding="utf-8"))
    r = load_rate(doc["day"], fetch=False)
    assert r.source["kind"] == "cache"
    assert r.source["name"].startswith("NBP table A, GBP mid rate ")
    assert 3 < r.rate < 8


def test_cache_for_a_day_without_fixing(tmp_path):
    p = tmp_path / "nbp.json"
    p.write_text(json.dumps({"day": "2026-12-04", "fetchedAt": "x", "raw": RAW}), encoding="utf-8")
    r = load_rate("2026-12-04", p, fetch=False)
    assert (r.rate, r.date) == (5.31, "2026-12-03")
    assert "no fixing on 2026-12-04" in r.source["note"]


def test_fallback_is_labelled(tmp_path):
    r = load_rate("2026-12-04", tmp_path / "missing.json", fetch=False)
    assert r.rate == FALLBACK_RATE and r.source["kind"] == "synthetic" and "fallback" in r.source["name"].lower()


def test_polish_formatting():
    pln = Currency.of("PLN", Rate(5.0, "2026-12-04", {"kind": "cache", "name": "t"}))
    assert pln.fmt(2.95) == "2,95 zł"
    assert pln.fmt(-0.634, signed=True) == "-0,63 zł"
    assert pln.fmt_unit(31.4) == "1,57 zł/kWh"
    assert GBP.fmt(-0.63, signed=True) == "-£0.63" and GBP.fmt_unit(8.2) == "8.2p/kWh"


@pytest.fixture(scope="module")
def client():
    engine = Engine()
    with TestClient(create_app(engine)) as c:
        yield c


def test_settings_route_and_boundary_conversion(client):
    s = client.get("/engine/energy/settings").json()
    assert s["currency"]["code"] == "PLN" and set(s["available"]) == {"PLN", "GBP"}
    rate = s["currency"]["rate"]
    pln = client.get("/engine/energy/plan", params={"eco": 0.3}).json()["plan"]
    assert pln["currency"]["code"] == "PLN" and "zł" in pln["headline"] and "£" not in pln["headline"]
    assert all("p/kWh" not in ld["reason"] for ld in pln["loads"])
    m = client.get("/engine/energy/market").json()
    assert m["currency"]["code"] == "PLN"
    assert m["slots"][0]["price"] == pytest.approx(m["slots"][0]["priceP"] / 100 * rate, abs=1e-3)
    f = client.get("/engine/energy/flows").json()
    assert f["currency"]["code"] == "PLN"
    assert f["rates"]["costPerH"] == pytest.approx(f["rates"]["costGbpPerH"] * rate, abs=1e-3)

    assert client.post("/engine/energy/settings", json={"currency": "GBP"}).json()["currency"]["rate"] == 1.0
    gbp = client.get("/engine/energy/plan", params={"eco": 0.3}).json()["plan"]
    assert gbp["currency"]["code"] == "GBP" and "£" in gbp["headline"]
    assert [ld["plannedStart"] for ld in gbp["loads"]] == [ld["plannedStart"] for ld in pln["loads"]]
    assert [x["plannedKw"] for x in gbp["slots"]] == [x["plannedKw"] for x in pln["slots"]]
    for k in ("cost", "baselineCost", "plannedCost"):
        assert pln["savings"][k] == pytest.approx(gbp["savings"][k] * rate, abs=rate * 5e-4 + 1e-3)
    assert gbp["savings"]["plannedCost"] == pytest.approx(gbp["savings"]["plannedCostGbp"], abs=1e-3)

    assert client.post("/engine/energy/settings", json={"currency": "EUR"}).status_code == 422
    client.post("/engine/energy/settings", json={"currency": "PLN"})
    assert client.get("/engine/energy/settings").json()["currency"]["code"] == "PLN"
