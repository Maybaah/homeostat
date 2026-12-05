import math

from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.models.presence import PresenceBelief

AREAS = ["twin", "home", "presence"]


def make_engine() -> Engine:
    e = Engine(seed=418, start="07:00", speed=10)
    e.load_plugins(areas=AREAS)
    assert any(p.area == "presence" and p.kind == "real" and p.error is None for p in e.plugins)
    return e


def test_plugin_publishes_valid_beliefs():
    e = make_engine()
    seen: list[list[PresenceBelief]] = []
    e.bus.on("presence.updated", seen.append)
    for _ in range(40):
        e.step(0.5)
    assert seen and len(seen[-1]) == len(e.state.people)
    states = set(e.state.rooms) | {"away"}
    for b in e.state.beliefs.values():
        assert b.room in states
        assert math.isclose(sum(b.probs.values()), 1.0, abs_tol=1e-2)
        assert set(b.probs) == states
        assert {"ble", "thermal", "motion"} <= set(b.per_method)
        for mp in b.per_method.values():
            assert math.isclose(sum(mp.probs.values()), 1.0, abs_tol=1e-2)
        assert b.truth_room is not None
        if b.heading_to is not None:
            assert b.heading_to.room in states and 0 <= b.heading_to.prob <= 1 and b.heading_to.eta_s >= 0
        PresenceBelief.model_validate(b.wire())
    tick = e.state.tick().model_dump(mode="json", by_alias=True)
    assert len(tick["beliefs"]) == len(e.state.people)
    assert e.modules.get("presence.fusion") is not None


def test_routes_toggle_methods_and_bare_preset():
    e = make_engine()
    with TestClient(create_app(e, load_plugins=False)) as c:
        for _ in range(10):
            e.step(0.5)
        body = c.get("/engine/presence").json()
        assert body["beliefs"] and "ble" in body["roomMethods"]
        r = c.patch("/engine/presence/methods", json={"methods": {"ble": False}}).json()
        assert r["methods"]["ble"] is False
        for _ in range(4):
            e.step(0.5)
        b = next(iter(e.state.beliefs.values()))
        assert b.per_method["ble"].enabled is False
        r = c.patch("/engine/presence/methods", json={"methods": {"thermal": False}, "room": "living"}).json()
        assert r["roomMethods"]["thermal"]["living"] is False
        cal = c.post("/engine/presence/calibrate", json={"action": "start", "room": "kitchen"}).json()
        assert cal["active"] is True
        assert c.post("/engine/presence/calibrate", json={"action": "stop"}).json()["active"] is False
        assert c.post("/engine/home/reset", json={"preset": "bare"}).json()["preset"] == "bare"
        for _ in range(4):
            e.step(0.5)
        assert all(b.room == "unknown" and not b.probs for b in e.state.beliefs.values())


def test_hardware_mode_uses_ingest_readings():
    e = Engine(seed=418, start="07:00", speed=1, mode="hardware")
    e.load_plugins(areas=AREAS)
    assert e.state.people, "people come from the twin roster"
    for _ in range(2):
        e.step(0.5)
    strong = {"kitchen": -55.0, "hall": -78.0, "living": -80.0}
    for i in range(30):
        for room, rssi in strong.items():
            e.bus.emit(
                "hardware.reading",
                {
                    "device": f"scanner-{room}",
                    "kind": "ble",
                    "room": room,
                    "reading": {"readings": [{"beacon": "ava-phone", "rssi": rssi + (i % 3)}]},
                },
            )
        e.bus.emit(
            "hardware.reading", {"device": "pir-k", "kind": "motion", "room": "kitchen", "reading": {"motion": True}}
        )
        e.step(1.0)
    b = e.state.beliefs["ava"]
    assert b.room == "kitchen"
    assert b.per_method["ble"].probs["kitchen"] > 0.5
