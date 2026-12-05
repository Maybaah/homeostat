import io
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from websockets.sync.client import connect

from homeostat.models.messages import ENGINE_MESSAGE

PORT = int(os.environ.get("HOMEOSTAT_SMOKE_PORT", "8010"))
BASE = f"http://127.0.0.1:{PORT}/engine"
REQUIRED = {
    "snapshot",
    "tick",
    "trace",
    "csi.window",
    "power.frame",
    "flows",
    "audio.event",
    "comfort",
    "plan",
    "hardware",
}


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="module")
def server():
    if not port_free(PORT):
        pytest.skip(f"port {PORT} is busy")
    env = {**os.environ, "HOMEOSTAT_START": "19:00", "HOMEOSTAT_SPEED": "20", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "homeostat", "--port", str(PORT), "--log-level", "warning"],
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"engine exited: {proc.stderr.read().decode(errors='replace')[-2000:]}")
            try:
                if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.3)
        else:
            raise RuntimeError("engine did not start")
        yield BASE
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_websocket_streams_every_message_type(server):
    seen: dict[str, int] = {}
    with connect(f"ws://127.0.0.1:{PORT}/engine/ws", open_timeout=10, max_size=None) as ws:
        first = json.loads(ws.recv(timeout=10))
        assert first["type"] == "snapshot"
        ws.send(json.dumps({"type": "focus", "room": "living"}))
        httpx.post(f"{server}/twin/move", json={"person": "ava", "room": "study"}, timeout=10)
        httpx.post(f"{server}/twin/trigger", json={"kind": "sound", "sound": "kettle", "room": "kitchen"}, timeout=10)
        deadline = time.time() + 30
        msgs = [first]
        while time.time() < deadline and not REQUIRED <= set(seen):
            raw = json.loads(ws.recv(timeout=10))
            msgs.append(raw)
            seen[raw["type"]] = seen.get(raw["type"], 0) + 1
            seen.setdefault("snapshot", 1)
        for m in msgs:
            ENGINE_MESSAGE.validate_python(m)
    assert REQUIRED <= set(seen), f"missing {REQUIRED - set(seen)}"


def _jpeg() -> bytes:
    try:
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (32, 24), (200, 220, 240)).save(buf, format="JPEG")
        return buf.getvalue()
    except ImportError:
        return b"\xff\xd8\xff\xd9"


def test_every_route_answers(server):
    c = httpx.Client(base_url=server, timeout=30)
    calls = [
        ("get", "/health", None),
        ("get", "/state", None),
        ("get", "/modules", None),
        ("get", "/trace?limit=5", None),
        ("post", "/mode", {"mode": "twin"}),
        ("post", "/twin/control", {"action": "pause"}),
        ("post", "/twin/control", {"action": "play"}),
        ("post", "/twin/control", {"action": "speed", "speed": 30}),
        ("post", "/twin/control", {"action": "seek", "t": "18:00"}),
        ("post", "/twin/control", {"action": "scenario", "scenario": "light-conflict"}),
        ("post", "/twin/control", {"action": "reset"}),
        ("post", "/twin/move", {"person": "ben", "room": "kitchen"}),
        ("post", "/twin/trigger", {"kind": "appliance", "appliance": "kettle"}),
        ("post", "/twin/trigger", {"kind": "water", "room": "kitchen", "durationS": 60}),
        ("post", "/twin/trigger", {"kind": "sound", "sound": "door_slam", "room": "hall"}),
        ("post", "/twin/trigger", {"kind": "fall", "person": "ben"}),
        ("get", "/twin/state", None),
        ("get", "/twin/scenarios", None),
        ("get", "/twin/schedule", None),
        ("get", "/home/rooms", None),
        ("get", "/home/edges", None),
        ("get", "/home/inputs", None),
        ("get", "/home/outputs", None),
        ("get", "/home/skills", None),
        ("get", "/home/skills/catalog", None),
        ("post", "/home/rooms", {"id": "porch", "name": "Porch", "kind": "hall", "connectTo": ["hall"]}),
        ("patch", "/home/rooms/porch", {"name": "Front porch"}),
        ("post", "/home/edges", {"a": "porch", "b": "living", "via": "open"}),
        ("delete", "/home/edges/living~porch", None),
        ("post", "/home/inputs", {"room": "porch", "kind": "motion"}),
        ("patch", "/home/inputs/porch-motion", {"label": "Porch PIR"}),
        ("delete", "/home/inputs/porch-motion", None),
        ("post", "/home/outputs", {"room": "porch", "kind": "light"}),
        ("patch", "/home/outputs/porch-light", {"on": True, "level": 0.4}),
        ("delete", "/home/outputs/porch-light", None),
        ("delete", "/home/rooms/porch", None),
        ("get", "/people", None),
        ("post", "/people", {"name": "Dee"}),
        ("patch", "/people/dee", {"clothing": {"label": "coat", "clo": 1.5}}),
        ("delete", "/people/dee", None),
        ("patch", "/people/ava", {"clothing": {"label": "hoodie", "clo": 1.0}}),
        ("get", "/presence/beliefs", None),
        ("get", "/presence/methods", None),
        ("patch", "/presence/methods", {"methods": {"csi": False}}),
        ("patch", "/presence/methods", {"methods": {"csi": True}}),
        ("get", "/comfort", None),
        ("post", "/feedback", {"person": "ava", "text": "I'm too cold", "room": "living"}),
        ("get", "/csi/samples", None),
        ("post", "/csi/infer", {"room": "living"}),
        ("get", "/power/history", None),
        ("get", "/energy/plan?eco=0.3", None),
        ("post", "/energy/plan/apply", {"eco": 0.7}),
        ("get", "/energy/market", None),
        ("get", "/audio/classes", None),
        ("post", "/audio/event", {"room": "kitchen", "label": "running_water", "confidence": 0.94}),
        ("get", "/hardware/devices", None),
        ("post", "/hardware/register", {"kind": "ble-scanner", "room": "living"}),
        ("post", "/hardware/ingest/ble", {"device": "ble-1", "readings": [{"beacon": "ava-phone", "rssi": -60}]}),
        ("post", "/hardware/ingest/csi", {"device": "csi-1", "amplitude": [[1.0, 2.0], [2.0, 3.0]]}),
        ("post", "/hardware/ingest/thermal", {"device": "th-1", "w": 2, "h": 2, "pixels": [20, 21, 30, 22]}),
        ("post", "/hardware/ingest/motion", {"device": "pir-1", "motion": True}),
        ("post", "/hardware/ingest/power", {"device": "plug-1", "watts": 2800}),
        ("frame", "/hardware/camera/frame", None),
        ("get", "/hardware/camera/latest", None),
        ("post", "/fridge/analyze", {"useLatestFrame": True}),
        ("post", "/home/reset", {"preset": "bare"}),
        ("post", "/home/reset", {"preset": "uk-terrace"}),
    ]
    failures = []
    for method, path, body in calls:
        if method == "frame":
            r = c.post(path, content=_jpeg(), headers={"content-type": "image/jpeg"})
        else:
            r = c.request(method.upper(), path, json=body)
        if r.status_code != 200:
            failures.append(f"{method.upper()} {path} -> {r.status_code} {r.text[:200]}")
    chain_id = c.get("/trace?limit=1").json()["events"][0]["id"]
    assert c.get(f"/trace/{chain_id}/chain").status_code == 200
    assert not failures, "\n".join(failures)
