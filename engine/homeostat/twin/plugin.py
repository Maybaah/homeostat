from datetime import timedelta

from ..core import PRIORITY_TWIN, Engine
from ..models.core import ModuleInfo
from ..models.twin import (
    PersonSchedule,
    ScenariosResponse,
    ScheduleSegment,
    TwinControlRequest,
    TwinControlResponse,
    TwinMoveRequest,
    TwinMoveResponse,
    TwinScheduleResponse,
    TwinStateResponse,
    TwinTriggerRequest,
    TwinTriggerResponse,
)
from .scenarios import SCENARIOS, apply_scenario
from .sim import MODULE, SOURCE, Twin

AREA = "twin"


def setup(engine: Engine) -> None:
    twin = Twin(engine)
    engine.provide("twin", twin)
    engine.register(
        ModuleInfo(
            id=MODULE,
            area=AREA,
            label="Digital twin",
            kind="simulator",
            description="UK two-floor terrace, Ava, Ben and Cleo on a seeded weekday activity chain; emits ground "
            "truth, appliance, water and sound events, and simple room physics.",
            status="ready",
            source=SOURCE,
        )
    )
    for person in twin.default_people():
        if person.id not in engine.state.people:
            engine.state.add_person(person)
    engine.bus.on("tick", twin.on_tick, priority=PRIORITY_TWIN)
    engine.on_startup(twin.resync)

    r = engine.router("twin")

    @r.post("/control", response_model=TwinControlResponse)
    def control(body: TwinControlRequest) -> TwinControlResponse:
        clock = engine.clock
        info = None
        if body.action == "play":
            clock.play()
        elif body.action == "pause":
            clock.pause()
        elif body.action == "speed":
            if body.speed is None:
                raise ValueError("speed is required")
            clock.set_speed(body.speed)
        elif body.action == "seek":
            if not body.t:
                raise ValueError("t is required (HH:MM or ISO)")
            clock.seek(body.t)
            twin.resync()
        elif body.action == "scenario":
            if not body.scenario:
                raise ValueError("scenario is required")
            info = apply_scenario(twin, body.scenario)
        elif body.action == "reset":
            twin.reset(body.seed)
            clock.seek("06:30")
            twin.resync()
        if body.action in ("seek", "scenario", "reset"):
            engine.bus.emit("twin.jump", {"reason": body.action, "scenario": body.scenario, "t": clock.iso()})
        engine.request_snapshot()
        return TwinControlResponse(clock=clock.state(), scenario=info)

    @r.post("/move", response_model=TwinMoveResponse)
    def move(body: TwinMoveRequest) -> TwinMoveResponse:
        truth = twin.move(body.person, body.room)
        engine.bus.emit("twin.moved", {"person": body.person})
        return TwinMoveResponse(truth=truth)

    @r.post("/trigger", response_model=TwinTriggerResponse)
    def trigger(body: TwinTriggerRequest) -> TwinTriggerResponse:
        tid = twin.trigger(
            body.kind,
            room=body.room,
            person=body.person,
            appliance=body.appliance,
            sound=body.sound,
            on=body.on,
            duration_s=body.duration_s,
        )
        return TwinTriggerResponse(trace_id=tid)

    @r.get("/state", response_model=TwinStateResponse)
    def state() -> TwinStateResponse:
        return TwinStateResponse(
            clock=engine.clock.state(),
            truth=twin.truth(),
            appliances=twin.appliances(),
            scenarios=[s.info for s in SCENARIOS.values()],
            source=SOURCE,
        )

    @r.get("/scenarios", response_model=ScenariosResponse)
    def scenarios() -> ScenariosResponse:
        return ScenariosResponse(scenarios=[s.info for s in SCENARIOS.values()])

    @r.get("/schedule", response_model=TwinScheduleResponse)
    def schedule() -> TwinScheduleResponse:
        start = engine.clock.day_start()

        def iso(m: float) -> str:
            return (start + timedelta(minutes=m)).isoformat(timespec="seconds")

        people = [
            PersonSchedule(
                person=p,
                segments=[
                    ScheduleSegment(
                        start=iso(s.start), end=iso(s.end), room=s.room, activity=s.activity, posture=s.posture
                    )  # type: ignore[arg-type]
                    for s in segs
                ],
            )
            for p, segs in twin.plan.segments.items()
        ]
        return TwinScheduleResponse(day=engine.clock.day.isoformat(), seed=twin.seed, people=people)
