import asyncio
import base64
import io
import json

import httpx
import pytest
from PIL import Image

from homeostat import worker
from homeostat.comfort import parser
from homeostat.fridge import gemini

PEOPLE = ["ava", "ben", "cleo"]
HEALTH = {"ok": True, "model": "gemini-3.8-flash", "key": True}
FRIDGE = {
    "items": [
        {"name": "jam", "confidence": 0.95, "box": {"x": 0.103, "y": 0.183, "w": 0.122, "h": 0.169}},
        {"name": "hot sauce", "confidence": 0.96, "box": {"x": 0.5, "y": 0.2, "w": 0.1, "h": 0.15}},
    ],
    "dishes": [{"title": "Glazed toast", "uses": ["jam"], "missing": ["bread"], "steps": ["Toast."], "minutes": 5}],
}
ALLOWED = {"type", "properties", "required", "items", "enum", "description", "additionalProperties"}


class FakeWorker:
    """Answers like the deployed Worker: /api/health and /api/json with the shapes seen live."""

    def __init__(self, answer=None, health=HEALTH, fail=None):
        self.answer, self.health, self.fail = answer, health, fail
        self.calls: list[str] = []
        self.bodies: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.url.path == "/api/health":
            return httpx.Response(200, json=self.health)
        self.bodies.append(json.loads(request.content))
        if self.fail is not None:
            if isinstance(self.fail, Exception):
                raise self.fail
            return self.fail
        return httpx.Response(200, json=self.answer)


@pytest.fixture()
def fake(monkeypatch):
    def install(**kw):
        w = FakeWorker(**kw)
        monkeypatch.setenv("HOMEOSTAT_WORKER_URL", "https://worker.test")
        monkeypatch.setenv("HOMEOSTAT_LLM", "gemini")
        monkeypatch.setattr(worker, "transport", httpx.MockTransport(w))
        monkeypatch.setattr(worker, "atransport", httpx.MockTransport(w))
        monkeypatch.setitem(parser._backoff, "until", 0.0)
        return w

    return install


def walk(schema):
    yield schema
    for v in schema.values():
        if isinstance(v, dict):
            yield from walk(v)
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, dict):
                    yield from walk(x)


@pytest.mark.parametrize("schema", [parser.SCHEMA, gemini.SCHEMA])
def test_schemas_are_strict_for_gemini(schema):
    for node in walk(schema):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) <= set(node["properties"])
    for node in walk(schema):
        if "type" in node and isinstance(node["type"], str):
            assert set(node) <= ALLOWED, set(node) - ALLOWED


def test_request_matches_json_request_contract(fake):
    w = fake(
        answer={
            "complaint": True,
            "person": "",
            "dimension": "temperature",
            "direction": "more",
            "magnitude": 1,
            "confidence": 0.9,
        }
    )
    parser.parse("my hands are numb", "ava", PEOPLE)
    assert set(w.bodies[0]) == {"system", "prompt", "schema"} and "my hands are numb" in w.bodies[0]["prompt"]


def test_capitalised_enum_and_old_integer_direction_are_accepted(fake):
    fake(answer={"complaint": True, "person": "Ava", "dimension": "Temperature", "direction": 1, "magnitude": 0.5})
    intent, note = parser.parse("my hands are going numb", "ben", PEOPLE)
    assert note is None
    assert (intent.parser, intent.person, intent.dimension, intent.direction, intent.magnitude) == (
        "gemini",
        "ava",
        "temperature",
        1,
        0.5,
    )


def test_timeout_with_empty_message_is_explained_and_falls_back(fake):
    w = fake(fail=httpx.ReadTimeout(""))
    intent, note = parser.parse("too bright", "ava", PEOPLE)
    assert intent.parser == "deterministic" and intent.dimension == "light"
    assert "ReadTimeout" in note and "deterministic" in note
    intent2, note2 = parser.parse("too loud", "ava", PEOPLE)
    assert "retry in" in note2 and w.calls.count("/api/json") == 1


def test_gemini_call_has_room_for_real_latency():
    assert parser.TIMEOUT.read >= 20 and gemini.TIMEOUT.read >= 60


def test_http_error_note_has_status_and_body(fake):
    fake(fail=httpx.Response(429, json={"error": "Rate limited, try again in a moment."}))
    _, note = parser.parse("too cold", "ava", PEOPLE)
    assert "HTTP 429" in note and "Rate limited" in note


def test_low_confidence_answer_falls_back(fake):
    fake(
        answer={
            "complaint": True,
            "person": "",
            "dimension": "volume",
            "direction": "less",
            "magnitude": 1,
            "confidence": 0.2,
        }
    )
    intent, note = parser.parse("way too bright", "ava", PEOPLE)
    assert intent.parser == "deterministic" and intent.dimension == "light"
    assert "confidence 0.20" in note


def test_no_complaint_answer_falls_back_and_explains(fake):
    fake(
        answer={
            "complaint": False,
            "person": "",
            "dimension": "none",
            "direction": "none",
            "magnitude": 1,
            "confidence": 0.9,
        }
    )
    intent, note = parser.parse("hello there", "ava", PEOPLE)
    assert intent is None and "no comfort request" in note


def test_health_is_probed_once_and_no_key_skips_gemini(fake):
    w = fake(health={"ok": True, "model": "gemini-3.8-flash", "key": False})
    for text in ("too cold", "too hot", "too loud"):
        _, note = parser.parse(text, "ava", PEOPLE)
        assert "no GEMINI_API_KEY" in note
    assert w.calls == ["/api/health"]


def test_fridge_client_downscales_and_sends_image_attachment(fake):
    w = fake(answer=FRIDGE)
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), (200, 100, 50)).save(buf, format="PNG")
    client = gemini.GeminiClient()
    assert asyncio.run(client.available()) == (True, "ok") and client.model == "gemini-3.8-flash"
    out = asyncio.run(client.analyze(buf.getvalue(), "image/png"))
    assert [i["name"] for i in out["items"]] == ["jam", "hot sauce"]
    f = w.bodies[0]["files"][0]
    assert set(f) == {"kind", "name", "mediaType", "data"} and f["kind"] == "image" and f["mediaType"] == "image/jpeg"
    sent = Image.open(io.BytesIO(base64.b64decode(f["data"])))
    assert max(sent.size) == 1024 and sent.format == "JPEG"


def test_fridge_client_error_carries_status_and_body(fake):
    fake(fail=httpx.Response(500, json={"error": "The model declined this request."}))
    with pytest.raises(httpx.HTTPStatusError) as e:
        asyncio.run(gemini.GeminiClient().analyze(b"not an image", "image/jpeg"))
    text = worker.describe(e.value)
    assert "HTTP 500" in text and "declined" in text
