import pytest
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.comfort import parser
from homeostat.core import Engine


@pytest.fixture()
def engine(monkeypatch):
    monkeypatch.setenv("HOMEOSTAT_WORKER_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("HOMEOSTAT_LLM", "gemini")
    monkeypatch.setitem(parser._backoff, "until", 1e18)
    monkeypatch.setitem(parser._backoff, "reason", "worker unavailable (test)")
    e = Engine(seed=7, start="19:30", speed=1.0)
    infos = {i.area: i for i in e.load_plugins(areas=["twin", "home", "presence", "comfort"])}
    assert infos["comfort"].kind == "real", infos["comfort"]
    for _ in range(6):
        e.step(0.5)
    return e


def put(e: Engine, person: str, room: str) -> None:
    e.service("twin").move(person, room)
    for _ in range(4):
        e.step(0.5)


def test_registers_model_card_and_modules(engine):
    mods = {m.id: m for m in engine.modules.by_area("comfort")}
    thermal = mods["comfort.thermal"]
    assert thermal.kind == "model" and thermal.status == "ready" and thermal.source.kind == "dataset"
    assert {"sensationMAE", "preferenceAccuracy", "gbmSensationMAE"} <= set(thermal.card.metrics)
    assert mods["comfort.levels"].source.kind == "synthetic"


def test_people_get_model_latents(engine):
    for pid in ("ava", "ben", "cleo"):
        assert len(engine.state.people[pid].prefs.latent) == 6
    plugin = engine.service("comfort")
    assert plugin.svc.summary("ava")["tempC"] < plugin.svc.summary("cleo")["tempC"]


def test_get_comfort_and_feedback_moves_decision(engine):
    client = TestClient(create_app(engine))
    r = client.get("/engine/comfort")
    assert r.status_code == 200
    room = engine.state.beliefs["ava"].room
    r = client.post("/engine/feedback", json={"person": "ava", "text": "I'm freezing in here", "room": room})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"] == {
        "person": "ava",
        "dimension": "temperature",
        "direction": 1,
        "magnitude": 2.0,
        "parser": "deterministic",
    }
    assert body["before"]["latent"] != body["after"]["latent"] or not body["changed"]
    assert body["after"]["updates"][-1]["text"] == "I'm freezing in here"
    assert "parserNote" in body
    chain = engine.traces.chain(body["traceId"])
    assert any(ev.stage == "learn" for ev in chain) and any(ev.stage == "infer" for ev in chain)
    r = client.post("/engine/feedback", json={"person": "ava", "text": "what's for dinner"})
    assert r.status_code == 400
    r = client.get("/engine/comfort/preferences")
    assert set(r.json()["people"]) >= {"ava", "ben", "cleo"}


def test_light_feedback_and_preferences_endpoint(engine):
    client = TestClient(create_app(engine))
    room = engine.state.beliefs["cleo"].room
    r = client.post("/engine/feedback", json={"person": "cleo", "text": "way too bright", "room": room})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"]["dimension"] == "light" and body["unit"] == "%"
    assert body["bucket"].count("|") == 2
    assert client.post("/engine/comfort/reset").json() == {"ok": True}
