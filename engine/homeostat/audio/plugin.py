import asyncio
import time
from typing import Any

from fastapi import HTTPException

from ..core import PRIORITY_SENSE, Engine
from ..models.audio import (
    AudioClassesResponse,
    AudioEvent,
    AudioEventRequest,
    AudioEventResponse,
    AudioEventSource,
    AudioNode,
    AudioNodeHeartbeat,
    AudioNodesResponse,
    LabelScore,
)
from ..models.core import DataSource, ModelCard, ModuleInfo
from ..models.messages import AudioEventMessage, HardwareMessage
from .classes import card, class_table, flat_metrics, home_event, resolve, twin_clips
from .fusion import Detection, Fuser, Group, NodeRegistry

AREA = "audio"
MODEL = "audio.home-head"
REPLAY = "audio.twin-replay"
FUSION = "audio.fusion"
DEDUP_S = 3.0
HOME = "*"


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
    node_src = DataSource(
        kind="browser",
        name="microphone node (a phone or laptop running /node)",
        note="each node classifies on the device; only label, confidence and loudness reach the engine",
    )
    engine.register(
        ModuleInfo(
            id=FUSION,
            area=AREA,
            label="Multi-microphone fusion",
            kind="algorithm",
            status="ready",
            source=node_src,
            description=(
                "Keeps a registry of live microphone nodes. When several nodes report the same sound within "
                "1.5 s they become one audio event in the room with the highest confidence x 10^(levelDb/40); "
                "the fused confidence is a noisy-or capped at 0.99."
            ),
        )
    )
    state: dict[str, Any] = {"n": 0, "rot": {}, "last": {}}
    nodes = NodeRegistry()
    fuser = Fuser()
    waiting: dict[int, asyncio.Event] = {}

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
        sources: list[AudioEventSource] | None = None,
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
            sources=sources,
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

    def room_of(body_room: str | None, device: str | None) -> str:
        room = body_room if body_room in engine.state.rooms else None
        return (
            room
            or _room_of_device(engine, device)
            or engine.focus_room
            or _room_of_people(engine)
            or body_room
            or "unknown"
        )

    def single(
        body: BrowserAudioEventRequest,
        cls: str | None,
        room: str,
        sources: list[AudioEventSource] | None = None,
        causes: list[str] | None = None,
    ) -> AudioEventResponse:
        key = (cls or body.label, room)
        prev = state["last"].get(key)
        now = time.monotonic()
        if prev and now - prev[0] < DEDUP_S:
            return AudioEventResponse(event=prev[1], trace_id=prev[2])
        data: dict[str, Any] = {"device": body.device} if body.device else {}
        if body.node_id:
            data["nodeId"] = body.node_id
        event, tid = publish(
            cls,
            body.label,
            room,
            max(0.0, min(1.0, body.confidence)),
            "browser",
            browser_src,
            body.topk,
            body.few_shot,
            causes,
            data,
            sources,
        )
        state["last"][key] = (now, event, tid)
        return AudioEventResponse(event=event, trace_id=tid)

    def source_of(d: Detection) -> AudioEventSource:
        return AudioEventSource(
            node_id=d.node_id,
            node_name=d.node_name,
            room=d.room,
            confidence=round(d.confidence, 3),
            level_db=None if d.level_db is None else round(d.level_db, 1),
        )

    def node_room(node_id: str, body_room: str | None) -> str:
        reg = engine.service("hardware.registry")
        dev = reg.get(node_id) if reg is not None else None
        return dev.room if dev is not None and dev.room else room_of(body_room, None)

    def touch_device(node_id: str, iso: str, reading: dict[str, Any]) -> None:
        reg = engine.service("hardware.registry")
        dev = reg.get(node_id) if reg is not None else None
        if dev is not None and reg.touch(dev, iso, reading):
            engine.hub.publish(HardwareMessage(devices=reg.all()))

    def finish(group: Group) -> tuple[AudioEvent, str]:
        w = group.winner()
        conf = group.confidence()
        ranked = sorted(group.detections, key=lambda d: d.score, reverse=True)
        sources = [source_of(d) for d in ranked]
        causes = [d.trace_id for d in ranked if d.trace_id]
        if len(ranked) > 1:
            names = ", ".join(f"{d.node_name} ({d.room})" for d in ranked)
            fid = engine.trace(
                "fuse",
                FUSION,
                f"{len(ranked)} microphones heard {group.key}: {w.room} is loudest",
                detail=f"merged {names} into one event; fused confidence {conf:.2f}",
                room=w.room,
                causes=causes,
                source=node_src,
                data={
                    "key": group.key,
                    "room": w.room,
                    "confidence": round(conf, 3),
                    "sources": [s.wire() for s in sources],
                    "scores": {d.node_id: round(d.score, 4) for d in ranked},
                },
            )
            causes = [fid]
        event, tid = publish(
            w.class_id,
            w.label,
            w.room,
            conf,
            "browser",
            browser_src,
            w.extra.get("topk"),
            w.extra.get("fewShot"),
            causes,
            {"nodes": len(ranked)},
            sources,
        )
        now = time.monotonic()
        state["last"][(group.key, HOME)] = (now, event, tid)
        state["last"][(group.key, w.room)] = (now, event, tid)
        return event, tid

    @r.post("/event", response_model=AudioEventResponse)
    async def post_event(body: BrowserAudioEventRequest) -> AudioEventResponse:
        cls = None if body.few_shot else resolve(body.class_id or body.label)
        if not body.node_id:
            return single(body, cls, room_of(body.room, body.device))
        room = node_room(body.node_id, body.room)
        now = time.monotonic()
        iso = engine.clock.iso()
        conf = max(0.0, min(1.0, body.confidence))
        name = (body.node_name or body.node_id)[:60]
        key = cls or body.label
        node = nodes.touch(body.node_id, name, room, now, iso, body.level_db)
        node.last_label, node.last_confidence, node.last_heard = key, round(conf, 3), iso
        touch_device(body.node_id, iso, {"label": key, "confidence": round(conf, 3), "levelDb": body.level_db})
        sense = engine.trace(
            "sense",
            FUSION,
            f"{name} heard {key} in {room}",
            room=room,
            source=node_src,
            data={"nodeId": body.node_id, "confidence": round(conf, 3), "levelDb": body.level_db, "t": body.t},
        )
        det = Detection(
            body.node_id, name, room, body.label, cls, conf, body.level_db, sense,
            {"topk": body.topk, "fewShot": body.few_shot},
        )
        if len(nodes.live(now)) <= 1 and key not in fuser.open:
            return single(body, cls, room, [source_of(det)], [sense])
        prev = state["last"].get((key, HOME))
        if prev and now - prev[0] < DEDUP_S:
            return AudioEventResponse(event=prev[1], trace_id=prev[2])
        group, new = fuser.offer(key, det, now)
        if new:
            done = waiting[id(group)] = asyncio.Event()
            try:
                await asyncio.sleep(fuser.window_s)
                fuser.close(group)
                group.result = finish(group)
            finally:
                waiting.pop(id(group), None)
                done.set()
        elif (ev := waiting.get(id(group))) is not None:
            await ev.wait()
        if group.result is None:
            raise HTTPException(503, "fusion window closed without an event")
        return AudioEventResponse(event=group.result[0], trace_id=group.result[1])

    @r.post("/nodes/heartbeat", response_model=AudioNodesResponse)
    def heartbeat(body: AudioNodeHeartbeat) -> AudioNodesResponse:
        now = time.monotonic()
        if body.listening is False:
            nodes.nodes.pop(body.node_id, None)
        else:
            iso = engine.clock.iso()
            room = node_room(body.node_id, body.room)
            nodes.touch(body.node_id, (body.node_name or body.node_id)[:60], room, now, iso, body.level_db)
            touch_device(body.node_id, iso, {"levelDb": body.level_db})
        return list_nodes()

    @r.get("/nodes", response_model=AudioNodesResponse)
    def list_nodes() -> AudioNodesResponse:
        live = nodes.live(time.monotonic())
        return AudioNodesResponse(
            nodes=[
                AudioNode(
                    node_id=n.node_id,
                    node_name=n.node_name,
                    room=n.room,
                    last_seen=n.last_seen,
                    level_db=None if n.level_db is None else round(n.level_db, 1),
                    last_label=n.last_label,
                    last_confidence=n.last_confidence,
                    last_heard=n.last_heard,
                )
                for n in sorted(live, key=lambda n: n.node_name)
            ],
            window_s=fuser.window_s,
            stale_s=nodes.stale_s,
        )
