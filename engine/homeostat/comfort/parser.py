import json
import logging
import re
import time
from dataclasses import dataclass

import httpx

from ..llm import remote_order
from ..llm.claude_cli import CLAUDE, PARSE_MODEL, PARSE_TIMEOUT, ClaudeError
from ..worker import WorkerError, check, client, describe, health, strict, worker_url

log = logging.getLogger("homeostat.comfort")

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
    model: str | None = None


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


SCHEMA = strict(
    {
        "type": "object",
        "properties": {
            "complaint": {"type": "boolean", "description": "true if the text asks for a comfort change"},
            "person": {"type": "string", "description": "housemate the change is for; empty if unknown"},
            "dimension": {"type": "string", "enum": ["temperature", "light", "volume", "none"]},
            "direction": {
                "type": "string",
                "enum": ["more", "less", "none"],
                "description": "more = warmer, brighter or louder; less = cooler, dimmer or quieter",
            },
            "magnitude": {"type": "number", "description": "0.5 slight, 1 normal, 2 strong"},
            "confidence": {"type": "number", "description": "0 to 1, how sure you are of this reading"},
        },
        "required": ["complaint", "person", "dimension", "direction", "magnitude", "confidence"],
    }
)
SYSTEM = (
    "You turn a housemate's chat message to a smart home into a comfort intent. Read indirect complaints too: numb "
    "or cold hands means too cold, squinting means too bright, not hearing yourself think means too loud. direction "
    "'more' means they want MORE of the dimension (too cold -> temperature more, too bright -> light less, too loud "
    "-> volume less). Mind negations ('not exactly warm' is too cold). person is the housemate the change is for, "
    "which may be someone named in the message rather than the speaker. magnitude 0.5 for slight ('a bit', 'a "
    "little'), 1 normal, 2 strong ('freezing', 'way too'). complaint=false, dimension and direction 'none' if no "
    "change is requested."
)
DIMENSIONS = ("temperature", "light", "volume")
DIRECTIONS = {"more": 1, "+1": 1, "1": 1, "up": 1, "increase": 1, "less": -1, "-1": -1, "down": -1, "decrease": -1}
MIN_CONFIDENCE = 0.5
TIMEOUT = httpx.Timeout(30.0, connect=5.0)


def intent_from(
    data: object, person: str, people: list[str], via: str = "gemini", model: str | None = None
) -> tuple[Intent | None, str]:
    """Validate an LLM answer. Returns (intent, why) where why explains a rejected answer."""
    name = "Claude" if via == "claude-cli" else "Gemini"
    if not isinstance(data, dict):
        raise WorkerError(f"answer is not an object: {json.dumps(data)[:200]}")
    shown = json.dumps(data)[:200]
    if str(data.get("complaint")).strip().lower() != "true":
        return None, f"{name} saw no comfort request: {shown}"
    dim = str(data.get("dimension", "")).strip().lower()
    direction = DIRECTIONS.get(str(data.get("direction", "")).strip().lower())
    if dim not in DIMENSIONS or direction is None:
        return None, f"{name} answer outside the allowed values: {shown}"
    try:
        conf = float(data.get("confidence", 1.0))
        mag = float(data.get("magnitude", 1.0))
    except (TypeError, ValueError):
        return None, f"{name} answer has non-numeric fields: {shown}"
    if conf < MIN_CONFIDENCE:
        return None, f"{name} confidence {conf:.2f} below {MIN_CONFIDENCE}: {shown}"
    who = str(data.get("person") or "").strip().lower()
    who = next((p for p in people if p.lower() == who), person)
    return Intent(who, dim, direction, round(min(max(mag, 0.25), 2.0), 2), via, model), ""


def prompt_for(text: str, person: str, people: list[str]) -> str:
    return f"Housemates: {', '.join(people)}. Speaker (if known): {person or 'unknown'}.\nMessage: {text}"


def parse_with_claude(text: str, person: str, people: list[str]) -> tuple[Intent | None, str]:
    """Structured output from the headless Claude Code CLI. Raises ClaudeError on CLI problems."""
    data, model = CLAUDE.ask(
        system=SYSTEM, text=prompt_for(text, person, people), schema=SCHEMA, model=PARSE_MODEL, timeout=PARSE_TIMEOUT
    )
    return intent_from(data, person, people, "claude-cli", model)


def parse_with_worker(text: str, person: str, people: list[str], base: str | None = None) -> tuple[Intent | None, str]:
    """Gemini structured output through the Worker route POST /api/json. Raises on transport problems."""
    prompt = prompt_for(text, person, people)
    with client(TIMEOUT) as c:
        r = c.post(f"{base or worker_url()}/api/json", json={"system": SYSTEM, "prompt": prompt, "schema": SCHEMA})
    return intent_from(check(r), person, people)


_backoff = {"until": 0.0, "reason": ""}
BACKOFF_S = 60.0


def _gemini(text: str, person: str, people: list[str]) -> tuple[Intent | None, str]:
    base = worker_url()
    if time.monotonic() < _backoff["until"]:
        return None, f"{_backoff['reason']} (retry in {_backoff['until'] - time.monotonic():.0f}s)"
    ok, why = health(base)
    if not ok:
        return None, f"Gemini not used: {why}"
    try:
        return parse_with_worker(text, person, people, base)
    except Exception as exc:  # noqa: BLE001
        reason = f"Gemini failed ({describe(exc)})"
        log.warning("gemini feedback parser failed: %s", reason)
        _backoff.update(until=time.monotonic() + BACKOFF_S, reason=reason)
        return None, reason


def _claude(text: str, person: str, people: list[str]) -> tuple[Intent | None, str]:
    ok, why = CLAUDE.available()
    if not ok:
        return None, f"Claude not used: {why}"
    try:
        return parse_with_claude(text, person, people)
    except ClaudeError as exc:
        reason = f"Claude failed ({type(exc).__name__}: {str(exc)[:200]})"
        log.warning("claude-cli feedback parser failed: %s", reason)
        CLAUDE.failed(reason)
        return None, reason


def parse(text: str, person: str, people: list[str], use_worker: bool = True) -> tuple[Intent | None, str | None]:
    """LLM providers in HOMEOSTAT_LLM order (auto: claude-cli, then Gemini through the Worker), then the
    deterministic parser. Returns (intent, note): note says why an earlier provider was skipped. A failed provider is
    backed off so a dead Worker or CLI does not slow every message."""
    if not use_worker:
        return parse_deterministic(text, person), None
    notes: list[str] = []
    for name in remote_order():
        intent, why = (_claude if name == "claude" else _gemini)(text, person, people)
        if intent is not None:
            return intent, "; ".join(notes) or None
        notes.append(why)
    note = "; ".join(notes)
    return parse_deterministic(text, person), (f"{note}; used the deterministic parser" if note else None)
