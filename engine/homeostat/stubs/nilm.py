from collections import deque

from fastapi import Query

from ..core import Engine
from ..models.messages import PowerFrameMessage
from ..models.power import KNOWN_APPLIANCES, ApplianceEstimate, PowerFrame, PowerHistoryResponse, PowerTruth
from ._common import register_stub, rng_for

AREA = "nilm"
MODULE = "nilm.stub"
STANDBY_W = 110.0


def setup(engine: Engine) -> None:
    source = register_stub(
        engine,
        AREA,
        MODULE,
        "NILM disaggregation",
        "Per-appliance estimate from the mains total (placeholder for seq2point).",
        "estimate = twin truth with noise, no disaggregation model",
        kind="model",
    )
    rng = rng_for(engine, AREA)
    running: dict[str, dict] = {}
    history: deque[PowerFrame] = deque(maxlen=900)

    def on_appliance(ev: dict) -> None:
        if ev.get("on"):
            running[ev["appliance"]] = ev
        else:
            running.pop(ev["appliance"], None)

    engine.bus.on("twin.appliance", on_appliance)

    def frame() -> None:
        with engine.modules.timed(MODULE):
            per: dict[str, float] = {}
            fridge_on = (engine.clock.minute_of_day // 20) % 2 == 0
            per["fridge"] = 85.0 + rng.normal(0, 3) if fridge_on else 2.0
            for aid, ev in running.items():
                if aid == "fridge":
                    continue
                per[aid] = float(ev.get("nominal_w", 100.0)) * (1 + rng.normal(0, 0.02))
            total = STANDBY_W + sum(per.values()) + rng.normal(0, 8)
            estimates = []
            ids = list(dict.fromkeys([*KNOWN_APPLIANCES, *per]))
            for aid in ids:
                truth = per.get(aid, 0.0)
                est = (
                    max(0.0, truth * (1 + rng.normal(0, 0.08)) + rng.normal(0, 5))
                    if truth > 0
                    else max(0.0, rng.normal(0, 4))
                )
                ev = running.get(aid, {})
                estimates.append(
                    ApplianceEstimate(
                        id=aid,
                        label=ev.get("label", aid.replace("_", " ")),
                        room=ev.get("room"),
                        estimate_w=round(est, 1),
                        truth_w=round(truth, 1),
                        on=est > 20,
                        confidence=0.7 if truth > 0 else 0.9,
                        source=source,
                    )
                )
            explained = sum(e.estimate_w for e in estimates)
        f = PowerFrame(
            t=engine.clock.iso(),
            aggregate_w=round(total, 1),
            residual_w=round(max(0.0, total - explained), 1),
            appliances=estimates,
            truth=PowerTruth(
                total_w=round(STANDBY_W + sum(per.values()), 1), per_appliance={k: round(v, 1) for k, v in per.items()}
            ),
            model=MODULE,
            source=source,
        )
        history.append(f)
        engine.hub.publish(PowerFrameMessage(frame=f))
        engine.bus.emit("power.frame", f)

    engine.every(1.0, frame)

    r = engine.router("power")

    @r.get("/history", response_model=PowerHistoryResponse)
    def power_history(limit: int = Query(300, ge=1, le=900)) -> PowerHistoryResponse:
        return PowerHistoryResponse(frames=list(history)[-limit:])
