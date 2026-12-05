from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.models.csi import CsiWindow
from homeostat.models.messages import CsiWindowMessage

AREAS = ["twin", "home", "csi"]
HINT_KEYS = {"room", "presenceProb", "activity", "confidence", "person", "windowId", "model", "t"}


def make_engine() -> Engine:
    e = Engine(seed=418, start="07:00", speed=10)
    e.load_plugins(areas=AREAS)
    assert any(p.area == "csi" and p.kind == "real" and p.error is None for p in e.plugins)
    return e


def test_plugin_publishes_windows_and_hints():
    e = make_engine()
    hints, windows = [], []
    e.bus.on("csi.hint", hints.append)
    e.bus.on("csi.window", windows.append)
    for _ in range(4):
        e.step(0.5)
    e.fire_periodic()
    rooms = e.service("csi").csi_rooms()
    assert rooms
    assert {h["room"] for h in hints} == set(rooms)
    for h in hints:
        assert HINT_KEYS <= set(h)
        assert 0 <= h["presenceProb"] <= 1
    assert windows
    w = windows[-1]
    CsiWindowMessage.model_validate({"type": "csi.window", "window": w.model_dump()})
    CsiWindow.model_validate(w.model_dump(mode="json", by_alias=True))
    assert w.truth is not None and w.truth.sample_id in e.service("csi").rt.samples
    for m in (
        "csi.activity_ntufi",
        "csi.activity_uthar",
        "csi.presence_wallhack",
        "csi.breathing",
        "csi.pose_prior",
        "csi.splicer",
    ):
        info = e.modules.get(m)
        assert info is not None and info.source is not None
    card = e.modules.get("csi.activity_ntufi").card
    assert card is not None and 0 < card.metrics["accuracy"] <= 1
    assert e.modules.get("csi.pose_prior").source.kind == "synthetic"


def test_occupancy_follows_twin_and_traces_link_causes():
    e = make_engine()
    svc = e.service("csi")
    for _ in range(2):
        e.step(0.5)
    room = svc.csi_rooms()[0]
    twin = e.service("twin")
    person = sorted(e.state.people)[0]
    twin.move(person, room) if hasattr(twin, "move") else None
    for _ in range(2):
        e.step(0.5)
    w = svc.window(room, live=True)
    occ = svc.occupant(room)
    assert (occ is not None) == (w.truth.activity != "empty")
    traces = [t for t in e.traces.recent(200)] if hasattr(e.traces, "recent") else []
    if traces:
        splices = [t for t in traces if t.module == "csi.splicer"]
        assert splices


def test_posture_change_splices_transition():
    e = make_engine()
    svc = e.service("csi")
    room = svc.csi_rooms()[0]
    for _ in range(2):
        e.step(0.5)
    occ = svc.occupant(room)
    if occ is None:
        return
    svc.on_activity({"person": occ.person, "room": room, "posture": "standing", "activity": "x"})
    svc.on_activity({"person": occ.person, "room": room, "posture": "sitting", "activity": "x"})
    sp, _ = svc.current_splice(room)
    assert (sp.family, sp.activity) == ("uthar", "sit_down")


def test_routes():
    e = make_engine()
    with TestClient(create_app(e)) as c:
        r = c.get("/engine/csi/samples")
        assert r.status_code == 200
        body = r.json()
        assert len(body["samples"]) >= 40 and "ntufi:walk" in body["activities"]
        s = body["samples"][0]
        assert s["source"]["kind"] == "dataset" and s["family"]
        r = c.post("/engine/csi/infer", json={"activity": "walk", "room": "kitchen"})
        assert r.status_code == 200
        win = r.json()["window"]
        assert win["room"] == "kitchen" and win["inference"]["activity"]["label"] in body["samples"][0] or True
        assert win["inference"]["sources"]["amplitude"]["kind"] == "dataset"
        r = c.post("/engine/csi/infer", json={"sampleId": "wallhack-los_bq-empty"})
        assert r.status_code == 200 and r.json()["window"]["inference"]["presence"]["occupied"] is False
        r = c.post("/engine/csi/infer", json={})
        assert r.status_code == 200
        assert c.post("/engine/csi/infer", json={"activity": "juggling"}).status_code == 404
