import pytest
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.energy.flows import balance


@pytest.fixture(scope="module")
def client():
    engine = Engine()
    app = create_app(engine)
    with TestClient(app) as c:
        c.engine = engine
        yield c


def test_energy_plugin_is_real(client):
    plugins = {p["area"]: p for p in client.get("/engine/health").json()["plugins"]}
    assert plugins["energy"]["kind"] == "real", plugins["energy"]
    mods = {m["id"]: m for m in client.get("/engine/modules").json()["modules"]}
    for mid in ("energy.forecast", "energy.optimizer", "energy.thermal", "energy.market", "energy.flows"):
        assert mid in mods
    assert mods["energy.forecast"]["card"]["metrics"]


def test_market_route(client):
    m = client.get("/engine/energy/market").json()
    assert len(m["slots"]) == 48
    assert m["priceSource"]["kind"] == "cache"
    assert {s["label"] for s in m["forecasts"]} >= {"Household demand"}


def test_plan_route_and_apply(client):
    p = client.get("/engine/energy/plan", params={"eco": 0.3}).json()["plan"]
    assert p["solver"]["status"] == "optimal"
    assert len(p["slots"]) == 48 and p["loads"]
    hp = client.get("/engine/energy/plan", params={"eco": 0.3, "heat": "heat-pump"}).json()["plan"]
    assert hp["heatSource"] == "heat-pump"
    a = client.post("/engine/energy/plan/apply", json={"eco": 0.7}).json()["plan"]
    assert a["applied"] is True
    traces = client.get("/engine/trace", params={"limit": 200}).json()["events"]
    assert any(t["stage"] == "plan" and t["module"] == "energy.optimizer" for t in traces)
    assert client.engine.service("energy").plan() is not None


def test_flows_route_conserves(client):
    for _ in range(3):
        client.engine.step(30.0)
    g = client.get("/engine/energy/flows").json()
    assert g["rates"]["costGbpPerH"] >= 0
    b = balance(g)
    for c, v in b.items():
        if c != "converters":
            assert v["sources"] == pytest.approx(v["sinks"], rel=1e-6, abs=1e-6)
