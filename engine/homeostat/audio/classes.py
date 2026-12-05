import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..models.audio import AudioClass, HomeEvent

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "audio"

SEVERITY = {
    "leak": "alert",
    "fall": "alert",
    "glass": "alert",
    "smoke": "alert",
    "drip": "warning",
    "fridge_anomaly": "warning",
    "washing_done": "info",
    "washing": "info",
    "kettle": "info",
    "door": "info",
    "fridge": "info",
    "speech": "info",
    "other": "info",
}
HEADLINE = {
    "leak": "WATER LEAK",
    "fall": "impact / possible fall",
    "glass": "GLASS BREAK",
    "smoke": "ALARM (smoke alarm?)",
    "drip": "dripping tap",
    "kettle": "kettle boiling",
    "door": "door slam",
    "washing": "washing machine running",
    "washing_done": "appliance beep (washing done?)",
    "fridge": "fridge hum",
    "fridge_anomaly": "fridge hum unusual (experimental)",
    "speech": "speech (ignored)",
    "other": "sound",
}
ALIASES = {
    "water": "running_water",
    "leak": "running_water",
    "tap": "running_water",
    "kitchen_tap": "running_water",
    "water_running": "running_water",
    "drip": "dripping",
    "kettle_boil": "kettle",
    "kettle_boiling": "kettle",
    "door": "door_slam",
    "fall": "impact",
    "washing": "washing_machine",
    "glass": "glass_break",
    "smoke": "smoke_alarm",
    "alarm": "smoke_alarm",
    "beep": "washing_done",
    "appliance_beep": "washing_done",
    "fridge": "fridge_hum",
}


@lru_cache(maxsize=1)
def thresholds() -> dict[str, Any]:
    return json.loads((ARTIFACTS / "thresholds.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def card() -> dict[str, Any]:
    return json.loads((ARTIFACTS / "card.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def twin_clips() -> dict[str, Any]:
    path = ARTIFACTS / "twin_clips.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"classes": {}}


def class_table() -> list[AudioClass]:
    th = thresholds()
    out = [
        AudioClass(id=c, label=th["labels"][c], home_event=th["homeEvent"][c], severity=SEVERITY[th["homeEvent"][c]])
        for c in th["classes"]
    ]
    out.append(
        AudioClass(
            id="fridge_anomaly",
            label="fridge hum deviates from baseline (experimental)",
            home_event="fridge_anomaly",
            severity="warning",
        )
    )
    return out


def resolve(label: str) -> str | None:
    """Class id for a label sent by the browser or the twin: an id, an alias or a human label."""
    ids = {c.id: c for c in class_table()}
    key = label.strip()
    if key in ids:
        return key
    low = key.lower().replace(" ", "_")
    if low in ids:
        return low
    if low in ALIASES:
        return ALIASES[low]
    for c in ids.values():
        if c.label.lower() == key.lower():
            return c.id
    return None


def home_event(class_id: str | None, label: str, room: str, confidence: float, few_shot: bool = False) -> HomeEvent:
    if few_shot or class_id is None:
        return HomeEvent(
            kind="other",
            severity="info",
            message=f"{label}{' (taught)' if few_shot else ''} · {room} · {confidence:.2f}",
        )
    kind = next(c.home_event for c in class_table() if c.id == class_id) or "other"
    return HomeEvent(kind=kind, severity=SEVERITY[kind], message=f"{HEADLINE[kind]} · {room} · {confidence:.2f}")


def flat_metrics() -> dict[str, float]:
    c = card()
    m: dict[str, float] = {k: float(v) for k, v in c["metrics"].items()}
    for cls, v in c["perClass"].items():
        m[f"f1.{cls}"] = float(v["f1"])
    t = c.get("temporal", {})
    for key in ("headOnly", "gru"):
        if key in t:
            m[f"seqMacroF1.{key}"] = float(t[key]["macroF1"])
    for key in ("detectorWithoutHysteresis", "detectorGruWithHysteresis"):
        if key in t:
            m[f"togglesPerMin.{key}"] = float(t[key]["togglesPerMinute"])
    if c.get("fewShot"):
        m["fewShot5.auroc"] = float(c["fewShot"]["auroc"])
        m["fewShot5.f1"] = float(c["fewShot"]["f1"])
    fa = c.get("fridgeAnomaly") or {}
    if "proxyAuroc" in fa:
        m["fridgeAnomaly.proxyAuroc(experimental)"] = float(fa["proxyAuroc"])
    return m
