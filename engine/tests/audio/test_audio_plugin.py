from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.audio.classes import class_table, resolve, twin_clips
from homeostat.core import Engine


def make_engine() -> tuple[Engine, list]:
    e = Engine(seed=418, start="08:00", speed=60)
    infos = e.load_plugins(areas=["twin", "home", "audio"])
    assert {i.area: i.kind for i in infos}["audio"] == "real", infos
    events: list = []
    e.bus.on("audio.event", events.append)
    return e, events


def test_module_card_has_real_metrics():
    e, _ = make_engine()
    info = e.modules.get("audio.home-head")
    assert info is not None and info.status == "ready" and info.source.kind == "dataset"
    assert info.card is not None and 0.0 < info.card.metrics["clipMacroF1"] <= 1.0
    assert all(f"f1.{c.id}" in info.card.metrics for c in class_table() if c.id != "fridge_anomaly")
    assert e.modules.get("audio.stub") is None


def test_resolve_accepts_ids_aliases_and_labels():
    assert resolve("running_water") == "running_water"
    assert resolve("leak") == "running_water"
    assert resolve("fall") == "impact"
    assert resolve("impact / possible fall") == "impact"
    assert resolve("my custom sound") is None


def test_browser_event_maps_to_home_event_room_and_trace():
    e, events = make_engine()
    client = TestClient(create_app(e, load_plugins=False))
    r = client.post(
        "/engine/audio/event",
        json={
            "label": "running_water",
            "confidence": 0.94,
            "room": "kitchen",
            "topk": [{"label": "Water tap, faucet", "confidence": 0.8}],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    ev = body["event"]
    assert ev["room"] == "kitchen" and ev["origin"] == "browser" and ev["source"]["kind"] == "browser"
    assert ev["homeEvent"]["kind"] == "leak" and ev["homeEvent"]["severity"] == "alert"
    assert ev["homeEvent"]["message"] == "WATER LEAK · kitchen · 0.94"
    assert len(events) == 1 and events[0].label == "running_water"
    trace = e.traces.get(body["traceId"])
    assert trace is not None and trace.module == "audio.home-head" and trace.stage == "infer"
    again = client.post("/engine/audio/event", json={"label": "running_water", "confidence": 0.9, "room": "kitchen"})
    assert again.json()["event"]["id"] == ev["id"] and len(events) == 1


def test_fall_and_few_shot_and_unknown_room():
    e, events = make_engine()
    client = TestClient(create_app(e, load_plugins=False))
    fall = client.post(
        "/engine/audio/event", json={"label": "impact / possible fall", "confidence": 0.81, "room": "hall"}
    ).json()
    assert fall["event"]["homeEvent"]["kind"] == "fall"
    assert fall["event"]["homeEvent"]["message"].startswith("impact / possible fall · hall")
    taught = client.post("/engine/audio/event", json={"label": "cat flap", "confidence": 0.77, "fewShot": True}).json()[
        "event"
    ]
    assert (
        taught["fewShot"] is True
        and taught["homeEvent"]["kind"] == "other"
        and "(taught)" in taught["homeEvent"]["message"]
    )
    assert taught["room"] in e.state.rooms or taught["room"] == "unknown"
    assert len(events) == 2


def test_classes_endpoint():
    e, _ = make_engine()
    client = TestClient(create_app(e, load_plugins=False))
    data = client.get("/engine/audio/classes").json()
    ids = {c["id"] for c in data["classes"]}
    assert {"running_water", "impact", "glass_break", "smoke_alarm", "speech", "other", "fridge_anomaly"} <= ids
    assert data["model"] == "audio.home-head"
    assert client.get("/engine/audio/card").json()["metrics"]["testClips"] > 100


def test_twin_sound_replays_genuine_clip_outputs():
    e, events = make_engine()
    clips = twin_clips()["classes"]
    twin = e.service("twin")
    for sound in ("running_water", "impact", "door_slam"):
        before = len(events)
        twin.emit_sound(sound, "kitchen")
        produced = events[before:]
        expected = clips[resolve(sound)][0]
        assert [x.label for x in produced] == [d["classId"] for d in expected["detections"][:2]]
        for x in produced:
            assert x.origin == "twin" and x.source.kind == "dataset" and x.room == "kitchen"
            assert x.confidence == round(
                next(d["confidence"] for d in expected["detections"] if d["classId"] == x.label), 3
            )
