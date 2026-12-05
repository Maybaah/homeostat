import pytest

from homeostat import worker
from homeostat.comfort import parser
from homeostat.comfort.parser import parse, parse_deterministic

CASES = [
    ("I'm too cold", "temperature", 1, 1.0),
    ("it's freezing in here", "temperature", 1, 2.0),
    ("a bit chilly", "temperature", 1, 0.5),
    ("I'm so cold", "temperature", 1, 2.0),
    ("it's not warm enough", "temperature", 1, 1.0),
    ("can you make it warmer", "temperature", 1, 1.0),
    ("turn the heating up", "temperature", 1, 1.0),
    ("it's boiling!!", "temperature", -1, 2.0),
    ("way too hot", "temperature", -1, 2.0),
    ("a little stuffy", "temperature", -1, 0.5),
    ("I can't stand how hot it is", "temperature", -1, 1.0),
    ("make it cooler please", "temperature", -1, 1.0),
    ("too bright", "light", -1, 1.0),
    ("the light is blinding", "light", -1, 2.0),
    ("dim the lights", "light", -1, 1.0),
    ("the lights are too dim", "light", 1, 1.0),
    ("it's so dark", "light", 1, 2.0),
    ("not bright enough in here", "light", 1, 1.0),
    ("brighter please", "light", 1, 1.0),
    ("way too loud", "volume", -1, 2.0),
    ("turn it down a bit", "volume", -1, 0.5),
    ("the TV is a little too quiet", "volume", 1, 0.5),
    ("I can't hear the TV", "volume", 1, 1.5),
    ("louder!", "volume", 1, 1.0),
    ("turn the lights down", "light", -1, 1.0),
    ("Ava here: I’m really cold", "temperature", 1, 2.0),
]


@pytest.mark.parametrize("text,dim,direction,mag", CASES)
def test_deterministic_parser(text, dim, direction, mag):
    intent = parse_deterministic(text, "ava")
    assert intent is not None, text
    assert (intent.dimension, intent.direction, intent.magnitude) == (dim, direction, mag), text
    assert intent.parser == "deterministic"


@pytest.mark.parametrize(
    "text",
    ["it's not too cold", "I'm not cold any more", "hello there", "what's for dinner?", "the light isn't too bright"],
)
def test_no_complaint(text):
    assert parse_deterministic(text, "ava") is None


def test_falls_back_when_worker_unreachable(monkeypatch):
    monkeypatch.setenv("HOMEOSTAT_WORKER_URL", "http://127.0.0.1:9")
    monkeypatch.setitem(parser._backoff, "until", 0.0)
    monkeypatch.setenv("HOMEOSTAT_LLM", "gemini")
    intent, reason = parse("too bright", "ben", ["ava", "ben", "cleo"])
    assert intent is not None and intent.parser == "deterministic"
    again, reason2 = parse("too loud", "ben", ["ava", "ben", "cleo"])
    assert again.dimension == "volume" and "Gemini not used" in reason2
    assert reason and "Worker unreachable" in reason and "ConnectError" in reason and "deterministic" in reason


def test_worker_path(monkeypatch):
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/health":
            return httpx.Response(200, json={"ok": True, "key": True})
        assert request.url.path == "/api/json"
        return httpx.Response(
            200, json={"complaint": True, "person": "Cleo", "dimension": "light", "direction": -1, "magnitude": 2}
        )

    monkeypatch.setitem(parser._backoff, "until", 0.0)
    monkeypatch.setenv("HOMEOSTAT_LLM", "gemini")
    monkeypatch.setattr(worker, "transport", httpx.MockTransport(handler))
    intent, reason = parse("my eyes hurt", "ava", ["ava", "ben", "cleo"])
    assert reason is None
    assert intent.parser == "gemini" and intent.person == "cleo" and intent.dimension == "light"
    assert intent.direction == -1 and intent.magnitude == 2.0
