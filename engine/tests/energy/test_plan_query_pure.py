import json

from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine

HP_NODES = {"conv:heat_pump", "ambient"}


def test_heat_pump_plan_query_does_not_leak_into_live_flows():
    engine = Engine()
    with TestClient(create_app(engine)) as client:
        assert engine.service("energy").plan() is None
        seen: list[tuple[str, dict]] = []
        engine.hub.listeners.append(lambda mtype, text: seen.append((mtype, json.loads(text))))

        client.get("/engine/energy/plan", params={"eco": 0.5, "heat": "gas-boiler"})
        hp = client.get("/engine/energy/plan", params={"eco": 0.5, "heat": "heat-pump"}).json()["plan"]
        assert hp["heatSource"] == "heat-pump"

        for _ in range(5):
            engine.step(30.0)
            engine.fire_periodic()

        flows = [m["graph"] for t, m in seen if t == "flows"]
        assert len(flows) >= 5
        for g in flows:
            ids = {n["id"] for n in g["nodes"]}
            assert not ids & HP_NODES, ids
        plans = [m["plan"] for t, m in seen if t == "plan"]
        assert all(p["heatSource"] == "gas-boiler" for p in plans)
        assert json.loads(engine.hub.last["plan"])["plan"]["heatSource"] == "gas-boiler"
        assert engine.service("energy").plan() is None
        g = client.get("/engine/energy/flows").json()
        assert not {n["id"] for n in g["nodes"]} & HP_NODES
