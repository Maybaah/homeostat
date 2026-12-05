import pytest
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine


@pytest.fixture(scope="module")
def client():
    engine = Engine()
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def heating(engine):
    return [o for o in engine.state.outputs.values() if o.kind == "heating"]


def test_applied_plan_drives_thermostats(client):
    e = client.engine
    assert heating(e), "preset has no heating outputs"
    client.post("/engine/energy/plan/apply", json={"eco": 0.7})
    plan_tid = e.service("energy").heating_setpoint(heating(e)[0].room)["traceId"]
    assert plan_tid
    for _ in range(4):
        e.step(1.0)
    followed = 0
    for out in heating(e):
        sp = e.service("energy").heating_setpoint(out.room)
        trace = e.traces.get(out.reason_trace_id) if out.reason_trace_id else None
        if sp is None or trace is None or plan_tid not in (trace.causes or []):
            continue
        followed += 1
        assert out.target == pytest.approx(sp["target"], abs=0.3) or out.target > sp["target"]
    assert followed >= 1


def test_planned_loads_start_at_their_slot_with_plan_cause(client):
    e = client.engine
    plan = e.service("energy").plan()
    moved = [ld for ld in plan.loads if ld.planned_start != ld.baseline_start]
    assert moved, "eco 0.7 plan moved no flexible load"
    svc = e.service("energy")
    slots = {ld.appliance: svc.planned_start(ld.appliance) for ld in moved}
    appliance, slot = min(((k, v) for k, v in slots.items() if v is not None), key=lambda kv: kv[1])
    start_min = slot * 30
    e.clock.seek(f"{(start_min - 3) // 60 % 24:02d}:{(start_min - 3) % 60:02d}")
    e.step(0.1)
    for _ in range(3):
        e.step(30.0)
    plan_tid = e.service("energy").heating_setpoint(heating(e)[0].room)["traceId"]
    started = [t for t in e.traces.recent(500) if t.title.startswith("started ") and plan_tid in (t.causes or [])]
    assert started, f"no planned start traced for {appliance} at minute {start_min}"
