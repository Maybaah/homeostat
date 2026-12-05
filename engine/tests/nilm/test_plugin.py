import json
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.models.messages import PowerFrameMessage
from homeostat.models.power import PowerFrame
from homeostat.nilm.disaggregator import load_card


def make_engine(**kw) -> Engine:
    e = Engine(seed=7, start="07:00", speed=60.0, **kw)
    infos = e.load_plugins(areas=["nilm"])
    assert infos[0].kind == "real", infos
    return e


def run_seconds(e: Engine, real_s: float, dt: float = 0.5) -> None:
    for _ in range(int(real_s / dt)):
        e.step(dt)


def test_plugin_registers_model_cards():
    e = make_engine()
    mods = {m.id: m for m in e.modules.by_area("nilm")}
    card = load_card()
    for a in ("kettle", "fridge", "washing_machine", "dishwasher", "microwave"):
        m = mods[f"nilm.seq2point.{a}"]
        assert m.status == card["appliances"][a].get("status", "ready") and m.kind == "model"
        assert m.card is not None and {"maeW", "sae", "f1", "f1Online"} <= set(m.card.metrics)
        assert m.source.kind == "dataset"
    assert mods["nilm.splicer"].kind == "simulator"


def test_kettle_event_is_spliced_disaggregated_and_detected():
    e = make_engine()
    frames: list[PowerFrame] = []
    detections: list[dict] = []
    e.bus.on("power.frame", frames.append)
    e.bus.on("nilm.appliance", detections.append)
    run_seconds(e, 10)
    e.bus.emit(
        "twin.appliance",
        {
            "appliance": "kettle",
            "label": "Kettle",
            "room": "kitchen",
            "on": True,
            "nominal_w": 3000,
            "t": e.clock.iso(),
            "trace_id": None,
        },
    )
    run_seconds(e, 10)
    e.bus.emit(
        "twin.appliance",
        {
            "appliance": "kettle",
            "label": "Kettle",
            "room": "kitchen",
            "on": False,
            "nominal_w": 3000,
            "t": e.clock.iso(),
        },
    )
    run_seconds(e, 10)
    assert frames
    for f in frames:
        msg = PowerFrameMessage(frame=f).wire()
        PowerFrameMessage.model_validate(json.loads(json.dumps(msg)))
        assert {"t", "aggregateW", "residualW", "appliances", "truth", "model", "source"} <= set(msg["frame"])
    kettle_on = [d for d in detections if d["appliance"] == "kettle" and d["on"]]
    assert kettle_on, detections
    assert kettle_on[0]["room"] == "kitchen" and kettle_on[0]["trace_id"]
    chain = e.traces.chain(kettle_on[0]["trace_id"])
    assert any(ev.module == "nilm.splicer" for ev in chain)
    assert e.hub.last.get("power.frame")


def test_history_endpoint_and_hardware_readings():
    e = make_engine(mode="hardware")
    client = TestClient(create_app(e, load_plugins=False))
    frames: list[PowerFrame] = []
    e.bus.on("power.frame", frames.append)
    t0 = datetime.now().replace(microsecond=0) - timedelta(hours=1)
    for k in range(40):
        for j in range(3):
            t = (t0 + timedelta(seconds=6 * k + 2 * j)).isoformat()
            e.bus.emit(
                "hardware.reading",
                {"device": "meter-1", "kind": "power", "room": None, "reading": {"watts": 250.0, "t": t}},
            )
    e.step(0.5)
    assert frames and frames[-1].source.kind == "live-hardware" and frames[-1].truth is None
    r = client.get("/engine/power/history", params={"limit": 10})
    assert r.status_code == 200
    body = r.json()
    assert 0 < len(body["frames"]) <= 10 and body["frames"][-1]["aggregateW"] == 250.0
    assert client.get("/engine/power/card").json()["appliances"]["kettle"]["metrics"]["f1"] > 0


def run_scenario(scenario: str, steps: int) -> tuple[list[PowerFrame], list[dict]]:
    from homeostat.twin.scenarios import apply_scenario

    e = Engine(seed=418, start="06:30", speed=10.0)
    e.load_plugins(areas=["twin", "nilm"])
    run_seconds(e, 5)
    frames: list[PowerFrame] = []
    detections: list[dict] = []
    e.bus.on("power.frame", frames.append)
    e.bus.on("nilm.appliance", detections.append)
    apply_scenario(e.service("twin"), scenario)
    for _ in range(steps):
        e.step(1.0)
    return frames, detections


def kettle_reached_mains(frames: list[PowerFrame], detections: list[dict]) -> bool:
    truth = max((f.truth.per_appliance.get("kettle", 0.0) for f in frames if f.truth), default=0.0)
    return truth > 1000 and any(d["appliance"] == "kettle" and d["on"] for d in detections)


def test_kettle_scenario_puts_the_kettle_on_the_mains():
    assert kettle_reached_mains(*run_scenario("kettle", 120))


def test_kettle_scenario_reapplied_mid_boil_still_reaches_the_mains():
    from homeostat.twin.scenarios import apply_scenario

    e = Engine(seed=418, start="15:40", speed=1.0)
    e.load_plugins(areas=["twin", "nilm"])
    run_seconds(e, 5)
    frames: list[PowerFrame] = []
    detections: list[dict] = []
    e.bus.on("power.frame", frames.append)
    e.bus.on("nilm.appliance", detections.append)
    apply_scenario(e.service("twin"), "kettle")
    for _ in range(120):
        e.step(1.0)
    assert kettle_reached_mains(frames, detections)


def test_morning_rush_kettle_reaches_the_mains():
    assert kettle_reached_mains(*run_scenario("morning-rush", 240))
