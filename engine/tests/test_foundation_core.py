import asyncio
import json
import types
from datetime import date

import pytest
from pydantic import ValidationError

from homeostat.core import Engine, EventBus
from homeostat.core.clock import Clock
from homeostat.models.core import ModuleInfo, synthetic
from homeostat.models.home import Room, RoomPlan
from homeostat.models.messages import ENGINE_MESSAGE


def drain(engine: Engine, client) -> list[dict]:
    out = []
    while not client.queue.empty():
        out.append(json.loads(client.queue.get_nowait()))
    return out


def test_clock_pause_speed_seek_wrap():
    c = Clock(day=date(2025, 11, 18), start="06:30", speed=10)
    assert c.iso() == "2025-11-18T06:30:00"
    assert c.advance(1.0) == 10
    assert c.iso() == "2025-11-18T06:30:10"
    c.pause()
    assert c.advance(5.0) == 0
    c.play()
    c.set_speed(5000)
    assert c.speed == 600
    c.seek("23:59")
    c.advance(1.0)
    assert c.iso().startswith("2025-11-18T00:09")
    assert c.wraps == 1
    c.seek("2025-11-18T12:00:00")
    assert c.hour == 12


def test_bus_priority_wildcard_errors_and_owner():
    bus = EventBus()
    calls = []
    bus.on("x", lambda p: calls.append(("late", p)), priority=50)
    bus.on("x", lambda p: calls.append(("early", p)), priority=-10)
    bus.on("x", lambda p: 1 / 0)
    bus.on("*", lambda tp: calls.append(("star", tp[0])))
    bus.emit("x", 1)
    assert [c[0] for c in calls] == ["early", "late", "star"]
    assert bus.errors["x"] == 1
    bus.owner = "real:test"
    bus.on("y", lambda p: calls.append("y"))
    bus.owner = None
    assert bus.remove_owner("real:test") == 1
    bus.emit("y")
    assert "y" not in calls


def test_bus_async_handler_runs_in_loop():
    bus = EventBus()
    seen = []

    async def handler(p):
        seen.append(p)

    async def main():
        bus.on("a", handler)
        bus.emit("a", 5)
        await asyncio.sleep(0.01)

    asyncio.run(main())
    assert seen == [5]


def test_trace_chain_and_module_source():
    e = Engine()
    e.register(
        ModuleInfo(id="m", area="t", label="M", kind="model", description="", status="ready", source=synthetic("unit"))
    )
    a = e.trace("sense", "m", "a")
    b = e.trace("infer", "m", "b", causes=[a])
    c = e.trace("act", "m", "c", causes=[b, a])
    assert [t.id for t in e.traces.chain(c)] == [c, b, a]
    assert e.traces.get(a).source.name == "unit"
    with e.modules.timed("m"):
        pass
    assert e.modules.get("m").stats.calls == 1


def test_state_mutations_reach_websocket_messages():
    e = Engine()
    client = e.hub.connect()
    e.state.add_room(Room(id="den", name="Den", kind="other", floor=0, plan=RoomPlan(x=0, y=0, w=1, h=1)))
    e.flush()
    msgs = drain(e, client)
    snaps = [m for m in msgs if m["type"] == "snapshot"]
    assert snaps and snaps[-1]["state"]["rooms"][0]["id"] == "den"
    assert snaps[-1]["state"]["preset"] == "custom"
    e.step()
    ticks = [m for m in drain(e, client) if m["type"] == "tick"]
    assert ticks and "beliefs" in ticks[0]["tick"]
    for m in msgs + ticks:
        ENGINE_MESSAGE.validate_python(m)


def test_hub_validates_dicts_and_replays_last():
    e = Engine()
    with pytest.raises(ValidationError):
        e.hub.publish({"type": "plan", "plan": {"nope": 1}})
    e.hub.publish({"type": "hardware", "devices": []})
    assert json.loads(e.hub.replay()[0])["type"] == "hardware"


def _fake_csi(name: str, fail: bool = False) -> types.ModuleType:
    m = types.ModuleType(name)
    m.AREA = "csi"

    def setup(engine: Engine) -> None:
        engine.bus.on("tick", lambda ev: None)
        engine.register(
            ModuleInfo(
                id="csi.real",
                area="csi",
                label="real",
                kind="model",
                description="",
                status="ready",
                source=synthetic("x"),
            )
        )
        r = engine.router("csi")

        @r.get("/samples")
        def samples() -> dict:
            return {"real": True}

        if fail:
            raise RuntimeError("boom")

    m.setup = setup
    return m


def test_real_plugin_disables_stub():
    e = Engine()
    infos = e.load_plugins(extra=[_fake_csi("fake_csi")], areas=["csi", "nilm"], force_stub=["nilm"])
    kinds = {i.area: i.kind for i in infos}
    assert kinds == {"csi": "real", "nilm": "stub"}
    assert e.modules.get("csi.stub") is None
    assert e.modules.get("csi.real") is not None


def test_failing_plugin_rolls_back_to_stub():
    e = Engine()
    infos = e.load_plugins(extra=[_fake_csi("bad_csi", fail=True)], areas=["csi"])
    assert infos[0].kind == "stub" and "boom" in (infos[0].error or "")
    assert e.modules.get("csi.real") is None
    assert e.modules.get("csi.stub") is not None
    assert len([r for r in e.routers if r[0] == "csi"]) == 1


def test_forced_stub_env(monkeypatch):
    monkeypatch.setenv("HOMEOSTAT_STUBS", "csi")
    e = Engine()
    infos = e.load_plugins(extra=[_fake_csi("fake_csi2")], areas=["csi"])
    assert infos[0].kind == "stub"
