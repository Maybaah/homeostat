from ..core import Engine
from ..models.audio import (
    AudioClass,
    AudioClassesResponse,
    AudioEvent,
    AudioEventRequest,
    AudioEventResponse,
    HomeEvent,
    LabelScore,
)
from ..models.core import DataSource
from ..models.messages import AudioEventMessage
from ._common import register_stub, rng_for, room_of

AREA = "audio"
MODULE = "audio.stub"
CLASSES = [
    AudioClass(id="running_water", label="Running water / leak", home_event="leak", severity="alert"),
    AudioClass(id="dripping", label="Dripping tap", home_event="drip", severity="warning"),
    AudioClass(id="kettle", label="Kettle boiling", home_event="kettle", severity="info"),
    AudioClass(id="door_slam", label="Door slam", home_event="door", severity="info"),
    AudioClass(id="impact", label="Impact / possible fall", home_event="fall", severity="alert"),
    AudioClass(id="washing_machine", label="Washing machine running", home_event="washing", severity="info"),
    AudioClass(id="washing_done", label="Washing machine finished", home_event="washing_done", severity="info"),
    AudioClass(id="fridge_hum", label="Fridge compressor hum", home_event="fridge", severity="info"),
    AudioClass(id="glass_break", label="Glass break", home_event="glass", severity="alert"),
    AudioClass(id="smoke_alarm", label="Smoke alarm", home_event="smoke", severity="alert"),
    AudioClass(id="speech", label="Speech (ignored)", home_event="speech", severity="info"),
    AudioClass(id="other", label="Silence / other", home_event="other", severity="info"),
]
BY_ID = {c.id: c for c in CLASSES}
ALIASES = {
    "water": "running_water",
    "leak": "running_water",
    "tap": "running_water",
    "fall": "impact",
    "kettle_boil": "kettle",
    "door": "door_slam",
    "washing": "washing_machine",
    "glass": "glass_break",
    "smoke": "smoke_alarm",
}


def home_event(label: str, room: str) -> HomeEvent | None:
    c = BY_ID.get(label)
    if c is None or c.home_event is None:
        return None
    msg = {"leak": f"WATER LEAK · {room}", "fall": f"impact / possible fall · {room}"}.get(
        c.home_event, f"{c.label} · {room}"
    )
    return HomeEvent(kind=c.home_event, severity=c.severity, message=msg)


def setup(engine: Engine) -> None:
    source = register_stub(
        engine,
        AREA,
        MODULE,
        "Home sound events",
        "Maps twin sound events and browser classifier reports to home events.",
        "twin sound events relabelled with a random confidence; no audio model in the engine",
    )
    rng = rng_for(engine, AREA)
    counter = {"n": 0}

    def emit(
        label: str,
        room: str,
        confidence: float,
        origin: str,
        src: DataSource,
        topk: list[LabelScore] | None = None,
        few_shot: bool | None = None,
        causes: list[str] | None = None,
    ) -> tuple[AudioEvent, str]:
        counter["n"] += 1
        label = ALIASES.get(label, label)
        event = AudioEvent(
            id=f"aud-{counter['n']}",
            t=engine.clock.iso(),
            room=room,
            label=label,
            confidence=round(confidence, 3),
            origin=origin,
            home_event=home_event(label, room),  # type: ignore[arg-type]
            topk=topk,
            few_shot=few_shot,
            source=src,
        )
        severity = event.home_event.severity if event.home_event else "info"
        tid = engine.trace(
            "infer",
            MODULE,
            f"heard {label} in {room} ({confidence:.2f})",
            room=room,
            causes=causes,
            source=src,
            data={"label": label, "confidence": event.confidence, "severity": severity},
        )
        engine.modules.record(MODULE, 0.1)
        engine.hub.publish(AudioEventMessage(event=event))
        engine.bus.emit("audio.event", event)
        return event, tid

    def on_sound(ev: dict) -> None:
        conf = float(min(0.99, max(0.5, 0.88 + rng.normal(0, 0.05))))
        emit(
            ev.get("sound", "other"),
            ev.get("room", "unknown"),
            conf,
            "twin",
            source,
            causes=[ev["trace_id"]] if ev.get("trace_id") else None,
        )

    engine.bus.on("twin.sound", on_sound)

    r = engine.router("audio")

    @r.get("/classes", response_model=AudioClassesResponse)
    def classes() -> AudioClassesResponse:
        return AudioClassesResponse(classes=CLASSES, model=MODULE)

    @r.post("/event", response_model=AudioEventResponse)
    def post_event(body: AudioEventRequest) -> AudioEventResponse:
        room = body.room or room_of(engine, next(iter(engine.state.people), "")) or "unknown"
        src = DataSource(kind="browser", name="browser sound classifier", note="label reported by the page")
        event, tid = emit(body.label, room, body.confidence, "browser", src, body.topk, body.few_shot)
        return AudioEventResponse(event=event, trace_id=tid)
