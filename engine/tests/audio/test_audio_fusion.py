import asyncio

import httpx
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.audio.fusion import Detection, Fuser, NodeRegistry, noisy_or
from homeostat.core import Engine


def det(node: str, room: str, conf: float, level: float, label: str = "running_water") -> Detection:
    return Detection(node, node.title(), room, label, label, conf, level)


def test_same_event_two_rooms_merges_into_louder_room():
    f = Fuser(window_s=1.5)
    g, new = f.offer("running_water", det("a", "bathroom", 0.9, -42.0), 0.0)
    g2, new2 = f.offer("running_water", det("b", "kitchen", 0.8, -20.0), 0.6)
    assert new and not new2 and g is g2
    assert f.due(1.0) == [] and f.due(1.6) == [g]
    assert g.winner().room == "kitchen"
    assert abs(g.confidence() - noisy_or([0.9, 0.8])) < 1e-9 and g.confidence() == 0.98
    assert noisy_or([0.99, 0.99, 0.99]) == 0.99


def test_different_events_and_late_reports_are_not_merged():
    f = Fuser(window_s=1.5)
    g1, _ = f.offer("running_water", det("a", "kitchen", 0.9, -20.0), 0.0)
    g2, new = f.offer("door", det("b", "hall", 0.7, -30.0, "door"), 0.2)
    assert new and g1 is not g2
    g3, new3 = f.offer("running_water", det("c", "bathroom", 0.9, -20.0), 2.0)
    assert new3 and g3 is not g1


def test_same_node_twice_counts_once():
    f = Fuser()
    g, _ = f.offer("k", det("a", "kitchen", 0.6, -30.0), 0.0)
    f.offer("k", det("a", "kitchen", 0.9, -30.0), 0.5)
    assert len(g.detections) == 1 and g.confidence() == 0.9


def test_stale_node_is_dropped():
    reg = NodeRegistry(stale_s=10.0)
    reg.touch("a", "Ava", "kitchen", 0.0, "t0")
    reg.touch("b", "Ben", "bathroom", 8.0, "t8")
    assert [n.node_id for n in reg.live(15.0)] == ["b"]
    assert "a" not in reg.nodes


def make() -> tuple[Engine, list, object]:
    e = Engine(seed=418, start="08:00", speed=60)
    e.load_plugins(areas=["twin", "home", "audio"])
    events: list = []
    e.bus.on("audio.event", events.append)
    return e, events, create_app(e, load_plugins=False)


def test_two_nodes_post_one_fused_event_in_louder_room():
    e, events, app = make()

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            for nid, room in (("n-kit", "kitchen"), ("n-bath", "bathroom")):
                r = await c.post("/engine/audio/nodes/heartbeat", json={"nodeId": nid, "nodeName": nid, "room": room})
                assert r.status_code == 200, r.text
            body = {"label": "running_water", "classId": "running_water"}
            return await asyncio.gather(
                c.post("/engine/audio/event", json={**body, "confidence": 0.7, "room": "bathroom",
                                                    "nodeId": "n-bath", "nodeName": "Bath", "levelDb": -40}),
                c.post("/engine/audio/event", json={**body, "confidence": 0.8, "room": "kitchen",
                                                    "nodeId": "n-kit", "nodeName": "Kitchen", "levelDb": -18}),
            )

    a, b = asyncio.run(run())
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    ev = a.json()["event"]
    assert ev["id"] == b.json()["event"]["id"] and len(events) == 1
    assert ev["room"] == "kitchen" and ev["homeEvent"]["kind"] == "leak"
    assert ev["confidence"] == 0.94
    assert [s["nodeId"] for s in ev["sources"]] == ["n-kit", "n-bath"]
    infer = e.traces.get(a.json()["traceId"])
    fuse = e.traces.get(infer.causes[0])
    assert fuse.stage == "fuse" and len(fuse.causes) == 2
    assert all(e.traces.get(c).stage == "sense" for c in fuse.causes)
    nodes = TestClient(app).get("/engine/audio/nodes").json()["nodes"]
    assert {n["nodeId"] for n in nodes} == {"n-kit", "n-bath"}


def test_single_node_path_unchanged():
    _, events, app = make()
    client = TestClient(app)
    r = client.post(
        "/engine/audio/event",
        json={"label": "running_water", "confidence": 0.94, "room": "kitchen", "nodeId": "solo", "levelDb": -25},
    )
    ev = r.json()["event"]
    assert ev["homeEvent"]["message"] == "WATER LEAK · kitchen · 0.94" and len(events) == 1
    assert ev["sources"][0]["nodeId"] == "solo"
    again = client.post("/engine/audio/event", json={"label": "running_water", "confidence": 0.9, "room": "kitchen"})
    assert again.json()["event"]["id"] == ev["id"] and len(events) == 1
