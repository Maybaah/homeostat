import time
from typing import Any

from ..core import PRIORITY_SENSE, Engine
from ..models.audio import AudioClassesResponse, AudioEvent, AudioEventRequest, AudioEventResponse, LabelScore
from ..models.core import DataSource, ModelCard, ModuleInfo
from ..models.messages import AudioEventMessage
from .classes import card, class_table, flat_metrics, home_event, resolve, twin_clips

AREA = "audio"
MODEL = "audio.home-head"
REPLAY = "audio.twin-replay"
DEDUP_S = 3.0


class BrowserAudioEventRequest(AudioEventRequest):
    device: str | None = None
    class_id: str | None = None


def _room_of_device(engine: Engine, device: str | None) -> str | None:
    inputs = list(engine.state.inputs.values())
    if device:
        for i in inputs:
            if device in (i.id, i.device):
                return i.room
    mics = [i for i in inputs if i.kind == "microphone" or i.method == "audio"]
    return mics[0].room if len(mics) == 1 else None


def _room_of_people(engine: Engine) -> str | None:
    for person in engine.state.people:
        b = engine.state.beliefs.get(person)
        if b and b.room in engine.state.rooms:
            return b.room
    return None


def setup(engine: Engine) -> None:
    c = card()
    browser_src = DataSource(
        kind="browser",
        name="in-browser YAMNet + home-event head",
        note="inference runs in the page (ONNX Runtime Web); only label + confidence reach the engine",
    )
    engine.register(
        ModuleInfo(
            id=MODEL,
            area=AREA,
            label="Home sound events (YAMNet + head)",
            kind="model",
            description=(
                "Browser microphone -> log-mel -> YAMNet -> home-event head + GRU smoother with "
                "thresholds/hysteresis. "
                "The engine receives only {label, confidence} and maps it to a home event in a room."
            ),
            status="ready",
            source=DataSource(
                kind="dataset",
                name=c["trainedOn"],
                note="trained in ml/audio on clip-disjoint splits; held-out metrics",
            ),
            card=ModelCard(
                architecture=c["architecture"],
                params=c["params"] + c.get("temporalParams", 0),
                trained_on=c["trainedOn"],
                split=c["split"],
                metrics=flat_metrics(),
                artifact=c["artifact"],
            ),
        )
    )
    clips = twin_clips().get("classes", {})
    engine.register(
        ModuleInfo(
            id=REPLAY,
            area=AREA,
            label="Twin sound replay",
            kind="simulator",
            description=(
                "Twin sound events replay the genuine model output computed offline on held-out dataset "
                "clips (hits and misses)."
            ),
            status="ready" if clips else "degraded",
            source=DataSource(
                kind="dataset",
                name="FSD50K eval / ESC-50 fold 5 clips + exported model",
                note="engine/artifacts/audio/twin_clips.json, produced by ml/audio/export_runtime.py",
            ),
        )
    )
    state: dict[str, Any] = {"n": 0, "rot": {}, "last": {}}

    def publish(
        class_id: str | None,
        label: str,
        room: str,
        confidence: float,
        origin: str,
        src: DataSource,
        topk: list[LabelScore] | None,
        few_shot: bool | None,
        causes: list[str] | None,
        data: dict[str, Any],
    ) -> tuple[AudioEvent, str]:
        t0 = time.perf_counter()
        state["n"] += 1
        he = home_event(class_id, label, room, confidence, bool(few_shot))
        event = AudioEvent(
            id=f"aud-{state['n']}",
            t=engine.clock.iso(),
            room=room,
            label=class_id or label,
            confidence=round(confidence, 3),
            origin=origin,
            home_event=he,
            topk=topk,
            few_shot=few_shot,
            source=src,
        )
        tid = engine.trace(
            "infer",
            MODEL,
            he.message,
            room=room,
            causes=causes,
            source=src,
            data={
                "label": event.label,
                "confidence": event.confidence,
                "severity": he.severity,
                "homeEvent": he.kind,
                **data,
            },
        )
        engine.modules.record(MODEL if origin == "browser" else REPLAY, (time.perf_counter() - t0) * 1000)
        engine.hub.publish(AudioEventMessage(event=event))
        engine.bus.emit("audio.event", event)
        return event, tid

    def on_sound(ev: dict) -> None:
        sound = str(ev.get("sound", "other"))
        room = str(ev.get("room") or "unknown")
        cls = resolve(sound)
        causes = [ev["trace_id"]] if ev.get("trace_id") else None
        pool = clips.get(cls or "", [])
        if not pool:
            engine.trace(
                "infer",
                REPLAY,
                f"no dataset clip for twin sound '{sound}'",
                room=room,
                causes=causes,
                source=DataSource(kind="synthetic", name="twin sound without clip", note="no audio event emitted"),
                data={"sound": sound},
            )
            return
        i = state["rot"].get(cls, 0)
        state["rot"][cls] = i + 1
        clip = pool[i % len(pool)]
        src = DataSource(
            kind="dataset",
            name=f"{clip['source']} clip {clip['freesoundId']} ({clip['license']})",
            note=f"genuine offline output of the exported pipeline; twin truth: {cls}",
        )
        data = {"clip": clip["clip"], "truth": cls, "hit": clip["hit"]}
        if not clip["detections"]:
            engine.trace(
                "infer",
                REPLAY,
                f"twin played {cls} in {room}: model heard nothing above threshold",
                room=room,
                causes=causes,
                source=src,
                data=data,
            )
            return
        for d in clip["detections"][:2]:
            topk = [LabelScore(label=k["label"], confidence=k["confidence"]) for k in d["topK"]]
            publish(d["classId"], d["label"], room, d["confidence"], "twin", src, topk, None, causes, data)

    engine.bus.on("twin.sound", on_sound, priority=PRIORITY_SENSE)

    r = engine.router("audio")

    @r.get("/classes", response_model=AudioClassesResponse)
    def classes() -> AudioClassesResponse:
        return AudioClassesResponse(classes=class_table(), model=MODEL)

    @r.get("/card")
    def model_card() -> dict[str, Any]:
        return card()

    @r.get("/twin-clips")
    def replay_clips() -> dict[str, Any]:
        return {
            cls: [
                {
                    "clip": x["clip"],
                    "hit": x["hit"],
                    "license": x["license"],
                    "detections": [d["classId"] for d in x["detections"]],
                }
                for x in items
            ]
            for cls, items in clips.items()
        }

    @r.post("/event", response_model=AudioEventResponse)
    def post_event(body: BrowserAudioEventRequest) -> AudioEventResponse:
        room = body.room if body.room in engine.state.rooms else None
        room = (
            room
            or _room_of_device(engine, body.device)
            or engine.focus_room
            or _room_of_people(engine)
            or body.room
            or "unknown"
        )
        cls = None if body.few_shot else resolve(body.class_id or body.label)
        key = (cls or body.label, room)
        prev = state["last"].get(key)
        now = time.monotonic()
        if prev and now - prev[0] < DEDUP_S:
            return AudioEventResponse(event=prev[1], trace_id=prev[2])
        event, tid = publish(
            cls,
            body.label,
            room,
            max(0.0, min(1.0, body.confidence)),
            "browser",
            browser_src,
            body.topk,
            body.few_shot,
            None,
            {"device": body.device} if body.device else {},
        )
        state["last"][key] = (now, event, tid)
        return AudioEventResponse(event=event, trace_id=tid)
