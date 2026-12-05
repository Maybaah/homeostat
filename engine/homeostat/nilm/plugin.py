import os
from collections import deque
from datetime import datetime, timedelta
from typing import Any

from fastapi import Query

from ..core import PRIORITY_SENSE, Engine
from ..models.core import DataSource, ModelCard, ModuleInfo
from ..models.messages import PowerFrameMessage
from ..models.power import ApplianceEstimate, PowerFrame, PowerHistoryResponse, PowerTruth
from .disaggregator import SAMPLE_S, StreamingDisaggregator, load_card, load_models
from .synth import ActivationLibrary, MainsSynth, canonical

AREA = "nilm"
MODEL_PREFIX = "nilm.seq2point."
SPLICER = "nilm.splicer"
DETECTOR = "nilm.detector"
DEFAULT_ROOMS = {
    "kettle": "kitchen",
    "fridge": "kitchen",
    "microwave": "kitchen",
    "dishwasher": "kitchen",
    "washing_machine": "kitchen",
}
MAX_SAMPLES_PER_TICK = 600
WARMUP_SAMPLES = 120
HISTORY = 3600


def _get(ev: Any, *names: str, default: Any = None) -> Any:
    for n in names:
        v = ev.get(n) if isinstance(ev, dict) else getattr(ev, n, None)
        if v is not None:
            return v
    return default


def reading_watts(payload: Any) -> tuple[float | None, str | None]:
    if _get(payload, "kind") not in (None, "power", "power-meter", "smart-plug"):
        return None, None
    reading = _get(payload, "reading", default=payload)
    w = _get(reading, "watts", "power_w", "powerW", "w")
    return (float(w) if w is not None else None), _get(payload, "device", default=_get(reading, "device"))


def setup(engine: Engine) -> None:
    card = load_card()
    lag = int(os.environ.get("HOMEOSTAT_NILM_LAG", card.get("runtimeMode", "reflect-5").split("-")[-1]))
    models = load_models()
    lib = ActivationLibrary()
    synth = MainsSynth(lib, seed=engine.clock.seed)
    dis = StreamingDisaggregator(models, lag=lag)
    mode_key = f"reflect-{lag}"

    twin_src = DataSource(
        kind="dataset",
        name="UK-DALE house 2 base load + activations",
        note="twin mains: a real base-load day with real appliance activations spliced in at twin events",
    )
    hw_src = DataSource(
        kind="live-hardware", name="power meter", note="mains readings from hardware.reading, 6 s means"
    )
    model_src = DataSource(
        kind="dataset",
        name="seq2point trained on UK-DALE houses 1 and 5",
        note=f"tested on unseen house 2; runtime window centred {lag * SAMPLE_S:.0f} s before the newest reading",
    )

    for app_id, info in card["appliances"].items():
        m = dict(info["metrics"])
        online = info.get("onlineMetrics", {}).get(mode_key)
        if online:
            m.update({"maeWOnline": online["maeW"], "f1Online": online["f1"], "saeOnline": online["sae"]})
        m["lagS"] = lag * SAMPLE_S
        det = info.get("detector")
        if det:
            m.update(
                {
                    k: v
                    for k, v in (
                        ("detectW", det.get("detectW")),
                        ("detectP", det.get("detectP")),
                        ("minOnSamples", det.get("minOnSamples")),
                        ("f1Detector", det.get("testF1AtDetectW", det.get("testF1Detector"))),
                    )
                    if v is not None
                }
            )
        status = info.get("status", "ready")
        engine.register(
            ModuleInfo(
                id=MODEL_PREFIX + app_id,
                area=AREA,
                label=f"seq2point: {info['label']}",
                kind="model",
                description=f"{info['label']} power from the mains total alone (6 s samples, 599-sample window)"
                + (f"; degraded: {info['statusNote']}" if status == "degraded" and info.get("statusNote") else ""),
                status=status,
                source=model_src,
                card=ModelCard(
                    architecture=card["architecture"],
                    params=info["params"],
                    trained_on="UK-DALE " + ", ".join(f"{k} ({v})" for k, v in info["trainedOn"].items()),
                    split=card["split"] + "; tested on " + info["testedOn"],
                    metrics=m,
                    artifact="engine/artifacts/nilm/" + info["artifact"],
                ),
            )
        )
    engine.register(
        ModuleInfo(
            id=SPLICER,
            area=AREA,
            label="Twin mains splicer",
            kind="simulator",
            description=f"Real UK-DALE base-load day + {sum(len(v) for v in lib.activations.values())} "
            "real activations of the five appliances, spliced on twin appliance events",
            status="ready",
            source=twin_src,
        )
    )
    engine.register(
        ModuleInfo(
            id=DETECTOR,
            area=AREA,
            label="Appliance on/off detector",
            kind="algorithm",
            description="Per appliance: on-probability (or power) threshold and minimum-on debounce tuned on "
            "houses 1/5 validation; washer, dishwasher and microwave cannot switch on while the kettle is on; "
            "emits nilm.appliance",
            status="ready",
            source=model_src,
        )
    )

    rooms = dict(DEFAULT_ROOMS)
    splice_refs: dict[str, str] = {}
    records: deque[tuple[datetime, float, dict[str, float]]] = deque(maxlen=dis.capacity)
    history: deque[PowerFrame] = deque(maxlen=HISTORY)
    clock = {"next": None, "published": None}
    hw = {"sum": 0.0, "n": 0, "bucket": None, "device": None}

    def on_appliance(ev: Any) -> None:
        if engine.clock.mode != "twin":
            return
        name = str(_get(ev, "appliance", "id", default=""))
        on = bool(_get(ev, "on", default=True))
        room = _get(ev, "room")
        a = canonical(name)
        if room and a in rooms:
            rooms[a] = room
        hit = synth.switch(
            name,
            on,
            room=room,
            label=_get(ev, "label"),
            nominal_w=_get(ev, "nominal_w", "nominalW"),
            person=_get(ev, "person"),
        )
        if hit and on:
            twin_ref = _get(ev, "trace_id", "traceId") or engine.state.trace_refs.get(f"twin.appliance:{name}")
            r = synth.running.get(hit)
            splice_refs[hit] = engine.trace(
                "sense",
                SPLICER,
                f"{hit.replace('_', ' ')} activation spliced into mains",
                detail=f"real UK-DALE house 2 trace, {len(r.trace) * SAMPLE_S:.0f} s, peak {r.trace.max():.0f} W"
                if r
                else None,
                room=room,
                causes=[twin_ref] if twin_ref else None,
                source=twin_src,
            )
        elif on and not hit:
            engine.trace(
                "sense",
                SPLICER,
                f"{name} added as nominal load",
                room=room,
                detail=f"{_get(ev, 'nominal_w', 'nominalW', default=0)} W rectangle, not in the activation library",
                source=DataSource(
                    kind="synthetic",
                    name="nominal appliance load",
                    note="appliance without real activations; constant nominal watts",
                ),
            )

    def process(samples: list[tuple[datetime, float, dict[str, float] | None]], source: DataSource) -> None:
        if not samples:
            return
        for s in samples:
            records.append((s[0], s[1], s[2] or {}))
        rows = dis.push([s[1] for s in samples])
        for mid in dis.models:
            engine.modules.record(MODEL_PREFIX + mid, dis.latency_ms / max(len(dis.models), 1))
        n = len(samples)
        for i, row in enumerate(rows):
            k = len(records) - n + i - dis.lag
            if k < 0:
                continue
            t, agg, truth = records[k]
            truthful = source.kind != "live-hardware"
            est = [
                ApplianceEstimate(
                    id=e.id,
                    label=dis.models[e.id].label,
                    room=rooms.get(e.id),
                    estimate_w=round(e.watts, 1),
                    truth_w=round(truth.get(e.id, 0.0), 1) if truthful else None,
                    on=e.on,
                    confidence=e.confidence,
                    source=model_src,
                )
                for e in row
            ]
            extra = {a: w for a, w in truth.items() if a not in dis.models}
            for a, w in extra.items():
                est.append(
                    ApplianceEstimate(
                        id=a,
                        label=a.replace("_", " "),
                        estimate_w=0.0,
                        truth_w=round(w, 1),
                        on=False,
                        source=DataSource(
                            kind="synthetic", name="nominal appliance load", note="not disaggregated: no trained model"
                        ),
                    )
                )
            explained = sum(e.estimate_w for e in est)
            frame = PowerFrame(
                t=t.isoformat(timespec="seconds"),
                aggregate_w=round(agg, 1),
                residual_w=round(max(0.0, agg - explained), 1),
                appliances=est,
                truth=PowerTruth(total_w=round(agg, 1), per_appliance={a: round(w, 1) for a, w in truth.items()})
                if truthful
                else None,
                model="seq2point x5 (" + ("zero latency" if dis.lag == 0 else f"{dis.lag * SAMPLE_S:.0f} s lag") + ")",
                source=source,
            )
            history.append(frame)
            for e in row:
                if e.changed:
                    detect(e, frame, t)
        if history and history[-1] is not clock["published"]:
            clock["published"] = history[-1]
            engine.hub.publish(PowerFrameMessage(frame=history[-1]))
            engine.bus.emit("power.frame", history[-1])

    def detect(e, frame: PowerFrame, t: datetime) -> None:
        label = dis.models[e.id].label
        room = rooms.get(e.id)
        causes = [splice_refs[e.id]] if e.on and e.id in splice_refs else None
        tid = engine.trace(
            "infer",
            DETECTOR,
            f"NILM: {label} {'on' if e.on else 'off'} ({e.watts:.0f} W)",
            detail="inferred from the mains aggregate only; twin truth is not an input",
            room=room,
            causes=causes,
            data={
                "appliance": e.id,
                "on": e.on,
                "estimateW": round(e.watts, 1),
                "confidence": e.confidence,
                "aggregateW": frame.aggregate_w,
            },
            source=model_src,
        )
        engine.state.trace_refs[f"nilm:{e.id}"] = tid
        engine.bus.emit(
            "nilm.appliance",
            {
                "appliance": e.id,
                "label": label,
                "room": room,
                "on": e.on,
                "estimate_w": round(e.watts, 1),
                "confidence": e.confidence,
                "t": t.isoformat(timespec="seconds"),
                "trace_id": tid,
            },
        )

    def on_tick(ev: Any) -> None:
        now: datetime = ev.t
        if engine.clock.mode == "hardware":
            flush_hardware(now)
            return
        step = timedelta(seconds=SAMPLE_S)
        nxt = clock["next"]
        if clock.pop("restart", False) or (
            nxt is not None and (nxt > now + step or now - nxt > step * MAX_SAMPLES_PER_TICK)
        ):
            dis.reset()
            records.clear()
            nxt = None
        backfill_until = None
        if nxt is None:
            nxt = now - step * WARMUP_SAMPLES
            backfill_until = now - step
        samples = []
        while nxt <= now:
            agg, truth = synth.step(nxt, splice=backfill_until is None or nxt > backfill_until)
            samples.append((nxt, agg, truth))
            nxt += step
        clock["next"] = nxt
        process(samples, twin_src)

    def on_reading(payload: Any) -> None:
        w, device = reading_watts(payload)
        if w is None:
            return
        ts = _get(_get(payload, "reading", default={}), "t") or _get(payload, "t")
        try:
            now = datetime.fromisoformat(str(ts)).replace(tzinfo=None) if ts else engine.clock.now()
        except ValueError:
            now = engine.clock.now()
        bucket = int(now.timestamp() // SAMPLE_S)
        if hw["bucket"] is not None and bucket != hw["bucket"]:
            flush_hardware(now)
        hw["bucket"] = bucket
        hw["sum"] += w
        hw["n"] += 1
        hw["device"] = device

    def flush_hardware(now: datetime) -> None:
        if hw["n"] == 0 or hw["bucket"] is None or int(now.timestamp() // SAMPLE_S) == hw["bucket"]:
            return
        t = datetime.fromtimestamp(hw["bucket"] * SAMPLE_S, tz=now.tzinfo)
        mean = hw["sum"] / hw["n"]
        hw.update({"sum": 0.0, "n": 0, "bucket": None})
        process(
            [(t, mean, None)],
            DataSource(kind="live-hardware", name=f"power meter {hw['device'] or ''}".strip(), note=hw_src.note),
        )

    engine.bus.on("twin.appliance", on_appliance, priority=PRIORITY_SENSE)
    engine.bus.on("tick", on_tick, priority=PRIORITY_SENSE)
    engine.bus.on("twin.reset", lambda _: clock.update(restart=True))
    engine.bus.on("hardware.reading", on_reading, priority=PRIORITY_SENSE)
    engine.provide("nilm", dis)

    r = engine.router("power")

    @r.get("/history", response_model=PowerHistoryResponse)
    def power_history(limit: int = Query(300, ge=1, le=HISTORY), since: str | None = None) -> PowerHistoryResponse:
        frames = list(history)
        if since:
            frames = [f for f in frames if f.t > since]
        return PowerHistoryResponse(frames=frames[-limit:])

    @r.get("/card")
    def power_card() -> dict:
        return card
