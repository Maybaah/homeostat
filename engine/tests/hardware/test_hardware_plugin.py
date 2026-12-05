import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from homeostat.app import create_app
from homeostat.core import Engine


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HOMEOSTAT_HARDWARE_STATE", str(tmp_path / "devices.json"))
    monkeypatch.delenv("HOMEOSTAT_KEY", raising=False)
    e = Engine(seed=7, mode="hardware")
    infos = e.load_plugins(areas=["home", "hardware"])
    assert infos[-1].kind == "real", infos
    readings: list[dict] = []
    e.bus.on("hardware.reading", readings.append)
    client = TestClient(create_app(e, load_plugins=False))
    return e, client, readings, tmp_path


def jpeg(color=(200, 30, 30), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


def test_register_list_and_assign_room(env):
    e, c, _, tmp = env
    r = c.post(
        "/engine/hardware/register",
        json={
            "id": "ble-a1",
            "kind": "ble-scanner",
            "firmware": "ble-scanner/0.1.0",
            "capabilities": ["ble-rssi"],
            "ip": "192.168.1.20",
        },
    )
    assert r.status_code == 200
    dev = r.json()["device"]
    assert dev["firmware"] == "ble-scanner/0.1.0" and dev["ip"] == "192.168.1.20" and dev["room"] is None
    assert dev["source"]["kind"] == "live-hardware"
    room = next(iter(e.state.rooms))
    r = c.patch("/engine/hardware/devices/ble-a1", json={"room": room, "label": "Hall scanner"})
    assert r.status_code == 200 and r.json()["room"] == room and r.json()["label"] == "Hall scanner"
    assert c.patch("/engine/hardware/devices/ble-a1", json={"room": "nowhere"}).status_code == 422
    assert c.patch("/engine/hardware/devices/nope", json={"room": room}).status_code == 404
    listed = c.get("/engine/hardware/devices").json()["devices"]
    assert [d["id"] for d in listed] == ["ble-a1"]
    assert (tmp / "devices.json").exists()
    titles = [t.title for t in e.traces.recent(50)]
    assert any("new device ble-a1" in t for t in titles)
    r = c.patch("/engine/hardware/devices/ble-a1", json={"room": None})
    assert r.json()["room"] is None


def test_ingest_reemits_on_bus_with_room(env):
    e, c, readings, _ = env
    room = next(iter(e.state.rooms))
    c.post("/engine/hardware/register", json={"id": "ble-a1", "kind": "ble-scanner", "room": room})
    r = c.post(
        "/engine/hardware/ingest/ble",
        json={"device": "ble-a1", "readings": [{"beacon": "ava-phone", "rssi": -61.5, "n": 4}]},
    )
    assert r.status_code == 200
    ev = readings[-1]
    assert ev["deviceId"] == "ble-a1" and ev["kind"] == "ble" and ev["room"] == room
    assert ev["payload"]["readings"][0] == {"beacon": "ava-phone", "rssi": -61.5, "n": 4}
    assert ev["reading"]["readings"] and ev["t"]
    dev = c.get("/engine/hardware/devices/ble-a1").json()
    assert dev["readings"] == 1 and dev["status"] == "online" and dev["ratePerMin"] > 0


def test_unknown_device_appears_on_first_post_and_batches(env):
    e, c, readings, _ = env
    body = {"device": "pir-9", "batch": [{"motion": True}, {"motion": False}, {"motion": True}]}
    r = c.post("/engine/hardware/ingest/motion", json=body)
    assert r.status_code == 200
    dev = r.json()["device"]
    assert dev["kind"] == "motion" and dev["readings"] == 3
    assert [x["payload"]["motion"] for x in readings] == [True, False, True]
    r = c.post(
        "/engine/hardware/ingest/power",
        json=[{"device": "meter-1", "watts": 230.5}, {"device": "meter-1", "watts": 240}],
    )
    assert r.status_code == 200 and r.json()["device"]["readings"] == 2
    assert readings[-1]["kind"] == "power" and readings[-1]["reading"]["watts"] == 240


@pytest.mark.parametrize(
    "kind,body",
    [
        ("ble", {"device": "b", "readings": [{"beacon": "x", "rssi": 50}]}),
        ("thermal", {"device": "t", "w": 8, "h": 8, "pixels": [20.0] * 10}),
        ("csi", {"device": "c", "amplitude": [[1, 2, 3], [1, 2]]}),
        ("power", {"device": "p", "watts": 1e9}),
        ("motion", {"device": "m"}),
    ],
)
def test_invalid_readings_rejected(env, kind, body):
    _, c, readings, _ = env
    assert c.post(f"/engine/hardware/ingest/{kind}", json=body).status_code == 422
    assert readings == []


def test_kind_mismatch_and_unknown_kind(env):
    _, c, _, _ = env
    c.post("/engine/hardware/register", json={"id": "ble-a1", "kind": "ble-scanner"})
    assert c.post("/engine/hardware/ingest/motion", json={"device": "ble-a1", "motion": True}).status_code == 409
    assert c.post("/engine/hardware/ingest/sonar", json={"device": "x"}).status_code == 404


def test_csi_and_thermal_payloads_kept_in_full(env):
    _, c, readings, _ = env
    amp = [[float(k + i) for k in range(64)] for i in range(20)]
    r = c.post("/engine/hardware/ingest/csi", json={"device": "csi-1", "amplitude": amp, "rateHz": 20, "rssi": -50})
    assert r.status_code == 200
    assert readings[-1]["payload"]["amplitude"] == amp and readings[-1]["payload"]["rateHz"] == 20
    assert r.json()["device"]["lastReading"]["subcarriers"] == 64
    px = [21.0] * 63 + [30.0]
    c.post("/engine/hardware/ingest/thermal", json={"device": "th-1", "w": 8, "h": 8, "pixels": px})
    assert readings[-1]["payload"]["pixels"] == px


def test_shared_secret(monkeypatch, tmp_path):
    monkeypatch.setenv("HOMEOSTAT_HARDWARE_STATE", str(tmp_path / "d.json"))
    monkeypatch.setenv("HOMEOSTAT_KEY", "s3cret")
    e = Engine(seed=7, mode="hardware")
    e.load_plugins(areas=["home", "hardware"])
    c = TestClient(create_app(e, load_plugins=False))
    body = {"device": "pir-1", "motion": True}
    assert c.post("/engine/hardware/ingest/motion", json=body).status_code == 401
    assert c.post("/engine/hardware/ingest/motion", json=body, headers={"X-Homeostat-Key": "nope"}).status_code == 401
    assert c.post("/engine/hardware/ingest/motion", json=body, headers={"X-Homeostat-Key": "s3cret"}).status_code == 200
    assert c.get("/engine/hardware/devices").status_code == 200


def test_camera_frame_latest_and_formats(env):
    _, c, _, _ = env
    assert c.get("/engine/hardware/camera/latest").json() == {"frame": None}
    img = jpeg()
    r = c.post(
        "/engine/hardware/camera/frame",
        content=img,
        headers={"Content-Type": "image/jpeg", "X-Device-Id": "cam-1", "X-Trigger": "door"},
    )
    assert r.status_code == 200
    frame = r.json()["frame"]
    assert frame["device"] == "cam-1" and frame["width"] == 64 and frame["trigger"] == "door"
    assert c.get("/engine/hardware/camera/latest.jpg").content == img
    r = c.get("/engine/hardware/camera/latest", headers={"Accept": "image/jpeg"})
    assert r.headers["content-type"] == "image/jpeg" and r.content == img
    assert c.get("/engine/hardware/camera/latest", params={"format": "jpeg"}).content == img
    assert c.get("/engine/hardware/camera/latest").json()["frame"]["id"] == frame["id"]
    assert c.get("/engine/hardware/devices/cam-1").json()["kind"] == "esp32-cam"
    bad = c.post("/engine/hardware/camera/frame", content=b"not an image", headers={"X-Device-Id": "cam-1"})
    assert bad.status_code == 422


def test_mjpeg_stream_yields_frame(env):
    _, c, _, _ = env
    img = jpeg()
    c.post("/engine/hardware/camera/frame", content=img, headers={"X-Device-Id": "cam-1"})
    with c.stream("GET", "/engine/hardware/camera/stream", params={"max_s": 1}) as r:
        assert r.headers["content-type"].startswith("multipart/x-mixed-replace")
        data = b"".join(r.iter_bytes())
    assert b"--homeostatframe" in data and img in data


def test_calibration_fingerprints(env):
    e, c, _, _ = env
    rooms = list(e.state.rooms)[:2]
    for i, room in enumerate(rooms):
        c.post("/engine/hardware/register", json={"id": f"ble-{i}", "kind": "ble-scanner", "room": room})
    c.post("/engine/hardware/calibration", json={"person": "ava", "room": rooms[0]})
    for rssi in (-50, -54):
        c.post(
            "/engine/hardware/ingest/ble",
            json={
                "device": "ble-0",
                "readings": [{"beacon": "ava-phone", "rssi": rssi}, {"beacon": "ben-phone", "rssi": -40}],
            },
        )
        c.post(
            "/engine/hardware/ingest/ble",
            json={"device": "ble-1", "readings": [{"beacon": "ava-phone", "rssi": rssi - 20}]},
        )
    st = c.post("/engine/hardware/calibration/stop").json()
    assert st["active"] is False
    assert st["fingerprints"][rooms[0]] == {rooms[0]: -52.0, rooms[1]: -72.0}
    assert st["samples"] == 4


def test_offline_sweep(env):
    e, c, _, _ = env
    c.post("/engine/hardware/ingest/motion", json={"device": "pir-1", "motion": True})
    reg = e.service("hardware.registry")
    reg.seen["pir-1"] -= 60
    assert reg.sweep() is True
    assert c.get("/engine/hardware/devices/pir-1").json()["status"] == "offline"


def test_simulated_devices_are_labelled_synthetic(env):
    _, c, readings, _ = env
    c.post("/engine/hardware/register", json={"id": "sim-pir", "kind": "motion", "simulated": True})
    c.post("/engine/hardware/ingest/motion", json={"device": "sim-pir", "motion": True})
    assert readings[-1]["source"]["kind"] == "synthetic" and readings[-1]["simulated"] is True


def test_registry_persists_rooms(monkeypatch, tmp_path):
    monkeypatch.setenv("HOMEOSTAT_HARDWARE_STATE", str(tmp_path / "d.json"))
    e = Engine(seed=7, mode="hardware")
    e.load_plugins(areas=["home", "hardware"])
    c = TestClient(create_app(e, load_plugins=False))
    room = next(iter(e.state.rooms))
    c.post("/engine/hardware/register", json={"id": "pir-1", "kind": "motion", "room": room})
    e2 = Engine(seed=7, mode="hardware")
    e2.load_plugins(areas=["home", "hardware"])
    dev = e2.service("hardware.registry").get("pir-1")
    assert dev is not None and dev.room == room and dev.status == "offline"
