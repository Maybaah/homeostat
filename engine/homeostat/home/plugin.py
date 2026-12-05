import os

from ..core import PRIORITY_ACT, Engine, slug
from ..models.comfort import (
    CreatePersonRequest,
    PeopleResponse,
    Person,
    PreferenceSummary,
    PreferenceVector,
    UpdatePersonRequest,
)
from ..models.core import ModuleInfo
from ..models.home import (
    CreateEdgeRequest,
    CreateInputRequest,
    CreateOutputRequest,
    CreateRoomRequest,
    Edge,
    EdgesResponse,
    HomeResetRequest,
    HomeState,
    InputsResponse,
    OutputsResponse,
    Room,
    RoomInput,
    RoomOutput,
    RoomPlan,
    RoomsResponse,
    SkillCatalogResponse,
    SkillsResponse,
    UpdateInputRequest,
    UpdateOutputRequest,
    UpdateRoomRequest,
)
from ..twin.people import SHIRT
from .automation import MODULE as AUTOMATION
from .automation import SOURCE as AUTOMATION_SOURCE
from .automation import Automation
from .presets import make_input, make_output, preset
from .skills import SkillsLadder, catalog

AREA = "home"


def setup(engine: Engine) -> None:
    st = engine.state
    ladder = SkillsLadder(engine)
    automation = Automation(engine, ladder)
    engine.provide("home", automation)
    engine.register(
        ModuleInfo(
            id=AUTOMATION,
            area=AREA,
            label="Automation and skills ladder",
            kind="algorithm",
            description="Declarative skills unlocked by each room's inputs, methods and outputs; "
            "sets outputs from beliefs and comfort decisions and traces every actuation.",
            status="ready",
            source=AUTOMATION_SOURCE,
        )
    )

    def reset(name: str) -> HomeState:
        rooms, edges, inputs, outputs = preset(name)
        st.load(name, rooms, edges, inputs, outputs)
        st.comfort.clear()
        st.intelligence.clear()
        ladder.observations.clear()
        automation.alerts.clear()
        twin = engine.service("twin")
        if twin is not None:
            twin.resync()
        engine.trace("plan", AUTOMATION, f"home reset to preset {name}", data={"preset": name})
        return st.snapshot()

    reset(os.environ.get("HOMEOSTAT_PRESET", "uk-terrace"))
    engine.bus.on("tick", automation.on_tick, priority=PRIORITY_ACT)
    engine.bus.on("audio.event", automation.on_audio)
    engine.bus.on("twin.reset", lambda _: automation.alerts.clear())

    r = engine.router("home")

    @r.post("/reset", response_model=HomeState)
    def post_reset(body: HomeResetRequest) -> HomeState:
        return reset(body.preset)

    @r.get("/rooms", response_model=RoomsResponse)
    def rooms() -> RoomsResponse:
        return RoomsResponse(rooms=list(st.rooms.values()))

    @r.post("/rooms", response_model=Room)
    def add_room(body: CreateRoomRequest) -> Room:
        rid = body.id or st.new_id(body.name, st.rooms)
        plan = body.plan
        if plan is None:
            same = [x.plan for x in st.rooms.values() if x.floor == body.floor]
            right = max((p.x + p.w for p in same), default=0.0)
            plan = RoomPlan(x=right, y=0, w=3.0, h=3.0)
        room = st.add_room(Room(id=slug(rid), name=body.name, kind=body.kind, floor=body.floor, plan=plan))
        for other in body.connect_to or []:
            st.add_edge(room.id, other, "door")
        return room

    @r.patch("/rooms/{room_id}", response_model=Room)
    def update_room(room_id: str, body: UpdateRoomRequest) -> Room:
        return st.update_room(room_id, **body.model_dump(exclude_none=True))

    @r.delete("/rooms/{room_id}", response_model=RoomsResponse)
    def delete_room(room_id: str) -> RoomsResponse:
        st.remove_room(room_id)
        return RoomsResponse(rooms=list(st.rooms.values()))

    @r.get("/edges", response_model=EdgesResponse)
    def edges() -> EdgesResponse:
        return EdgesResponse(edges=list(st.edges.values()))

    @r.post("/edges", response_model=Edge)
    def add_edge(body: CreateEdgeRequest) -> Edge:
        return st.add_edge(body.a, body.b, body.via)

    @r.delete("/edges/{edge_id}", response_model=EdgesResponse)
    def delete_edge(edge_id: str) -> EdgesResponse:
        st.remove_edge(edge_id)
        return EdgesResponse(edges=list(st.edges.values()))

    @r.get("/inputs", response_model=InputsResponse)
    def inputs(room: str | None = None) -> InputsResponse:
        return InputsResponse(inputs=[i for i in st.inputs.values() if room is None or i.room == room])

    @r.post("/inputs", response_model=RoomInput)
    def add_input(body: CreateInputRequest) -> RoomInput:
        item = make_input(
            body.room, body.kind, existing=set(st.inputs), method=body.method, label=body.label, device=body.device
        )
        return st.add_input(item)

    @r.patch("/inputs/{input_id}", response_model=RoomInput)
    def update_input(input_id: str, body: UpdateInputRequest) -> RoomInput:
        return st.update_input(input_id, **body.model_dump(exclude_none=True))

    @r.delete("/inputs/{input_id}", response_model=InputsResponse)
    def delete_input(input_id: str) -> InputsResponse:
        st.remove_input(input_id)
        return InputsResponse(inputs=list(st.inputs.values()))

    @r.get("/outputs", response_model=OutputsResponse)
    def outputs(room: str | None = None) -> OutputsResponse:
        return OutputsResponse(outputs=[o for o in st.outputs.values() if room is None or o.room == room])

    @r.post("/outputs", response_model=RoomOutput)
    def add_output(body: CreateOutputRequest) -> RoomOutput:
        return st.add_output(make_output(body.room, body.kind, existing=set(st.outputs), label=body.label))

    @r.patch("/outputs/{output_id}", response_model=RoomOutput)
    def update_output(output_id: str, body: UpdateOutputRequest) -> RoomOutput:
        fields = body.model_dump(exclude_none=True)
        if "mode" not in fields and any(k in fields for k in ("on", "level", "target")):
            fields["mode"] = "manual"
        tid = engine.trace(
            "act",
            "home.manual",
            f"{output_id} set by user: {fields}",
            room=st.outputs[output_id].room if output_id in st.outputs else None,
            source=AUTOMATION_SOURCE,
            data=fields,
        )
        st.set_output(output_id, reason_trace_id=tid, **fields)
        engine.request_snapshot()
        return st.outputs[output_id]

    @r.delete("/outputs/{output_id}", response_model=OutputsResponse)
    def delete_output(output_id: str) -> OutputsResponse:
        st.remove_output(output_id)
        return OutputsResponse(outputs=list(st.outputs.values()))

    @r.get("/skills", response_model=SkillsResponse)
    def skills() -> SkillsResponse:
        return SkillsResponse(
            rooms=[ladder.evaluate(room, automation.active.get(room, set())) for room in sorted(st.rooms)]
        )

    @r.get("/skills/catalog", response_model=SkillCatalogResponse)
    def skills_catalog() -> SkillCatalogResponse:
        return SkillCatalogResponse(skills=catalog())

    p = engine.router("people")

    @p.get("", response_model=PeopleResponse)
    def people() -> PeopleResponse:
        return PeopleResponse(people=list(st.people.values()))

    @p.post("", response_model=Person)
    def add_person(body: CreatePersonRequest) -> Person:
        pid = slug(body.id or body.name)
        person = Person(
            id=pid,
            name=body.name,
            color=body.color or "#94a3b8",
            carries=body.carries or ["phone"],
            clothing=body.clothing or SHIRT,
            traits=body.traits,
            prefs=PreferenceVector(
                latent=[0.0] * 8,
                summary=PreferenceSummary(temp_c=20.5, light=0.6, volume=0.5),
                confidence=0.0,
                updates=[],
            ),
        )
        return st.add_person(person)

    @p.patch("/{person_id}", response_model=Person)
    def update_person(person_id: str, body: UpdatePersonRequest) -> Person:
        fields = body.model_dump(exclude_none=True)
        clothing = fields.pop("clothing", None)
        if clothing is not None:
            st.set_clothing(person_id, body.clothing)  # type: ignore[arg-type]
            engine.trace(
                "sense",
                "twin.sim",
                f"{person_id} now wears {body.clothing.label}",  # type: ignore[union-attr]
                person=person_id,
                data={"clo": body.clothing.clo},
            )  # type: ignore[union-attr]
        if fields:
            st.update_person(person_id, **{k: getattr(body, k) for k in fields})
        return st.people[person_id]

    @p.delete("/{person_id}", response_model=PeopleResponse)
    def delete_person(person_id: str) -> PeopleResponse:
        st.remove_person(person_id)
        return PeopleResponse(people=list(st.people.values()))
