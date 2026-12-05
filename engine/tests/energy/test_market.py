from datetime import UTC, datetime

import numpy as np

from homeostat.energy.market import SLOTS, load_market, parse_agile, parse_carbon


def test_cached_market_covers_demo_day():
    m = load_market()
    d = m.day()
    assert m.product.startswith("AGILE-")
    assert m.price_source.kind == "cache"
    assert m.days >= 29
    for key in ("price", "carbon", "carbonNational", "outdoor"):
        assert d[key].shape == (SLOTS,)
        assert np.isfinite(d[key]).all()
    assert -20 < d["price"].min() < d["price"].max() < 200
    assert 0 < d["carbon"].min() < d["carbon"].max() < 700
    assert -20 < d["outdoor"].min() < d["outdoor"].max() < 35
    assert 1 < m.gas_p < 30
    times = m.slot_times()
    assert all((b - a).total_seconds() == 1800 for a, b in zip(times, times[1:], strict=False))


def test_parsers_place_records_by_timestamp():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    raw = {
        "results": [
            {"valid_from": "2026-01-01T00:30:00Z", "value_inc_vat": 12.5},
            {"valid_from": "2026-01-01T00:00:00Z", "value_inc_vat": 10.0},
            {"valid_from": "2025-12-31T23:30:00Z", "value_inc_vat": 99.0},
        ]
    }
    p = parse_agile(raw, start, 3)
    assert p[0] == 10.0 and p[1] == 12.5 and np.isnan(p[2])
    craw = {
        "data": [
            {"from": "2026-01-01T00:00Z", "intensity": {"forecast": 200, "actual": 210}},
            {"from": "2026-01-01T00:30Z", "intensity": {"forecast": 190, "actual": None}},
        ]
    }
    assert list(parse_carbon(craw, start, 2)) == [210, 190]
    assert list(parse_carbon(craw, start, 2, prefer_actual=False)) == [200, 190]
