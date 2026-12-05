import os
import re
import time
from dataclasses import dataclass

import httpx

WORKER_URL = os.environ.get("HOMEOSTAT_WORKER_URL", "http://localhost:8787")

STRONG = (
    r"\b(way|far|much|so|very|really|extremely|super|incredibly|seriously|absolutely|ridiculously|unbearabl\w*)\b"
    r"|too much|!!"
)
WEAK = (
    r"\b(a bit|a little|a tad|a touch|slightly|kinda|kind of|sort of|somewhat|bit|little|a smidge|fairly|marginally)\b"
)

# (pattern, dimension, direction, base magnitude); direction +1 means the person wants more of the dimension
STATES: list[tuple[str, str, int, float]] = [
    (r"freez\w*|frozen|baltic|ice ?box|shiver\w*|teeth (are )?chattering", "temperature", 1, 2.0),
    (r"cold|chilly|nippy|cool(?!er)", "temperature", 1, 1.0),
    (r"boiling|roasting|sweltering|sauna|oven|melting|sweat\w*|baking", "temperature", -1, 2.0),
    (r"hot|warm(?!er)|stuffy|muggy|toasty", "temperature", -1, 1.0),
    (r"blinding|blinded|glare|dazzl\w*", "light", -1, 2.0),
    (r"bright(?!er)|harsh light", "light", -1, 1.0),
    (r"pitch[- ]black|can'?t see", "light", 1, 2.0),
    (r"dark(?!er)|dim(?!mer)|gloomy", "light", 1, 1.0),
    (r"deafening|blasting|ears (are )?(hurt|ringing)", "volume", -1, 2.0),
    (r"loud(?!er)|noisy|racket|din\b", "volume", -1, 1.0),
    (r"can'?t hear|inaudible", "volume", 1, 1.5),
    (r"quiet(?!er)|faint", "volume", 1, 1.0),
]
WANTS: list[tuple[str, str, int]] = [
    (r"warmer|heat(ing)? up|turn up the heat|more heat", "temperature", 1),
    (r"cooler|colder|heat(ing)? down|turn down the heat|less heat|open (a|the) window", "temperature", -1),
    (r"brighter|more light|lights? up|turn (the )?lights? up", "light", 1),
    (r"dimmer|darker|less light|lights? down|turn (the )?lights? down|dim (the )?lights?", "light", -1),
    (r"louder|volume up|turn (it|the volume|the music|the tv) up", "volume", 1),
    (r"quieter|softer|volume down|turn (it|the volume|the music|the tv) down|keep it down|shush", "volume", -1),
]
DIMENSION_HINTS = [
    (r"heat|heating|temperature|thermostat|radiator|degrees", "temperature"),
    (r"light|lamp|bulb|brightness", "light"),
    (r"volume|music|tv|telly|speaker|sound|noise", "volume"),
]
GENERIC_UP = r"turn (it|this|that)? ?up|more|increase|raise|crank (it )?up"
GENERIC_DOWN = r"turn (it|this|that)? ?down|less|decrease|lower|reduce|tone (it )?down"
NEGATION = r"(not|n't|never|no longer|isn'?t|aren'?t|wasn'?t)\s+(\w+\s+){0,2}"


@dataclass(frozen=True)
class Intent:
    person: str
    dimension: str
    direction: int
    magnitude: float
    parser: str


def _intensity(text: str, base: float) -> float:
    if re.search(WEAK, text):
        return round(max(base * 0.5, 0.5), 2)
    if re.search(STRONG, text):
        return round(min(base * 2.0, 2.0), 2)
    return min(base, 2.0)


def _negated(text: str, start: int) -> bool:
    window = re.sub(r"can'?t (stand|bear|believe)", "", text[max(0, start - 30) : start])
    return re.search(NEGATION + r"$", window) is not None


def parse_deterministic(text: str, person: str) -> Intent | None:
    t = " " + text.lower().replace("’", "'") + " "
    for pat, dim, direction in WANTS:
        m = re.search(pat, t)
        if m:
            if _negated(t, m.start()):
                return None
            return Intent(person, dim, direction, _intensity(t, 1.0), "deterministic")
    for pat, dim, direction, base in STATES:
        m = re.search(r"\b(" + pat + r")\b", t)
        if not m:
            continue
        if _negated(t, m.start()):
            if re.search(r"enough", t[m.end() : m.end() + 12]):
                return Intent(person, dim, -direction, _intensity(t, 1.0), "deterministic")
            return None
        return Intent(person, dim, direction, _intensity(t, base), "deterministic")
    dim = next((d for pat, d in DIMENSION_HINTS if re.search(pat, t)), None)
    up, down = re.search(GENERIC_UP, t), re.search(GENERIC_DOWN, t)
    if up or down:
        direction = 1 if up and (not down or up.start() < down.start()) else -1
        m = up if direction == 1 else down
        if _negated(t, m.start()):
            return None
        return Intent(person, dim or "volume", direction, _intensity(t, 1.0), "deterministic")
    return None


SCHEMA = {
    "type": "object",
    "properties": {
        "complaint": {"type": "boolean", "description": "true if the text asks for a comfort change"},
        "person": {"type": "string", "description": "who is speaking or meant; empty if unknown"},
        "dimension": {"type": "string", "enum": ["temperature", "light", "volume"]},
        "direction": {"type": "integer", "enum": [-1, 1], "description": "+1 wants more (warmer, brighter, louder)"},
        "magnitude": {"type": "number", "description": "0.5 slight, 1 normal, 2 strong"},
    },
    "required": ["complaint", "dimension", "direction", "magnitude"],
}
SYSTEM = (
    "You turn a housemate's chat message to a smart home into a comfort intent. direction +1 means they want MORE of "
    "the dimension (too cold -> temperature +1, too bright -> light -1, too loud -> volume -1). magnitude 0.5 for "
    "slight ('a bit'), 1 normal, 2 strong ('freezing', 'way too'). complaint=false if no change is requested."
)


def parse_with_worker(text: str, person: str, people: list[str], timeout: float = 4.0) -> Intent | None:
    """Gemini structured output through the existing Worker route. Raises on transport problems."""
    with httpx.Client(base_url=WORKER_URL, timeout=timeout) as client:
        health = client.get("/api/health")
        health.raise_for_status()
        if not health.json().get("key"):
            raise RuntimeError("worker has no GEMINI_API_KEY")
        prompt = f"Housemates: {', '.join(people)}. Speaker (if known): {person or 'unknown'}.\nMessage: {text}"
        r = client.post("/api/json", json={"system": SYSTEM, "prompt": prompt, "schema": SCHEMA})
        r.raise_for_status()
        data = r.json()
    if not data.get("complaint"):
        return None
    dim = data.get("dimension")
    direction = int(data.get("direction", 0))
    if dim not in ("temperature", "light", "volume") or direction not in (-1, 1):
        raise ValueError(f"bad worker intent {data}")
    who = (data.get("person") or "").strip().lower()
    who = next((p for p in people if p.lower() == who), person)
    mag = float(min(max(float(data.get("magnitude", 1.0)), 0.25), 2.0))
    return Intent(who, dim, direction, mag, "gemini")


_backoff = {"until": 0.0, "reason": ""}
BACKOFF_S = 60.0


def parse(text: str, person: str, people: list[str], use_worker: bool = True) -> tuple[Intent | None, str | None]:
    """Worker first when reachable and keyed, else the deterministic parser. Returns (intent, fallback reason).
    After a worker failure the worker is skipped for BACKOFF_S so a dead Worker does not slow every message."""
    reason = None
    if use_worker and time.monotonic() < _backoff["until"]:
        reason = f"{_backoff['reason']} (retry in {_backoff['until'] - time.monotonic():.0f}s)"
    elif use_worker:
        try:
            return parse_with_worker(text, person, people), None
        except Exception as exc:  # noqa: BLE001
            reason = f"worker unavailable: {type(exc).__name__}: {exc}"[:200]
            _backoff.update(until=time.monotonic() + BACKOFF_S, reason=reason)
    return parse_deterministic(text, person), reason
