from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from ..models.comfort import Clothing, ComfortDecision, Person
from ..models.home import Edge, HomeState, Room, RoomDynamics, RoomInput, RoomIntelligence, RoomOutput
from ..models.messages import ComfortMessage, IntelligenceMessage, Tick
from ..models.presence import SENSING_METHODS, PresenceBelief
from ..models.twin import PersonTruth

if TYPE_CHECKING:
    from .engine import Engine


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "x"


def edge_id(a: str, b: str) -> str:
    x, y = sorted((a, b))
    return f"{x}~{y}"


class StateStore:
    """The HomeState store. Mutate only through these helpers so changes reach the bus and the WebSocket.

    Structural changes (rooms, edges, inputs, outputs, people, methods) bump `version`, emit `home.changed`
    and schedule a `snapshot`. Dynamic values (input values, outputs, beliefs, truth, dynamics) ride on `tick`.
    """

    def __init__(self, engine: Engine) -> None:
        self._e = engine
        self.version = 0
        self.preset: str = "bare"
        self.rooms: dict[str, Room] = {}
        self.edges: dict[str, Edge] = {}
        self.people: dict[str, Person] = {}
        self.inputs: dict[str, RoomInput] = {}
        self.outputs: dict[str, RoomOutput] = {}
        self.methods: dict[str, bool] = {m: True for m in SENSING_METHODS}
        self.beliefs: dict[str, PresenceBelief] = {}
        self.truth: dict[str, PersonTruth] = {}
        self.dynamics: dict[str, RoomDynamics] = {}
        self.intelligence: dict[str, RoomIntelligence] = {}
        self.comfort: dict[tuple[str, str], ComfortDecision] = {}
        self.trace_refs: dict[str, str] = {}

    def changed(self, reason: str, **detail: Any) -> None:
        self.version += 1
        if reason.split(".")[0] in ("room", "edge", "input", "output"):
            self.preset = "custom"
        self._e.bus.emit("home.changed", {"reason": reason, "version": self.version, **detail})
        self._e.request_snapshot()

    def load(
        self,
        preset: str,
        rooms: list[Room],
        edges: list[Edge],
        inputs: list[RoomInput],
        outputs: list[RoomOutput],
        people: list[Person] | None = None,
    ) -> None:
        self.rooms = {r.id: r for r in rooms}
        self.edges = {e.id: e for e in edges}
        self.inputs = {i.id: i for i in inputs}
        self.outputs = {o.id: o for o in outputs}
        if people is not None:
            self.people = {p.id: p for p in people}
        self.dynamics = {k: v for k, v in self.dynamics.items() if k in self.rooms}
        self.intelligence = {k: v for k, v in self.intelligence.items() if k in self.rooms}
        self.comfort = {k: v for k, v in self.comfort.items() if k[0] in self.rooms}
        self.preset = preset
        self.changed("load", preset=preset)

    def add_room(self, room: Room) -> Room:
        if room.id in self.rooms:
            raise ValueError(f"room {room.id} exists")
        self.rooms[room.id] = room
        self.changed("room.added", room=room.id)
        return room

    def update_room(self, room_id: str, **fields: Any) -> Room:
        room = self._get(self.rooms, room_id, "room")
        updated = room.model_copy(update={k: v for k, v in fields.items() if v is not None})
        self.rooms[room_id] = updated
        self.changed("room.updated", room=room_id)
        return updated

    def remove_room(self, room_id: str) -> None:
        self._get(self.rooms, room_id, "room")
        del self.rooms[room_id]
        self.edges = {k: e for k, e in self.edges.items() if room_id not in (e.a, e.b)}
        self.inputs = {k: i for k, i in self.inputs.items() if i.room != room_id}
        self.outputs = {k: o for k, o in self.outputs.items() if o.room != room_id}
        self.dynamics.pop(room_id, None)
        self.intelligence.pop(room_id, None)
        self.comfort = {k: v for k, v in self.comfort.items() if k[0] != room_id}
        self.changed("room.removed", room=room_id)

    def add_edge(self, a: str, b: str, via: str = "door") -> Edge:
        self._get(self.rooms, a, "room")
        self._get(self.rooms, b, "room")
        if a == b:
            raise ValueError("an edge needs two different rooms")
        edge = Edge(id=edge_id(a, b), a=a, b=b, via=via)  # type: ignore[arg-type]
        self.edges[edge.id] = edge
        self.changed("edge.added", edge=edge.id)
        return edge

    def remove_edge(self, eid: str) -> None:
        self._get(self.edges, eid, "edge")
        del self.edges[eid]
        self.changed("edge.removed", edge=eid)

    def neighbors(self, room_id: str) -> list[str]:
        out = []
        for e in self.edges.values():
            if e.a == room_id:
                out.append(e.b)
            elif e.b == room_id:
                out.append(e.a)
        return sorted(out)

    def new_id(self, prefix: str, existing: dict[str, Any]) -> str:
        base = slug(prefix)
        if base not in existing:
            return base
        n = 2
        while f"{base}-{n}" in existing:
            n += 1
        return f"{base}-{n}"

    def add_input(self, item: RoomInput) -> RoomInput:
        self._get(self.rooms, item.room, "room")
        if item.id in self.inputs:
            raise ValueError(f"input {item.id} exists")
        self.inputs[item.id] = item
        self.changed("input.added", room=item.room, input=item.id)
        return item

    def update_input(self, input_id: str, **fields: Any) -> RoomInput:
        item = self._get(self.inputs, input_id, "input")
        updated = item.model_copy(update={k: v for k, v in fields.items() if v is not None})
        self.inputs[input_id] = updated
        if any(k in fields for k in ("label", "method", "kind")):
            self.changed("input.updated", room=item.room, input=input_id)
        return updated

    def set_input_value(self, input_id: str, value: Any, confidence: float | None = None) -> None:
        item = self.inputs.get(input_id)
        if item is None:
            return
        item.value = value
        if confidence is not None:
            item.confidence = confidence

    def remove_input(self, input_id: str) -> None:
        item = self._get(self.inputs, input_id, "input")
        del self.inputs[input_id]
        self.changed("input.removed", room=item.room, input=input_id)

    def add_output(self, item: RoomOutput) -> RoomOutput:
        self._get(self.rooms, item.room, "room")
        if item.id in self.outputs:
            raise ValueError(f"output {item.id} exists")
        self.outputs[item.id] = item
        self.changed("output.added", room=item.room, output=item.id)
        return item

    def remove_output(self, output_id: str) -> None:
        item = self._get(self.outputs, output_id, "output")
        del self.outputs[output_id]
        self.changed("output.removed", room=item.room, output=output_id)

    def set_output(
        self,
        output_id: str,
        *,
        on: bool | None = None,
        level: float | None = None,
        target: float | None = None,
        reason_trace_id: str | None = None,
        mode: str | None = None,
        label: str | None = None,
    ) -> bool:
        """Set an output's live values. Returns True when anything changed. Emits `output.changed`."""
        item = self._get(self.outputs, output_id, "output")
        before = (item.on, item.level, item.target, item.mode, item.label)
        if on is not None:
            item.on = on
        if level is not None:
            item.level = round(float(level), 3)
        if target is not None:
            item.target = round(float(target), 2)
        if mode is not None:
            item.mode = mode  # type: ignore[assignment]
        if label is not None:
            item.label = label
        changed = before != (item.on, item.level, item.target, item.mode, item.label)
        if reason_trace_id is not None and changed:
            item.reason_trace_id = reason_trace_id
        if changed:
            self._e.bus.emit("output.changed", item)
        return changed

    def inputs_in(self, room_id: str) -> list[RoomInput]:
        return [i for i in self.inputs.values() if i.room == room_id]

    def outputs_in(self, room_id: str) -> list[RoomOutput]:
        return [o for o in self.outputs.values() if o.room == room_id]

    def add_person(self, person: Person) -> Person:
        if person.id in self.people:
            raise ValueError(f"person {person.id} exists")
        self.people[person.id] = person
        self.changed("person.added", person=person.id)
        return person

    def update_person(self, person_id: str, **fields: Any) -> Person:
        person = self._get(self.people, person_id, "person")
        updated = person.model_copy(update={k: v for k, v in fields.items() if v is not None})
        self.people[person_id] = updated
        self.changed("person.updated", person=person_id)
        return updated

    def set_clothing(self, person_id: str, clothing: Clothing) -> Person:
        person = self._get(self.people, person_id, "person")
        person.clothing = clothing
        if person_id in self.truth:
            self.truth[person_id].clothing = clothing
        self._e.bus.emit("person.clothing", {"person": person_id, "clothing": clothing})
        self.changed("person.clothing", person=person_id)
        return person

    def set_prefs(self, person_id: str, prefs: Any) -> Person:
        person = self._get(self.people, person_id, "person")
        person.prefs = prefs
        self.changed("person.prefs", person=person_id)
        return person

    def remove_person(self, person_id: str) -> None:
        self._get(self.people, person_id, "person")
        del self.people[person_id]
        self.beliefs.pop(person_id, None)
        self.truth.pop(person_id, None)
        self.changed("person.removed", person=person_id)

    def set_beliefs(self, beliefs: list[PresenceBelief]) -> None:
        for b in beliefs:
            self.beliefs[b.person] = b
        self._e.bus.emit("presence.updated", beliefs)

    def set_truth(self, truth: PersonTruth) -> None:
        self.truth[truth.person] = truth

    def set_dynamics(self, room_id: str, **fields: float) -> RoomDynamics:
        d = self.dynamics.get(room_id)
        if d is None:
            d = RoomDynamics(room=room_id, temp_c=18.0, humidity=50.0, lux=0.0, noise_db=30.0, power_w=0.0, occupancy=0)
            self.dynamics[room_id] = d
        for k, v in fields.items():
            setattr(d, k, v)
        return d

    def set_intelligence(self, rooms: list[RoomIntelligence]) -> bool:
        changed = [r for r in rooms if self.intelligence.get(r.room) != r]
        for r in rooms:
            self.intelligence[r.room] = r
        if changed:
            self._e.hub.publish(IntelligenceMessage(rooms=list(self.intelligence.values())))
        return bool(changed)

    def set_comfort(self, decisions: list[ComfortDecision]) -> list[ComfortDecision]:
        """Store decisions; publish a `comfort` message with the ones whose target or method changed."""
        changed = []
        for d in decisions:
            prev = self.comfort.get((d.room, d.dimension))
            if (
                prev is None
                or prev.target != d.target
                or prev.method != d.method
                or [p.person for p in prev.per_person] != [p.person for p in d.per_person]
            ):
                changed.append(d)
            self.comfort[(d.room, d.dimension)] = d
        if changed:
            self._e.hub.publish(ComfortMessage(decisions=changed))
            self._e.bus.emit("comfort.updated", changed)
        return changed

    def clear_comfort(self, room_id: str) -> None:
        self.comfort = {k: v for k, v in self.comfort.items() if k[0] != room_id}

    def set_methods(self, methods: dict[str, bool]) -> dict[str, bool]:
        for k, v in methods.items():
            if k in self.methods:
                self.methods[k] = bool(v)
        self._e.bus.emit("presence.methods", dict(self.methods))
        self.changed("methods")
        return dict(self.methods)

    def occupants(self, room_id: str, *, use_truth: bool = False) -> list[str]:
        if use_truth:
            return sorted(p for p, t in self.truth.items() if t.room == room_id)
        return sorted(p for p, b in self.beliefs.items() if b.room == room_id)

    def snapshot(self) -> HomeState:
        return HomeState(
            version=self.version,
            preset=self.preset,
            clock=self._e.clock.state(),  # type: ignore[arg-type]
            rooms=list(self.rooms.values()),
            edges=list(self.edges.values()),
            people=list(self.people.values()),
            inputs=list(self.inputs.values()),
            outputs=list(self.outputs.values()),
            methods=dict(self.methods),
            beliefs=list(self.beliefs.values()),
            truth=list(self.truth.values()),
            dynamics=list(self.dynamics.values()),
            intelligence=list(self.intelligence.values()),
            comfort=list(self.comfort.values()),
            modules=self._e.modules.all(),
        )

    def tick(self) -> Tick:
        c = self._e.clock
        return Tick(
            t=c.iso(),
            speed=c.speed,
            playing=c.playing,
            rooms=list(self.dynamics.values()),
            outputs=list(self.outputs.values()),
            inputs=list(self.inputs.values()),
            beliefs=list(self.beliefs.values()),
            truth=list(self.truth.values()),
        )

    @staticmethod
    def _get(store: dict[str, Any], key: str, what: str) -> Any:
        if key not in store:
            raise KeyError(f"unknown {what}: {key}")
        return store[key]
