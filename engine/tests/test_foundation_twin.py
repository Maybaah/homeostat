from homeostat.core import Engine
from homeostat.home import plugin as home_plugin
from homeostat.twin import plugin as twin_plugin
from homeostat.twin.house import AWAY
from homeostat.twin.scenarios import SCENARIOS, apply_scenario
from homeostat.twin.schedule import DAY_MIN, build_day


def make_engine(seed: int = 418, start: str = "06:30") -> Engine:
    e = Engine(seed=seed, start=start, speed=600)
    e.load_plugins(areas=["twin", "home"])
    return e


def run_day(seed: int) -> list[tuple]:
    e = make_engine(seed, "00:00")
    log: list[tuple] = []
    e.bus.on("twin.appliance", lambda ev: log.append(("app", ev["appliance"], ev["on"], ev["t"])))
    e.bus.on("twin.person_moved", lambda ev: log.append(("move", ev["person"], ev["to"], ev["t"])))
    e.bus.on("twin.sound", lambda ev: log.append(("sound", ev["sound"], ev["room"], ev["t"])))
    for _ in range(int(DAY_MIN * 60 / 300) - 1):
        e.step(0.5)
    return log


def test_schedule_is_deterministic_and_covers_day():
    a, b, c = build_day(418), build_day(418), build_day(419)
    assert a.segments == b.segments and a.intervals == b.intervals
    assert a.segments != c.segments
    for person, segs in a.segments.items():
        assert segs[0].start == 0 and segs[-1].end == DAY_MIN
        assert all(s1.end == s2.start for s1, s2 in zip(segs, segs[1:], strict=False)), person


def test_twin_event_stream_is_deterministic():
    first, second = run_day(418), run_day(418)
    assert first == second
    kinds = {x[0] for x in first}
    assert kinds == {"app", "move", "sound"}
    assert any(x[1] == "kettle" for x in first if x[0] == "app")
    assert any(x[1] == "door_slam" for x in first if x[0] == "sound")


def test_people_and_traits():
    e = make_engine()
    assert sorted(e.state.people) == ["ava", "ben", "cleo"]
    assert e.state.people["ben"].prefs.summary.light > e.state.people["cleo"].prefs.summary.light
    assert e.state.people["ava"].prefs.summary.temp_c < e.state.people["cleo"].prefs.summary.temp_c


def test_scenarios_set_expected_truth():
    e = make_engine()
    twin = e.service("twin")
    apply_scenario(twin, "light-conflict")
    e.step()
    assert e.state.truth["ben"].room == "living" and e.state.truth["cleo"].room == "living"
    apply_scenario(twin, "empty-house")
    e.step()
    assert all(t.room == AWAY for t in e.state.truth.values())
    apply_scenario(twin, "hoodie-day")
    assert e.state.people["ava"].clothing.label == "hoodie"
    apply_scenario(twin, "fall")
    assert e.state.truth["ben"].posture == "fallen"
    apply_scenario(twin, "demo-day")
    assert e.state.people["ava"].clothing.label == "T-shirt"
    assert set(SCENARIOS) >= {"morning-rush", "hoodie-day", "light-conflict", "kettle", "leak", "fall", "empty-house"}


def test_move_and_trigger_emit_bus_events():
    e = make_engine(start="14:00")
    e.clock.set_speed(1)
    e.step()
    seen: dict[str, list] = {"move": [], "app": [], "sound": [], "water": []}
    e.bus.on("twin.person_moved", lambda ev: seen["move"].append(ev))
    e.bus.on("twin.appliance", lambda ev: seen["app"].append(ev))
    e.bus.on("twin.sound", lambda ev: seen["sound"].append(ev))
    e.bus.on("twin.water", lambda ev: seen["water"].append(ev))
    twin = e.service("twin")
    twin.move("ben", "living")
    assert seen["move"][-1]["to"] == "living" and e.state.truth["ben"].room == "living"
    twin.trigger("appliance", appliance="kettle", duration_s=60)
    assert seen["app"][-1]["appliance"] == "kettle" and seen["app"][-1]["on"] is True
    assert seen["app"][-1]["nominal_w"] == 2800
    for _ in range(140):
        e.step(0.5)
    assert any(ev["appliance"] == "kettle" and not ev["on"] for ev in seen["app"])
    assert any(ev["sound"] == "kettle" for ev in seen["sound"])
    twin.trigger("water", room="kitchen", duration_s=600)
    assert seen["water"][-1]["on"] and seen["sound"][-1]["sound"] == "running_water"


def test_plugins_are_real():
    assert twin_plugin.AREA == "twin" and home_plugin.AREA == "home"
