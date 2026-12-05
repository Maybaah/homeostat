from dataclasses import dataclass

from ..core.state import edge_id
from ..models.home import Edge, Room, RoomPlan

AWAY = "away"


@dataclass(frozen=True)
class ApplianceSpec:
    id: str
    label: str
    room: str
    nominal_w: float


@dataclass(frozen=True)
class FixtureSpec:
    id: str
    label: str
    room: str
    lpm: float


ROOMS: list[Room] = [
    Room(id="living", name="Living room", kind="living", floor=0, plan=RoomPlan(x=0, y=0, w=3.4, h=5.0)),
    Room(id="hall", name="Hall", kind="hall", floor=0, plan=RoomPlan(x=3.4, y=0, w=1.6, h=5.0)),
    Room(id="kitchen", name="Kitchen", kind="kitchen", floor=0, plan=RoomPlan(x=0, y=5.0, w=5.0, h=4.5)),
    Room(id="bedroom", name="Bedroom", kind="bedroom", floor=1, plan=RoomPlan(x=0, y=0, w=3.4, h=4.0)),
    Room(id="landing", name="Landing", kind="landing", floor=1, plan=RoomPlan(x=3.4, y=0, w=1.6, h=6.0)),
    Room(id="study", name="Study", kind="study", floor=1, plan=RoomPlan(x=0, y=4.0, w=3.4, h=2.0)),
    Room(id="bathroom", name="Bathroom", kind="bathroom", floor=1, plan=RoomPlan(x=0, y=6.0, w=5.0, h=3.5)),
]

_EDGES = [
    ("hall", "living", "door"),
    ("hall", "kitchen", "door"),
    ("living", "kitchen", "open"),
    ("hall", "landing", "stairs"),
    ("landing", "bedroom", "door"),
    ("landing", "study", "door"),
    ("landing", "bathroom", "door"),
]
EDGES: list[Edge] = [Edge(id=edge_id(a, b), a=a, b=b, via=v) for a, b, v in _EDGES]  # type: ignore[arg-type]

APPLIANCES: dict[str, ApplianceSpec] = {
    a.id: a
    for a in [
        ApplianceSpec("kettle", "Kettle", "kitchen", 2800),
        ApplianceSpec("toaster", "Toaster", "kitchen", 1150),
        ApplianceSpec("microwave", "Microwave", "kitchen", 1100),
        ApplianceSpec("hob", "Electric hob", "kitchen", 2000),
        ApplianceSpec("fridge", "Fridge", "kitchen", 90),
        ApplianceSpec("washing_machine", "Washing machine", "kitchen", 2000),
        ApplianceSpec("dishwasher", "Dishwasher", "kitchen", 1800),
        ApplianceSpec("tv", "TV", "living", 120),
        ApplianceSpec("console", "Games console", "living", 150),
        ApplianceSpec("laptop", "Laptop", "study", 60),
        ApplianceSpec("shower", "Electric shower", "bathroom", 8500),
        ApplianceSpec("hairdryer", "Hair dryer", "bedroom", 1800),
    ]
}

FIXTURES: dict[str, FixtureSpec] = {
    f.id: f
    for f in [
        FixtureSpec("kitchen_tap", "Kitchen tap", "kitchen", 6.0),
        FixtureSpec("shower", "Shower", "bathroom", 9.0),
        FixtureSpec("basin", "Basin tap", "bathroom", 5.0),
        FixtureSpec("toilet", "Toilet cistern", "bathroom", 6.0),
        FixtureSpec("washing_machine", "Washing machine fill", "kitchen", 8.0),
        FixtureSpec("dishwasher", "Dishwasher fill", "kitchen", 5.0),
    ]
}

APPLIANCE_SOUND_END = {"kettle": "kettle", "washing_machine": "washing_done"}
APPLIANCE_WATER = {
    "washing_machine": ("washing_machine", 6),
    "dishwasher": ("dishwasher", 4),
    "shower": ("shower", None),
}


def adjacency(edges: list[Edge]) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = {}
    for e in edges:
        adj.setdefault(e.a, []).append(e.b)
        adj.setdefault(e.b, []).append(e.a)
    adj.setdefault("hall", []).append(AWAY)
    adj.setdefault(AWAY, []).append("hall")
    return {k: sorted(v) for k, v in adj.items()}


def shortest_path(adj: dict[str, list[str]], a: str, b: str) -> list[str]:
    if a == b:
        return [a]
    prev: dict[str, str | None] = {a: None}
    frontier = [a]
    while frontier:
        nxt = []
        for node in frontier:
            for n in adj.get(node, []):
                if n not in prev:
                    prev[n] = node
                    nxt.append(n)
        if b in prev:
            break
        frontier = nxt
    if b not in prev:
        return [a, b]
    path = [b]
    while path[-1] != a:
        p = prev[path[-1]]
        assert p is not None
        path.append(p)
    return path[::-1]
