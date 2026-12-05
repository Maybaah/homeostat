"""Record the real engine through the scripted demo day and write the frontend replay bundle.

uv run --project engine python tools/export-replay/export_replay.py [--hours 24] [--out frontend/public/replay]

The engine runs headless in this process (no server, no wall clock): twin mode, every area's real plugin, the
`demo-day` scenario, the eco 0.5 plan applied at the start. WebSocket messages are captured from the hub and sampled
per type so the bundle stays small; REST answers the views need are saved as files and listed in the manifest's
`rest` map (format: frontend/src/data/replay-format.ts). Every file is validated against the engine's pydantic models.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from homeostat.app import create_app
from homeostat.core import Engine
from homeostat.models import (
    CsiInferResponse,
    HomeState,
    MarketResponse,
    ModulesResponse,
    PlanResponse,
)
from homeostat.models.energy import EnergySettings
from homeostat.models.messages import ENGINE_MESSAGE

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "frontend" / "public" / "replay"
TICK_S = 5.0
SPEED = 50.0
PLAN_ECO = 0.5
TIMELINE_CHUNK_S = 3 * 3600
SAMPLE_S = {
    "tick": 300.0,
    "power.frame": 120.0,
    "flows": 300.0,
    "csi.window": 7200.0,
    "modules": 10800.0,
    "intelligence": 3600.0,
    "hardware": 10800.0,
    "comfort": 180.0,
    "plan": 0.0,
    "audio.event": 0.0,
    "trace": 0.0,
    "snapshot": None,
}
PERIODIC_S = {"csi": SAMPLE_S["csi.window"], "energy": SAMPLE_S["flows"], "hardware": 600.0}
TRACES_PER_MODULE_HOUR = 15
EXTRA_GETS = {
    "/modules": "modules.json",
    "/presence/card": "presence-card.json",
    "/power/card": "power-card.json",
    "/audio/card": "audio-card.json",
    "/audio/classes": "audio-classes.json",
    "/fridge/card": "fridge-card.json",
    "/csi/samples": "csi-samples.json",
    "/energy/model": "energy-model.json",
    "/energy/settings": "energy-settings.json",
    "/twin/scenarios": "twin-scenarios.json",
    "/twin/schedule": "twin-schedule.json",
    "/home/skills": "home-skills.json",
    "/home/skills/catalog": "home-skills-catalog.json",
    "/comfort/preferences": "comfort-preferences.json",
}


def stable_json(value: Any) -> str:
    if isinstance(value, list):
        return "[" + ",".join(stable_json(v) for v in value) + "]"
    if isinstance(value, dict):
        items = sorted((k, v) for k, v in value.items() if v is not None)
        return "{" + ",".join(f"{json.dumps(k)}:{stable_json(v)}" for k, v in items) + "}"
    return json.dumps(value)


def eco_key(i: int) -> str:
    v = round(i / 10, 1)
    return "0" if i == 0 else "1" if i == 10 else f"{v}"


class Recorder:
    def __init__(self) -> None:
        self.at = 0.0
        self.on = False
        self.frames: list[dict] = []
        self.last: dict[str, float] = {}
        self.dropped: dict[str, int] = {}
        self.traces: dict[tuple[str, int], int] = {}
        self.comfort: dict[tuple[str, str], dict] = {}

    def merge_comfort(self, msg: dict) -> None:
        for d in msg.get("decisions", []):
            self.comfort[(d["room"], d["dimension"])] = d
        prev = self.last.get("comfort")
        if prev is None or self.at - prev >= SAMPLE_S["comfort"]:
            self.flush_comfort()

    def flush_comfort(self) -> None:
        if self.comfort:
            self.last["comfort"] = self.at
            self.frames.append(
                {"at": round(self.at, 1), "msg": {"type": "comfort", "decisions": list(self.comfort.values())}}
            )
            self.comfort = {}

    def keep_trace(self, text: str) -> bool:
        module = json.loads(text)["event"].get("module", "?")
        key = (module, int(self.at // 3600))
        self.traces[key] = self.traces.get(key, 0) + 1
        return self.traces[key] <= TRACES_PER_MODULE_HOUR

    def __call__(self, mtype: str, text: str) -> None:
        if not self.on:
            return
        every = SAMPLE_S.get(mtype, 0.0)
        if every is None or (mtype == "trace" and not self.keep_trace(text)):
            self.dropped[mtype] = self.dropped.get(mtype, 0) + 1
            return
        if mtype == "comfort":
            self.merge_comfort(json.loads(text))
            return
        prev = self.last.get(mtype)
        if every and prev is not None and self.at - prev < every:
            self.dropped[mtype] = self.dropped.get(mtype, 0) + 1
            return
        self.last[mtype] = self.at
        self.frames.append({"at": round(self.at, 1), "msg": json.loads(text)})


def run_startup(engine: Engine) -> None:
    for fn, _ in list(engine._startup):
        result = fn()
        if inspect.isawaitable(result):
            asyncio.run(result)


def fire(engine: Engine, owner: str) -> None:
    for p in list(engine._periodic):
        if p.owner in (owner, f"real:{owner}"):
            result = p.fn()
            if inspect.isawaitable(result):
                asyncio.run(result)


def dump(path: Path, obj: Any) -> int:
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def export(hours: float, out: Path, log=print) -> dict:
    t0 = time.perf_counter()
    engine = Engine(speed=SPEED)
    app = create_app(engine)
    stubs = [p.area for p in engine.plugins if p.kind != "real"]
    if stubs:
        raise SystemExit(f"refusing to record: stub plugins active for {stubs}")
    run_startup(engine)
    c = TestClient(app)
    api = "/engine"

    def get(path: str, **params: Any) -> Any:
        r = c.get(api + path, params=params)
        r.raise_for_status()
        return r.json()

    def post(path: str, body: Any) -> Any:
        r = c.post(api + path, json=body)
        r.raise_for_status()
        return r.json()

    rec = Recorder()
    engine.hub.listeners.append(rec)
    post("/twin/control", {"action": "scenario", "scenario": "demo-day"})
    post("/twin/control", {"action": "speed", "speed": SPEED})
    engine.step(TICK_S / SPEED)
    snapshot = get("/state")
    start = snapshot["clock"]["t"]
    rec.on = True
    post("/energy/plan/apply", {"eco": PLAN_ECO})
    total = hours * 3600
    next_fire = {k: 0.0 for k in PERIODIC_S}
    last_log = 0.0
    while rec.at < total:
        ev = engine.step(TICK_S / SPEED)
        rec.at += float(ev.sim_dt)
        for owner, every in PERIODIC_S.items():
            if rec.at >= next_fire[owner]:
                fire(engine, owner)
                next_fire[owner] = rec.at + every
        if rec.at - last_log >= 3600:
            last_log = rec.at
            log(f"  {rec.at / 3600:4.1f} h  {len(rec.frames)} frames  {time.perf_counter() - t0:.0f} s")
    rec.flush_comfort()
    rec.on = False

    tmp = Path(tempfile.mkdtemp(prefix="replay-"))
    sizes: dict[str, int] = {}
    sizes["snapshot.json"] = dump(tmp / "snapshot.json", snapshot)
    timeline_files = []
    frames = sorted(rec.frames, key=lambda f: f["at"])
    for k in range(int(total // TIMELINE_CHUNK_S) + 1):
        chunk = [f for f in frames if k * TIMELINE_CHUNK_S <= f["at"] < (k + 1) * TIMELINE_CHUNK_S]
        if chunk:
            name = f"timeline-{k:02d}.json"
            sizes[name] = dump(tmp / name, chunk)
            timeline_files.append(name)

    rest: dict[str, str] = {}
    rest["GET /energy/market"] = "market.json"
    sizes["market.json"] = dump(tmp / "market.json", get("/energy/market"))
    for i in range(11):
        name = f"plan-eco-{i}.json"
        sizes[name] = dump(tmp / name, get("/energy/plan", eco=i / 10))
        rest[f"GET /energy/plan?eco={eco_key(i)}"] = name
    for path, name in EXTRA_GETS.items():
        sizes[name] = dump(tmp / name, get(path))
        rest[f"GET {path}"] = name
    st = get("/state")
    for room in sorted(r["id"] for r in st["rooms"]):
        name = f"comfort-{room}.json"
        sizes[name] = dump(tmp / name, get("/comfort", room=room))
        rest[f"GET /comfort?room={room}"] = name
    csi_rooms = sorted({i["room"] for i in st["inputs"] if i["kind"] == "csi"})
    activities = ["walk", *get("/csi/samples")["activities"]]
    lookups = 0
    for room in csi_rooms:
        for act in activities:
            body = {"activity": act, "room": room}
            r = c.post(api + "/csi/infer", json=body)
            if r.status_code != 200:
                continue
            name = f"csi-{room}-{act.replace(':', '-').replace('/', '-')}.json"
            sizes[name] = dump(tmp / name, r.json())
            rest[f"POST /csi/infer {stable_json(body)}"] = name
            lookups += 1
    manifest = {
        "version": 1,
        "name": "Demo day (recorded engine)",
        "source": {
            "kind": "synthetic",
            "name": "Homeostat engine replay",
            "note": (
                f"Recorded headless from the real engine (all plugins real) on the seeded twin demo day, eco "
                f"{PLAN_ECO} plan applied; each message keeps its own data source. Sampled: ticks every "
                f"{SAMPLE_S['tick']:.0f} s, power every {SAMPLE_S['power.frame']:.0f} s, flows every "
                f"{SAMPLE_S['flows']:.0f} s, comfort changes merged per {SAMPLE_S['comfort']:.0f} s, "
                f"CSI windows every {SAMPLE_S['csi.window']:.0f} s, traces up to "
                f"{TRACES_PER_MODULE_HOUR} per module per hour."
            ),
        },
        "start": start,
        "durationS": round(rec.at, 1),
        "speed": 60,
        "snapshot": "snapshot.json",
        "timeline": timeline_files,
        "rest": rest,
    }
    sizes["manifest.json"] = dump(tmp / "manifest.json", manifest)
    validate(tmp, manifest)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    for f in tmp.iterdir():
        shutil.move(str(f), out / f.name)
    shutil.rmtree(tmp, ignore_errors=True)
    counts: dict[str, int] = {}
    for f in frames:
        counts[f["msg"]["type"]] = counts.get(f["msg"]["type"], 0) + 1
    return {
        "frames": counts,
        "dropped": rec.dropped,
        "files": len(sizes),
        "csiLookups": lookups,
        "bytes": sum(sizes.values()),
        "largest": sorted(sizes.items(), key=lambda kv: -kv[1])[:5],
        "seconds": round(time.perf_counter() - t0, 1),
    }


def validate(folder: Path, manifest: dict) -> None:
    load = lambda name: json.loads((folder / name).read_text(encoding="utf-8"))  # noqa: E731
    HomeState.model_validate(load(manifest["snapshot"]))
    for name in manifest["timeline"]:
        for f in load(name):
            ENGINE_MESSAGE.validate_python(f["msg"])
    models = {
        "/energy/market": MarketResponse,
        "/energy/plan": PlanResponse,
        "/energy/settings": EnergySettings,
        "/modules": ModulesResponse,
    }
    for key, name in manifest["rest"].items():
        method, path = key.split(" ", 1)
        if method == "POST" and path.startswith("/csi/infer"):
            CsiInferResponse.model_validate(load(name))
            continue
        model = models.get(path.split("?")[0])
        data = load(name)
        if model is not None:
            model.model_validate(data)
        if path.split("?")[0] in ("/energy/market", "/energy/plan"):
            body = data.get("plan", data)
            if not body.get("currency"):
                raise ValueError(f"{key}: money without its currency")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(export(a.hours, a.out), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
