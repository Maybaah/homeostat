import pytest
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine


def make_engine(start: str = "20:30") -> Engine:
    e = Engine(start=start, speed=1)
    e.load_plugins(areas=["twin", "home", "presence", "comfort"], force_stub=["presence", "comfort"])
    return e


def ticks(e: Engine, n: int = 6) -> None:
    for _ in range(n):
        e.step(0.5)


def light(e: Engine, room: str):
    return next(o for o in e.state.outputs_in(room) if o.kind == "light")


@pytest.fixture
def client():
    e = make_engine()
    with TestClient(create_app(e)) as c:
        c.engine = e
        yield c


def test_graph_crud(client):
    e = client.engine
    r = client.post("/engine/home/rooms", json={"name": "Garden office", "kind": "study", "connectTo": ["kitchen"]})
    assert r.status_code == 200 and r.json()["id"] == "garden-office"
    assert "garden-office" in e.state.neighbors("kitchen")
    assert client.post("/engine/home/edges", json={"a": "garden-office", "b": "hall", "via": "door"}).status_code == 200
    assert client.patch("/engine/home/rooms/garden-office", json={"name": "Office"}).json()["name"] == "Office"
    i = client.post("/engine/home/inputs", json={"room": "garden-office", "kind": "motion"}).json()
    assert i["method"] == "motion" and i["source"]["kind"] == "synthetic"
    o = client.post("/engine/home/outputs", json={"room": "garden-office", "kind": "light"}).json()
    assert client.patch(f"/engine/home/outputs/{o['id']}", json={"on": True}).json()["mode"] == "manual"
    assert client.delete(f"/engine/home/inputs/{i['id']}").status_code == 200
    assert client.delete("/engine/home/rooms/garden-office").status_code == 200
    assert "garden-office" not in e.state.rooms
    assert not [x for x in e.state.edges.values() if "garden-office" in (x.a, x.b)]
    assert not [x for x in e.state.outputs.values() if x.room == "garden-office"]
    assert client.delete("/engine/home/rooms/nowhere").status_code == 404
    assert client.post("/engine/home/edges", json={"a": "hall", "b": "hall"}).status_code == 400
    assert client.post("/engine/home/reset", json={"preset": "bare"}).json()["preset"] == "bare"
    assert client.get("/engine/home/skills/catalog").json()["skills"]


def test_bare_room_stays_dark_until_equipped():
    e = make_engine()
    e.service("twin").move("ben", "living", minutes=120)
    e.state.load("bare", list(e.state.rooms.values()), list(e.state.edges.values()), [], [])
    ticks(e)
    assert not e.state.outputs
    assert e.state.intelligence["living"].iq == 0
    with TestClient(create_app(e, load_plugins=False)) as c:
        out = c.post("/engine/home/outputs", json={"room": "living", "kind": "light"}).json()
        ticks(e)
        assert not light(e, "living").on
        skills = {s.id: s for s in e.state.intelligence["living"].skills}
        assert not skills["lights_follow"].unlocked and skills["lights_follow"].missing
        iq_before = e.state.intelligence["living"].iq
        c.post("/engine/home/inputs", json={"room": "living", "kind": "motion"})
        ticks(e, 8)
        skills = {s.id: s for s in e.state.intelligence["living"].skills}
        assert skills["lights_follow"].unlocked and skills["lights_follow"].active
        assert e.state.intelligence["living"].iq > iq_before
        lamp = light(e, "living")
        assert lamp.on and lamp.reason_trace_id
        act = e.traces.get(lamp.reason_trace_id)
        assert act.stage == "act" and act.causes
        stages = {t.stage for t in e.traces.chain(act.id)}
        assert {"act", "fuse", "sense"} <= stages
        assert out["id"] == lamp.id
        iq_motion = e.state.intelligence["living"].iq
        c.post("/engine/home/inputs", json={"room": "living", "kind": "ble"})
        c.post("/engine/home/inputs", json={"room": "living", "kind": "illuminance"})
        ticks(e, 4)
        skills = {s.id: s for s in e.state.intelligence["living"].skills}
        assert skills["personal_prefs"].unlocked and skills["daylight_dimming"].unlocked
        assert e.state.intelligence["living"].iq > iq_motion
        c.patch("/engine/presence/methods", json={"methods": {"motion": False, "ble": False}})
        ticks(e, 2)
        skills = {s.id: s for s in e.state.intelligence["living"].skills}
        assert not skills["lights_follow"].unlocked


def test_light_conflict_compromise_is_traced():
    e = make_engine()
    from homeostat.twin.scenarios import apply_scenario

    apply_scenario(e.service("twin"), "light-conflict")
    ticks(e, 10)
    d = e.state.comfort[("living", "light")]
    assert d.method == "compromise" and {p.person for p in d.per_person} == {"ben", "cleo"}
    lamp = light(e, "living")
    assert lamp.on
    act = e.traces.get(lamp.reason_trace_id)
    assert d.trace_id in (act.causes or []) or any(t.module.startswith("comfort") for t in e.traces.chain(act.id))
    skills = {s.id: s for s in e.state.intelligence["living"].skills}
    assert skills["fair_compromise"].active


def test_calibration_grows_with_observations():
    e = make_engine()
    ticks(e, 2)
    c0 = e.state.intelligence["living"].calibration
    ticks(e, 40)
    assert e.state.intelligence["living"].calibration > c0
    assert e.state.intelligence["living"].observations > 0
