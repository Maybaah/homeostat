import numpy as np
import pytest
from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine


@pytest.fixture(scope="module")
def client():
    engine = Engine()
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        for _ in range(4):
            engine.step(0.5)
        yield c


def beliefs(e):
    return dict(e.state.beliefs)


def seconds_until_match(e, people, limit_s: float, dt: float = 0.5) -> float | None:
    t = 0.0
    while t <= limit_s:
        b = beliefs(e)
        if all(b[p].room == e.state.truth[p].room for p in people):
            return t
        e.step(dt)
        t += dt * e.clock.speed
    return None


def test_transition_has_teleport_mass_and_away_from_hall(client):
    g = client.engine.service("presence").graph
    T = g.transition(1.0)
    hall = g.index[g.entries[0]]
    assert T[hall, g.away] > 1e-4
    assert T.min() > 1e-5


@pytest.mark.parametrize("scenario", ["light-conflict", "hoodie-day", "kettle", "empty-house"])
def test_scenario_jump_belief_follows_truth(client, scenario):
    e = client.engine
    r = client.post("/engine/twin/control", json={"action": "scenario", "scenario": scenario})
    assert r.status_code == 200
    client.post("/engine/twin/control", json={"action": "speed", "speed": 1})
    e.step(0.5)
    took = seconds_until_match(e, list(e.state.people), limit_s=10.0)
    assert took is not None, {p: (b.room, e.state.truth[p].room) for p, b in beliefs(e).items()}


def test_twin_move_followed_within_5s(client):
    e = client.engine
    client.post("/engine/twin/control", json={"action": "scenario", "scenario": "light-conflict"})
    client.post("/engine/twin/control", json={"action": "speed", "speed": 1})
    for _ in range(20):
        e.step(0.5)
    cur = e.state.truth["ben"].room
    target = next(r for r in ("kitchen", "bedroom_ben", "bathroom", "living") if r in e.state.rooms and r != cur)
    assert client.post("/engine/twin/move", json={"person": "ben", "room": target}).status_code == 200
    took = seconds_until_match(e, ["ben"], limit_s=5.0)
    assert took is not None, (beliefs(e)["ben"].room, target)
    assert np.isclose(sum(beliefs(e)["ben"].probs.values()), 1.0, atol=1e-3)
