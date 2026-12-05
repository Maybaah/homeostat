from ..core import PRIORITY_FUSE, Engine, TickEvent
from ..models.presence import (
    SENSING_METHODS,
    ActivityBelief,
    BeliefsResponse,
    HeadingTo,
    MethodPosterior,
    MethodsResponse,
    PatchMethodsRequest,
    PresenceBelief,
)
from ..twin.house import AWAY
from ._common import register_stub, rng_for

AREA = "presence"
MODULE = "presence.stub"
PEAK = {"ble": 0.7, "thermal": 0.8, "motion": 0.65, "csi": 0.75, "nilm": 0.5, "audio": 0.5}
WEIGHT = {"ble": 1.0, "thermal": 0.8, "motion": 0.6, "csi": 0.9, "nilm": 0.3, "audio": 0.3}
INPUT_METHOD = {
    "ble": "ble",
    "thermal": "thermal",
    "motion": "motion",
    "csi": "csi",
    "power": "nilm",
    "microphone": "audio",
}


def method_rooms(engine: Engine) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {m: set() for m in SENSING_METHODS}
    for i in engine.state.inputs.values():
        m = i.method or INPUT_METHOD.get(i.kind)
        if m in out:
            out[m].add(i.room)
    return out


def setup(engine: Engine) -> None:
    register_stub(
        engine,
        AREA,
        MODULE,
        "Presence fusion",
        "Per-person room belief from enabled sensing methods (placeholder until the HMM fusion lands).",
        "noisy copy of twin ground truth, not a fusion model",
    )
    rng = rng_for(engine, AREA)
    last_room: dict[str, str] = {}

    def on_tick(ev: TickEvent) -> None:
        if ev.n % 2 or not engine.state.rooms:
            return
        with engine.modules.timed(MODULE):
            rooms = [*sorted(engine.state.rooms), AWAY]
            sensors = method_rooms(engine)
            twin = engine.service("twin")
            beliefs: list[PresenceBelief] = []
            for pid, truth in sorted(engine.state.truth.items()):
                per: dict[str, MethodPosterior] = {}
                fused = {r: 1.0 for r in rooms}
                for m in SENSING_METHODS:
                    covered = sensors[m] & set(rooms)
                    if not covered:
                        continue
                    if truth.room in covered:
                        peak = min(0.97, max(0.3, PEAK[m] + rng.normal(0, 0.08)))
                        probs = {r: (peak if r == truth.room else (1 - peak) / max(1, len(rooms) - 1)) for r in rooms}
                    else:
                        free = [r for r in rooms if r not in covered]
                        probs = {
                            r: (0.9 / len(free) if r in free else 0.1 / max(1, len(rooms) - len(free))) for r in rooms
                        }
                    total = sum(probs.values())
                    probs = {r: round(p / total, 4) for r, p in probs.items()}
                    enabled = engine.state.methods.get(m, True)
                    per[m] = MethodPosterior(probs=probs, weight=WEIGHT[m], enabled=enabled)
                    if enabled:
                        for r in rooms:
                            fused[r] *= probs[r] ** WEIGHT[m]
                total = sum(fused.values())
                probs = {r: round(v / total, 4) for r, v in fused.items()}
                best = max(probs, key=lambda r: probs[r])
                room = best if any(p.enabled for p in per.values()) else "unknown"
                heading = None
                if twin is not None and engine.state.edges and room not in ("unknown", AWAY):
                    nxt = twin.next_room(pid)
                    if nxt and nxt[0] != room:
                        heading = HeadingTo(room=nxt[0], prob=0.6, eta_s=round(nxt[1], 1))
                activity = None
                via = next((m for m in ("csi", "nilm", "audio") if m in per and per[m].enabled), None)
                if via and room == truth.room:
                    activity = ActivityBelief(label=truth.activity, confidence=0.7, via=via)  # type: ignore[arg-type]
                beliefs.append(
                    PresenceBelief(
                        person=pid,
                        room=room,
                        probs=probs,
                        per_method=per,
                        heading_to=heading,
                        activity=activity,
                        truth_room=truth.room,
                    )
                )
                if last_room.get(pid) != room:
                    last_room[pid] = room
                    cause = engine.state.trace_refs.get(f"twin:{pid}")
                    tid = engine.trace(
                        "fuse",
                        MODULE,
                        f"{pid} believed in {room}",
                        person=pid,
                        room=room,
                        causes=[cause] if cause else None,
                        data={"prob": probs.get(room, 0.0), "methods": sorted(per)},
                    )
                    engine.state.trace_refs[f"presence:{pid}"] = tid
            engine.state.set_beliefs(beliefs)

    engine.bus.on("tick", on_tick, priority=PRIORITY_FUSE)

    r = engine.router("presence")

    @r.get("/beliefs", response_model=BeliefsResponse)
    def beliefs() -> BeliefsResponse:
        return BeliefsResponse(beliefs=list(engine.state.beliefs.values()))

    @r.get("/methods", response_model=MethodsResponse)
    def methods() -> MethodsResponse:
        return MethodsResponse(methods=dict(engine.state.methods))  # type: ignore[arg-type]

    @r.patch("/methods", response_model=MethodsResponse)
    def patch_methods(body: PatchMethodsRequest) -> MethodsResponse:
        return MethodsResponse(methods=engine.state.set_methods(body.methods))  # type: ignore[arg-type]
