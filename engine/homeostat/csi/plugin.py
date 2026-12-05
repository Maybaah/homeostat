from fastapi import HTTPException

from ..core import Engine
from ..models.core import ModuleInfo
from ..models.csi import CsiInferRequest, CsiInferResponse, CsiSamplesResponse
from ..models.messages import CsiWindowMessage
from .runtime import POSE_SOURCE, default_runtime
from .service import SPLICER, CsiService

AREA = "csi"


def register_modules(engine: Engine, svc: CsiService) -> None:
    rt = svc.rt
    labels = {
        "activity_ntufi": ("CSI activity (NTU-Fi)", "Box, circle, clean, fall, run, walk from a 3x114-subcarrier link"),
        "activity_uthar": ("CSI activity (UT-HAR)", "Lie down, fall, walk, pick up, run, sit down, stand up"),
        "presence_wallhack": ("CSI presence", "Empty vs occupied room from an ESP32 link"),
    }
    for name, (label, desc) in labels.items():
        engine.register(
            ModuleInfo(
                id=f"csi.{name}",
                area=AREA,
                label=label,
                kind="model",
                description=f"{desc}; ONNX Runtime on spliced real recordings",
                status="ready",
                source=rt.model_source(name),
                card=rt.model_card(name),
            )
        )
    engine.register(
        ModuleInfo(
            id="csi.breathing",
            area=AREA,
            label="CSI breathing rate",
            kind="algorithm",
            description="Band-pass 0.1-0.5 Hz + spectral peak on CSI amplitude; confidence from peak prominence",
            status="ready" if rt.breathing_ready() else "degraded",
            source=rt.model_source("breathing"),
            card=rt.model_card("breathing"),
        )
    )
    if rt.model_card("pose") is not None:
        engine.register(
            ModuleInfo(
                id="csi.pose_mmfi",
                area=AREA,
                label="CSI pose (MM-Fi)",
                kind="model",
                description="17 keypoints regressed from each CSI frame of an MM-Fi-format link (3x114 subcarriers)",
                status="ready" if rt.pose_beats_baseline() else "degraded",
                source=rt.model_source("pose_mmfi"),
                card=rt.model_card("pose"),
            )
        )
    engine.register(
        ModuleInfo(
            id="csi.pose_prior",
            area=AREA,
            label="CSI pose prior",
            kind="algorithm",
            description=(
                "Per-activity pose prior animated from the predicted class, for links whose CSI format the "
                "MM-Fi pose model does not accept"
            ),
            status="degraded",
            source=POSE_SOURCE,
        )
    )
    engine.register(
        ModuleInfo(
            id=SPLICER,
            area=AREA,
            label="CSI recording splicer",
            kind="simulator",
            description="Splices a real recording of the twin activity into each room's CSI link",
            status="ready",
            source=CsiService.splicer_source(),
        )
    )


def setup(engine: Engine) -> None:
    svc = CsiService(engine, default_runtime())
    register_modules(engine, svc)
    engine.provide("csi", svc)
    engine.bus.on("twin.activity", svc.on_activity)

    def publish() -> None:
        if engine.clock.mode != "twin":
            return
        w = svc.step()
        if w is not None:
            engine.hub.publish(CsiWindowMessage(window=w))
            engine.bus.emit("csi.window", w)

    engine.every(1.0, publish)

    r = engine.router("csi")

    @r.get("/samples", response_model=CsiSamplesResponse)
    def list_samples() -> CsiSamplesResponse:
        return CsiSamplesResponse(samples=[svc.rt.describe(s) for s in svc.rt.samples], activities=svc.rt.activities())

    @r.post("/infer", response_model=CsiInferResponse)
    def infer(body: CsiInferRequest) -> CsiInferResponse:
        try:
            w = svc.infer_request(body.sample_id, body.room, body.activity)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
        engine.hub.publish(CsiWindowMessage(window=w))
        return CsiInferResponse(window=w)
