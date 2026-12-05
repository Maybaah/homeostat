import base64
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.fridge import plugin as fridge_plugin
from homeostat.fridge.gemini import GeminiClient
from homeostat.fridge.recipes import canonical_item, load_recipes, normalize, suggest
from homeostat.fridge.recognize import Detection, LocalRecognizer, crops_for
from homeostat.fridge.vocab import FOODS

ASSETS = Path(__file__).resolve().parents[3] / "tools" / "sim-devices" / "assets" / "fridge"


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), (240, 240, 240)).save(buf, "JPEG")
    return buf.getvalue()


class FakeRecognizer:
    model = "fake"
    threshold = 0.3
    available = True

    def missing(self):
        return []

    def detect(self, data):
        dets = [
            Detection("eggs", 0.8, {"x": 0, "y": 0, "w": 0.5, "h": 0.5}, 3),
            Detection("milk", 0.6, {"x": 0.5, "y": 0, "w": 0.5, "h": 0.5}, 2),
            Detection("butter", 0.4, {"x": 0, "y": 0.5, "w": 0.5, "h": 0.5}, 1),
        ]
        return dets, {"crops": 4, "width": 320, "height": 240, "ms": 5.0}


class Missing(FakeRecognizer):
    available = False

    def missing(self):
        return ["data/models/clip/x"]


def make(monkeypatch, tmp_path, recognizer=FakeRecognizer, gemini=None):
    monkeypatch.setenv("HOMEOSTAT_HARDWARE_STATE", str(tmp_path / "d.json"))
    monkeypatch.setenv("HOMEOSTAT_WORKER_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(LocalRecognizer, "from_card", classmethod(lambda cls: recognizer()))
    if gemini is not None:
        monkeypatch.setenv("HOMEOSTAT_LLM", "gemini")

        async def available(self):
            return True, "ok"

        async def analyze(self, data, media_type):
            return gemini

        monkeypatch.setattr(GeminiClient, "available", available)
        monkeypatch.setattr(GeminiClient, "analyze", analyze)
    e = Engine(seed=7, mode="hardware")
    infos = e.load_plugins(areas=["home", "hardware", "fridge"])
    assert all(i.kind == "real" for i in infos), infos
    return e, TestClient(create_app(e, load_plugins=False))


def test_vocabulary_size_and_unique_names():
    names = [f.name for f in FOODS]
    assert len(names) == len(set(names)) and 130 <= len(names) <= 170


def test_ingredient_normalisation():
    assert normalize("2 Roma tomatoes")[0] == {"tomatoes"}
    assert normalize("1 cup peanut butter")[0] == {"peanut butter"}
    assert normalize("juice of 1 lemon")[0] == {"lemon"}
    assert normalize("1 can coconut milk")[0] == {"coconut milk"}
    assert normalize("red pepper flakes")[0] == set()
    assert normalize("salt and pepper")[0] == set()
    assert canonical_item("Cheddar") == "cheese"
    assert canonical_item("free-range eggs") == "eggs"


def test_recipe_set_and_ranking():
    recipes = load_recipes()
    assert len(recipes) >= 300
    assert all(r["steps"] and r["ingredients"] for r in recipes)
    top = suggest({"eggs", "milk", "butter"}, limit=5)
    assert top and top[0].coverage == 1.0 and not top[0].missing
    assert all(m.coverage >= top[-1].coverage for m in top)


def test_crops_cover_image():
    boxes = crops_for(768, 1024, (0.4, 0.25))
    assert boxes[0] == (0, 128, 768)
    assert max(x + s for x, _, s in boxes) == 768 and max(y + s for _, y, s in boxes) == 1024


def test_local_path_upload(monkeypatch, tmp_path):
    e, c = make(monkeypatch, tmp_path)
    r = c.post("/engine/fridge/analyze", content=jpeg(), headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 200, r.text
    a = r.json()["analysis"]
    assert a["path"] == "local-clip" and a["imageSource"] == "upload"
    assert [i["name"] for i in a["ingredients"]] == ["eggs", "milk", "butter"]
    assert a["ingredients"][0]["box"] == {"x": 0, "y": 0, "w": 0.5, "h": 0.5}
    assert a["dishes"] and set(a["dishes"][0]["uses"]) <= {"eggs", "milk", "butter"}
    assert a["dishes"][0]["steps"]
    assert a.get("note") is None
    assert any(t.module == "fridge.clip" for t in e.traces.recent(20))


def test_base64_json_body(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path)
    data = "data:image/jpeg;base64," + base64.b64encode(jpeg()).decode()
    r = c.post("/engine/fridge/analyze", json={"image": data})
    assert r.status_code == 200 and r.json()["analysis"]["path"] == "local-clip"


def test_latest_camera_frame(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path)
    assert c.post("/engine/fridge/analyze", json={"useLatestFrame": True}).status_code == 409
    c.post("/engine/hardware/register", json={"id": "sim-cam", "kind": "esp32-cam", "simulated": True})
    c.post("/engine/hardware/camera/frame", content=jpeg(), headers={"X-Device-Id": "sim-cam"})
    a = c.post("/engine/fridge/analyze", json={"useLatestFrame": True}).json()["analysis"]
    assert a["imageSource"] == "camera" and a["imageUrl"].startswith("/engine/hardware/camera/latest.jpg")


def test_gemini_path_preferred(monkeypatch, tmp_path):
    g = {
        "items": [
            {"name": "Eggs", "confidence": 0.95},
            {"name": "spinach", "confidence": 0.7, "box": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.2}},
        ],
        "dishes": [
            {
                "title": "Spinach omelette",
                "uses": ["eggs", "spinach"],
                "missing": [],
                "steps": ["Whisk", "Cook"],
                "minutes": 12,
            }
        ],
    }
    _, c = make(monkeypatch, tmp_path, gemini=g)
    a = c.post("/engine/fridge/analyze", content=jpeg(), headers={"Content-Type": "image/jpeg"}).json()["analysis"]
    assert a["path"] == "gemini" and a["source"]["kind"] == "api"
    assert a["ingredients"][0]["name"] == "eggs" and a["ingredients"][1]["box"]["w"] == 0.3
    assert a["dishes"][0] == {
        "name": "Spinach omelette",
        "uses": ["eggs", "spinach"],
        "missing": [],
        "minutes": 12,
        "steps": ["Whisk", "Cook"],
    }
    forced = c.post(
        "/engine/fridge/analyze", params={"path": "local"}, content=jpeg(), headers={"Content-Type": "image/jpeg"}
    ).json()["analysis"]
    assert forced["path"] == "local-clip"


def test_gemini_forced_but_unavailable_returns_local_with_note(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path)
    r = c.post(
        "/engine/fridge/analyze", params={"path": "gemini"}, content=jpeg(), headers={"Content-Type": "image/jpeg"}
    )
    a = r.json()["analysis"]
    assert r.status_code == 200 and a["path"] == "local-clip"
    assert "Gemini not used" in a["note"] and "ConnectError" in a["note"]


def test_gemini_forced_without_any_recogniser_is_503(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path, recognizer=Missing)
    r = c.post(
        "/engine/fridge/analyze", params={"path": "gemini"}, content=jpeg(), headers={"Content-Type": "image/jpeg"}
    )
    assert r.status_code == 503 and "Worker unreachable" in r.json()["detail"]


def test_gemini_timeout_with_empty_message_explains_itself(monkeypatch, tmp_path):
    import httpx

    async def available(self):
        return True, "ok"

    async def analyze(self, data, media_type):
        raise httpx.ReadTimeout("")

    monkeypatch.setenv("HOMEOSTAT_LLM", "gemini")
    monkeypatch.setattr(GeminiClient, "available", available)
    monkeypatch.setattr(GeminiClient, "analyze", analyze)
    _, c = make(monkeypatch, tmp_path)
    for path in ("gemini", "auto"):
        a = c.post(
            "/engine/fridge/analyze", params={"path": path}, content=jpeg(), headers={"Content-Type": "image/jpeg"}
        ).json()["analysis"]
        assert a["path"] == "local-clip"
        assert "Gemini failed (ReadTimeout: no answer within the timeout); used the local model" in a["note"]


def test_gemini_empty_item_list_falls_back(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path, gemini={"items": [], "dishes": []})
    a = c.post(
        "/engine/fridge/analyze", params={"path": "gemini"}, content=jpeg(), headers={"Content-Type": "image/jpeg"}
    ).json()["analysis"]
    assert a["path"] == "local-clip" and "listed no items" in a["note"]


def test_fallback_when_nothing_available(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path, recognizer=Missing)
    a = c.post("/engine/fridge/analyze", content=jpeg(), headers={"Content-Type": "image/jpeg"}).json()["analysis"]
    assert a["path"] == "fallback" and a["ingredients"] == [] and a["source"]["kind"] == "synthetic"
    assert "fetch_model" in a["note"]


def test_rejects_non_images(monkeypatch, tmp_path):
    _, c = make(monkeypatch, tmp_path)
    r = c.post("/engine/fridge/analyze", content=b"hello", headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 422


@pytest.mark.skipif(not LocalRecognizer.from_card().available, reason="CLIP weights not downloaded")
def test_real_model_on_a_fridge_photo():
    rec = LocalRecognizer.from_card()
    dets, info = rec.detect((ASSETS / "fridge-06.jpg").read_bytes())
    assert info["crops"] > 10 and dets
    assert {"milk", "juice", "beer", "soda"} & {d.name for d in dets}


def test_plugin_module_is_real():
    assert fridge_plugin.AREA == "fridge"
