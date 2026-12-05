# Homeostat engine

Python 3.12 (uv), FastAPI + WebSocket. The stateful home brain.

```
uv run --project engine python -m homeostat --port 8000      # or HOMEOSTAT_PORT / HOMEOSTAT_HOST
uv run --project engine pytest
uv run --project engine ruff check engine
```

Options (flag or env): `--seed` / `HOMEOSTAT_SEED` (418), `--day` / `HOMEOSTAT_DAY` (demo day, `2025-11-18`, a
Tuesday), `--start` / `HOMEOSTAT_START` (`06:30`), `--speed` / `HOMEOSTAT_SPEED` (10), `--mode twin|hardware`.
`HOMEOSTAT_STUBS=csi,nilm` forces the stub for those areas, `HOMEOSTAT_DISABLE=fridge` skips an area.

Everything is mounted under `/engine` (REST and `/engine/ws`). Routes and messages: `docs/API.md`.
Wire types: `shared/src/engine/*.ts` (contract) mirrored by `homeostat/models/*.py` (pydantic, camelCase JSON).

## Plugin API

Each area is a package `homeostat/<area>/` with `plugin.py`:

```python
AREA = "csi"                      # must equal the package name
def setup(engine: Engine) -> None # called once at startup, before the server starts
```

The loader imports every `homeostat.<area>.plugin`. If it exists, defines `AREA` and `setup` and `setup()` does not
raise, it is used and `homeostat/stubs/<area>.py` is **not** loaded. If import or setup raises, everything the plugin
registered (bus handlers, routers, periodic jobs, modules) is rolled back, the stub is loaded instead, and the error
shows in `GET /engine/health` under `plugins[].error`. Never edit `core/`, `models/` you do not own, or `stubs/`.

`engine` gives you:

| API | What |
| --- | --- |
| `engine.state` | `StateStore`: `rooms`, `edges`, `people`, `inputs`, `outputs`, `methods`, `beliefs`, `truth`, `dynamics`, `intelligence`, `comfort` (dicts keyed by id; comfort by `(room, dimension)`). Read freely, **mutate only through helpers**: `add_room/update_room/remove_room`, `add_edge/remove_edge`, `add_input/update_input/set_input_value/remove_input`, `add_output/set_output/remove_output`, `add_person/update_person/set_clothing/set_prefs`, `set_beliefs(list)`, `set_truth`, `set_dynamics(room, temp_c=..)`, `set_comfort(list)`, `set_intelligence(list)`, `set_methods(dict)`. Helpers `neighbors(room)`, `inputs_in(room)`, `outputs_in(room)`, `occupants(room)`. Structural changes emit `home.changed` and push a `snapshot`; dynamic values ride on `tick`. `state.trace_refs` is a shared dict of latest trace ids for causal links: `twin:<person>`, `presence:<person>`, `twin.appliance:<id>`, `twin.sound:<room>`. |
| `engine.bus.on(topic, fn, priority=0)` / `engine.bus.emit(topic, payload)` | In-process events. Handlers may be sync or async; lower priority runs first (`PRIORITY_TWIN=-100 < SENSE=0 < FUSE=10 < DECIDE=20 < ACT=50 < LEARN=80`). Returns an unsubscribe function. |
| `engine.hub.publish(msg)` | Send a typed message (`homeostat.models.messages.*Message`) to every WS client. Dicts are validated against `EngineMessage`. The last message of each type is replayed to new clients. |
| `engine.trace(stage, module, title, *, detail, room, person, causes=[ids], latency_ms, data, source) -> id` | Append a `TraceEvent` and broadcast it. `source` defaults to the registered module's `DataSource`. |
| `engine.register(ModuleInfo)` / `engine.modules.timed(id)` / `engine.modules.record(id, ms)` / `engine.modules.set_status(id, s)` | Processes view: model card, status and latency stats. |
| `engine.router(prefix)` | `APIRouter` mounted at `/engine/<prefix>` (`""` mounts at `/engine`). Declare routes inside `setup()`. |
| `engine.clock` | `now()`, `iso()`, `hour`, `minute_of_day`, `day`, `speed`, `playing`, `mode`, `seed`. |
| `engine.every(seconds, fn)` | Real-time periodic job (sync or async) while the server runs. Tests call `engine.fire_periodic()`. |
| `engine.on_startup(fn)` / `engine.on_shutdown(fn)` | Lifecycle hooks (sync or async). |
| `engine.provide(name, obj)` / `engine.service(name)` | Public interfaces between areas, e.g. `engine.service("twin")`. |
| `engine.focus_room` | Room the UI focuses (client sends `{"type":"focus","room":"kitchen"}`), emits `client.focus`. |

Bus topics (payloads): `tick` (`TickEvent`: `t` datetime, `iso`, `hour`, `sim_dt`, `real_dt`, `n`; 2 Hz real time),
`twin.person_moved` (`{person, from, to, activity, t, trace_id}`), `twin.activity` (`{person, room, activity, posture, t}`),
`twin.appliance` (`{appliance, label, room, on, nominal_w, t, trace_id}`), `twin.sound` (`{sound, room, t, trace_id}`),
`twin.water` (`{room, fixture, on, lpm, t, trace_id}`), `home.changed` (`{reason, version, ...}`), `output.changed`
(`RoomOutput`), `presence.updated` (`list[PresenceBelief]`), `presence.methods` (`dict`), `comfort.updated`
(`list[ComfortDecision]`), `audio.event` (`AudioEvent`), `power.frame` (`PowerFrame`), `csi.window` (`CsiWindow`),
`feedback.applied` (`{person, intent, traceId}`), `hardware.reading` (`{device, kind, room, reading}`),
`person.clothing`, `client.focus`.

Honesty: every module and message carries a `DataSource`; anything not backed by a dataset, a trained model or live
hardware must be `kind="synthetic"` with a note saying what it is.

### Example plugin

```python
# homeostat/nilm/plugin.py
from homeostat.core import PRIORITY_SENSE, Engine
from homeostat.models.core import DataSource, ModelCard, ModuleInfo
from homeostat.models.messages import PowerFrameMessage
from homeostat.models.power import PowerFrame

AREA = "nilm"
SRC = DataSource(kind="dataset", name="UK-DALE house 1", note="seq2point, held-out house 2")

def setup(engine: Engine) -> None:
    engine.register(ModuleInfo(id="nilm.seq2point", area=AREA, label="seq2point NILM", kind="model",
                               description="Per-appliance power from the mains total", status="ready", source=SRC,
                               card=ModelCard(architecture="CNN", trained_on="UK-DALE", split="house 2",
                                              metrics={"maeW": 12.3})))
    appliances: dict[str, dict] = {}
    engine.bus.on("twin.appliance", lambda ev: appliances.__setitem__(ev["appliance"], ev))

    def frame() -> None:
        with engine.modules.timed("nilm.seq2point"):
            f = PowerFrame(t=engine.clock.iso(), aggregate_w=..., residual_w=..., appliances=[...],
                           model="nilm.seq2point", source=SRC)
        engine.hub.publish(PowerFrameMessage(frame=f))
        engine.bus.emit("power.frame", f)

    engine.every(1.0, frame)
    r = engine.router("power")

    @r.get("/history")
    def history() -> dict: ...
```

## Foundation services

- `engine.service("twin")` (`homeostat/twin/sim.py:Twin`): `plan` (seeded `DayPlan` with `segments[person]`,
  `intervals`, `sounds`), `next_room(person) -> (room, eta_s) | None` (next scheduled room change within 30 min; use
  it for "heading to" ground truth, not as a belief), `appliances() -> list[TwinAppliance]`, `truth()`,
  `move(person, room)`, `trigger(kind, ...)`, `resync()`. People outside have `truth.room == "away"`
  (`homeostat.twin.house.AWAY`). Appliance specs: `homeostat.twin.house.APPLIANCES`, water fixtures `FIXTURES`.
- `engine.service("home")` (`homeostat/home/automation.py:Automation`): `active[room]` (active skill ids).
  Skills table: `homeostat/home/skills.py:SKILLS`; presets: `homeostat/home/presets.py` (`make_input`, `make_output`).
- Twin-mode inputs with `source.kind == "synthetic"` are overwritten every tick by the twin's physics; an input created
  with a `device` gets `source.kind == "live-hardware"` and is left alone.
- Presence must write beliefs with `engine.state.set_beliefs(list)` and store its latest per-person `fuse` trace id
  in `engine.state.trace_refs[f"presence:{person}"]`; automation cites it as the cause of every actuation.
  Comfort must publish with `engine.state.set_comfort(list)`; automation cites `ComfortDecision.traceId`.

Testing a plugin without the server: `e = Engine(); e.load_plugins(); e.step(); e.fire_periodic()`, or
`TestClient(create_app(e))`. To add a runtime dependency: `uv add --project engine <pkg>` and commit
`engine/pyproject.toml` + `engine/uv.lock` in their own commit.
