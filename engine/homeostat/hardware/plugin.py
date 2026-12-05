from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

import httpx
from fastapi import Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse

from ..core import Engine
from ..models.core import DataSource, ModuleInfo
from ..models.hardware import (
    CalibrationRequest,
    CalibrationState,
    CameraLatestResponse,
    HardwareDevice,
    HardwareDevicesResponse,
    IngestResponse,
    RegisterDeviceRequest,
    RegisterDeviceResponse,
    UpdateDeviceRequest,
)
from ..models.messages import HardwareMessage
from .calibration import Calibration
from .camera import CameraStore, FrameError
from .ingest import READING_KINDS, IngestError, check, parse_batch
from .registry import DeviceRegistry, state_path

AREA = "hardware"
MODULE = "hardware.ingest"
CAMERA_MODULE = "hardware.camera"
CALIB_MODULE = "hardware.calibration"
LIVE = DataSource(kind="live-hardware", name="device ingest", note="ESP32 firmware or simulators posting to /hardware")

log = logging.getLogger("homeostat.hardware")


def setup(engine: Engine) -> None:
    key = os.environ.get("HOMEOSTAT_KEY") or None
    reg = DeviceRegistry(state_path())
    cam = CameraStore()
    calib = Calibration()
    engine.provide("hardware.registry", reg)
    engine.provide("hardware.camera", cam)
    engine.provide("hardware.calibration", calib)

    engine.register(
        ModuleInfo(
            id=MODULE,
            area=AREA,
            label="Device registry and ingest",
            kind="io",
            status="ready",
            source=LIVE,
            description="Registers ESP32 devices, validates and timestamps their reading batches, counts rates and "
            "re-emits every reading on the bus as hardware.reading.",
        )
    )
    engine.register(
        ModuleInfo(
            id=CAMERA_MODULE,
            area=AREA,
            label="Camera frames",
            kind="io",
            status="ready",
            source=DataSource(kind="live-hardware", name="ESP32-CAM", note="JPEG frames pushed by the camera"),
            description="Stores the latest JPEG per camera, serves it and an MJPEG preview stream.",
        )
    )
    engine.register(
        ModuleInfo(
            id=CALIB_MODULE,
            area=AREA,
            label="BLE room fingerprints",
            kind="algorithm",
            status="ready",
            source=LIVE,
            description="During a calibration walk, averages each BLE scanner's RSSI of the walker's beacon per room.",
        )
    )

    dirty = {"devices": False}
    emitted: dict[str, int] = {k: 0 for k in READING_KINDS}
    last_emit: dict[str, str] = {}

    def publish() -> None:
        dirty["devices"] = False
        engine.hub.publish(HardwareMessage(devices=reg.all()))

    def mark() -> None:
        dirty["devices"] = True

    def sweep() -> None:
        if reg.sweep():
            dirty["devices"] = True
        if dirty["devices"]:
            publish()

    engine.on_startup(publish)
    engine.every(2.0, sweep)

    def require_key(x_homeostat_key: str | None = Header(default=None)) -> None:
        if key and x_homeostat_key != key:
            raise HTTPException(status_code=401, detail="missing or wrong X-Homeostat-Key")

    def first_contact(dev: HardwareDevice, how: str) -> None:
        engine.trace(
            "sense",
            MODULE,
            f"new device {dev.id} ({dev.kind})",
            detail=f"first contact via {how}; firmware {dev.firmware or 'unknown'}; assign it to a room to use it",
            data={"device": dev.id, "kind": dev.kind, "ip": dev.ip, "simulated": bool(dev.simulated)},
            source=dev.source,
        )
        engine.bus.emit("hardware.device", {"device": dev.id, "kind": dev.kind, "event": "new"})

    r = engine.router("hardware")

    @r.get("/stats")
    def stats() -> dict[str, Any]:
        return {
            "emitted": emitted,
            "lastAt": last_emit,
            "devices": len(reg.devices),
            "online": sum(1 for d in reg.devices.values() if d.status in ("online", "calibrating")),
            "frames": cam.counter,
            "keyRequired": bool(key),
        }

    @r.get("/devices", response_model=HardwareDevicesResponse)
    def list_devices() -> HardwareDevicesResponse:
        reg.sweep()
        return HardwareDevicesResponse(devices=reg.all())

    @r.get("/devices/{device_id}", response_model=HardwareDevice)
    def get_device(device_id: str) -> HardwareDevice:
        dev = reg.get(device_id)
        if dev is None:
            raise HTTPException(404, f"unknown device {device_id}")
        return dev

    @r.post("/register", response_model=RegisterDeviceResponse, dependencies=[Depends(require_key)])
    def register(body: RegisterDeviceRequest, request: Request) -> RegisterDeviceResponse:
        did = (body.id or "").strip() or engine.state.new_id(body.kind, reg.devices)
        if len(did) > 64:
            raise HTTPException(422, "device id too long")
        if body.room is not None and body.room not in engine.state.rooms:
            raise HTTPException(422, f"unknown room {body.room}")
        ip = body.ip or (request.client.host if request.client else None)
        existing = reg.get(did)
        if existing and existing.kind != body.kind:
            raise HTTPException(409, f"device {did} is already registered as {existing.kind}")
        dev, new = reg.upsert(
            did,
            body.kind,
            engine.clock.iso(),
            label=body.label,
            room=body.room,
            firmware=body.firmware,
            ip=ip,
            capabilities=body.capabilities,
            simulated=body.simulated,
        )
        reg.touch(dev, engine.clock.iso(), None, count=0)
        if new:
            first_contact(dev, "register")
        reg.save()
        publish()
        return RegisterDeviceResponse(device=dev)

    @r.patch("/devices/{device_id}", response_model=HardwareDevice)
    def update_device(device_id: str, body: UpdateDeviceRequest) -> HardwareDevice:
        dev = reg.get(device_id)
        if dev is None:
            raise HTTPException(404, f"unknown device {device_id}")
        fields = body.model_fields_set
        if "room" in fields:
            if body.room is not None and body.room not in engine.state.rooms:
                raise HTTPException(422, f"unknown room {body.room}")
            if body.room != dev.room:
                dev.room = body.room
                engine.trace(
                    "sense",
                    MODULE,
                    f"{dev.label} assigned to {body.room or 'no room'}",
                    room=body.room,
                    data={"device": dev.id},
                    source=dev.source,
                )
                engine.bus.emit(
                    "hardware.device", {"device": dev.id, "kind": dev.kind, "event": "room", "room": dev.room}
                )
        if "label" in fields and body.label:
            dev.label = body.label[:80]
        reg.save()
        publish()
        return dev

    @r.delete("/devices/{device_id}")
    def forget_device(device_id: str) -> dict[str, bool]:
        if reg.devices.pop(device_id, None) is None:
            raise HTTPException(404, f"unknown device {device_id}")
        reg.save()
        publish()
        return {"ok": True}

    def emit(dev: HardwareDevice, kind: str, payload: dict[str, Any], t: str) -> None:
        ev = {
            "deviceId": dev.id,
            "device": dev.id,
            "kind": kind,
            "deviceKind": dev.kind,
            "room": dev.room,
            "t": t,
            "payload": payload,
            "reading": {**payload, "t": t},
            "source": dev.source.model_dump(mode="json"),
            "simulated": bool(dev.simulated),
        }
        engine.bus.emit("hardware.reading", ev)
        emitted[kind] += 1
        last_emit[kind] = t
        if kind == "ble":
            calib.observe(dev, payload, engine.clock.iso())

    @r.post("/ingest/{kind}", response_model=IngestResponse, dependencies=[Depends(require_key)])
    async def ingest(kind: str, request: Request) -> IngestResponse:
        if kind not in READING_KINDS:
            raise HTTPException(404, f"unknown ingest kind {kind}; use one of {sorted(READING_KINDS)}")
        t0 = time.perf_counter()
        try:
            body = await request.json()
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"body is not JSON: {e}") from e
        _, device_kind = READING_KINDS[kind]
        try:
            items = parse_batch(kind, body)
        except IngestError as e:
            raise HTTPException(422, str(e)) from e
        dev: HardwareDevice | None = None
        for item in items:
            device_id = str(getattr(item, "device", "")).strip()
            if not device_id or len(device_id) > 64:
                raise HTTPException(422, "reading needs a device id")
            dev = reg.get(device_id)
            if dev is not None and dev.kind != device_kind and not (kind == "power" and dev.kind == "smart-plug"):
                dev.rejected = (dev.rejected or 0) + 1
                raise HTTPException(409, f"device {device_id} is a {dev.kind}, not a {device_kind}")
            try:
                payload, summary = check(kind, item)
            except IngestError as e:
                if dev is not None:
                    dev.rejected = (dev.rejected or 0) + 1
                raise HTTPException(422, str(e)) from e
            new = False
            if dev is None:
                dev, new = reg.upsert(
                    device_id, device_kind, engine.clock.iso(), ip=request.client.host if request.client else None
                )
            t = item.t or engine.clock.iso()
            if reg.touch(dev, engine.clock.iso(), summary) or new:
                mark()
            if new:
                first_contact(dev, f"ingest/{kind}")
                reg.save()
            emit(dev, kind, payload, t)
        engine.modules.record(MODULE, (time.perf_counter() - t0) * 1000)
        assert dev is not None
        return IngestResponse(device=dev)

    @r.post("/camera/frame", response_model=CameraLatestResponse, dependencies=[Depends(require_key)])
    async def camera_frame(
        request: Request,
        device: str | None = Query(default=None),
        x_device_id: str | None = Header(default=None),
        x_trigger: str | None = Header(default=None),
    ) -> CameraLatestResponse:
        t0 = time.perf_counter()
        did = (x_device_id or device or "esp32-cam").strip()[:64]
        dev = reg.get(did)
        if dev is not None and dev.kind != "esp32-cam":
            raise HTTPException(409, f"device {did} is a {dev.kind}, not a camera")
        data = await request.body()
        try:
            sf = cam.add(did, data, engine.clock.iso(), (x_trigger or None) and x_trigger[:24])
        except FrameError as e:
            if dev is not None:
                dev.rejected = (dev.rejected or 0) + 1
            raise HTTPException(422, str(e)) from e
        new = False
        if dev is None:
            dev, new = reg.upsert(
                did, "esp32-cam", engine.clock.iso(), ip=request.client.host if request.client else None
            )
        summary = {
            "frame": sf.meta.id,
            "bytes": len(data),
            "width": sf.meta.width,
            "height": sf.meta.height,
            "trigger": sf.meta.trigger,
        }
        if reg.touch(dev, engine.clock.iso(), summary) or new:
            mark()
        if new:
            first_contact(dev, "camera/frame")
            reg.save()
        if sf.meta.trigger in ("door", "button", "manual"):
            engine.trace(
                "sense",
                CAMERA_MODULE,
                f"{dev.label}: photo ({sf.meta.trigger})",
                room=dev.room,
                data={"frame": sf.meta.id, "bytes": len(data)},
                source=dev.source,
            )
        engine.bus.emit(
            "hardware.frame",
            {
                "deviceId": dev.id,
                "room": dev.room,
                "frame": sf.meta.model_dump(mode="json"),
                "source": dev.source.model_dump(mode="json"),
            },
        )
        await cam.notify()
        engine.modules.record(CAMERA_MODULE, (time.perf_counter() - t0) * 1000)
        return CameraLatestResponse(frame=sf.meta)

    def wants_image(request: Request, fmt: str | None) -> bool:
        if fmt:
            return fmt.lower() in ("jpeg", "jpg", "image")
        accept = request.headers.get("accept", "")
        return accept.startswith("image/")

    @r.get("/camera/latest", response_model=CameraLatestResponse)
    def camera_latest(request: Request, device: str | None = None, format: str | None = None):  # noqa: A002
        sf = cam.latest(device)
        if wants_image(request, format):
            if sf is None:
                return Response(status_code=404)
            return Response(content=sf.data, media_type=sf.meta.content_type, headers={"Cache-Control": "no-store"})
        return CameraLatestResponse(frame=sf.meta if sf else None)

    @r.get("/camera/latest.jpg")
    def camera_latest_bytes(device: str | None = None) -> Response:
        sf = cam.latest(device)
        if sf is None:
            return Response(status_code=404)
        return Response(content=sf.data, media_type=sf.meta.content_type, headers={"Cache-Control": "no-store"})

    @r.get("/camera/frames")
    def camera_frames() -> dict[str, Any]:
        return {"frames": [f.meta.model_dump(mode="json") for f in reversed(cam.frames)]}

    @r.get("/camera/stream")
    async def camera_stream(device: str | None = None, max_s: float = Query(600, ge=1, le=3600)) -> StreamingResponse:
        boundary = "homeostatframe"

        async def gen():
            deadline = time.monotonic() + max_s
            last_id = None
            while time.monotonic() < deadline:
                sf = cam.latest(device)
                if sf is not None and sf.meta.id != last_id:
                    last_id = sf.meta.id
                    head = (
                        f"--{boundary}\r\nContent-Type: {sf.meta.content_type}\r\n"
                        f"Content-Length: {len(sf.data)}\r\n\r\n"
                    ).encode()
                    yield head + sf.data + b"\r\n"
                try:
                    async with cam.cond:
                        await asyncio.wait_for(cam.cond.wait(), timeout=5.0)
                except TimeoutError:
                    last_id = None if sf is None else last_id

        return StreamingResponse(gen(), media_type=f"multipart/x-mixed-replace; boundary={boundary}")

    @r.post("/camera/capture", response_model=CameraLatestResponse)
    async def camera_capture(device: str = Query(...), flash: bool = False) -> CameraLatestResponse:
        dev = reg.get(device)
        if dev is None or dev.kind != "esp32-cam":
            raise HTTPException(404, f"unknown camera {device}")
        if dev.simulated or not dev.ip:
            raise HTTPException(409, "this camera cannot be polled (simulated or no IP); wait for its next push")
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                if flash:
                    await client.get(f"http://{dev.ip}/flash", params={"on": "1"})
                resp = await client.get(f"http://{dev.ip}/capture")
                if flash:
                    await client.get(f"http://{dev.ip}/flash", params={"on": "0"})
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise HTTPException(502, f"camera at {dev.ip} did not answer: {e}") from e
        try:
            sf = cam.add(dev.id, resp.content, engine.clock.iso(), "poll")
        except FrameError as e:
            raise HTTPException(502, f"camera returned a bad frame: {e}") from e
        reg.touch(dev, engine.clock.iso(), {"frame": sf.meta.id, "bytes": len(resp.content), "trigger": "poll"})
        mark()
        await cam.notify()
        return CameraLatestResponse(frame=sf.meta)

    @r.get("/calibration", response_model=CalibrationState)
    def calibration_state() -> CalibrationState:
        return calib.state()

    @r.post("/calibration", response_model=CalibrationState)
    def calibration_mark(body: CalibrationRequest) -> CalibrationState:
        if body.room is not None and body.room not in engine.state.rooms:
            raise HTTPException(422, f"unknown room {body.room}")
        person = body.person or calib.person
        if not person and not body.beacon:
            raise HTTPException(422, "say whose beacon to follow (person or beacon)")
        calib.start(person, body.room, body.beacon, engine.clock.iso())
        for d in reg.devices.values():
            if d.kind == "ble-scanner" and d.status == "online":
                d.status = "calibrating"
        mark()
        engine.trace(
            "learn",
            CALIB_MODULE,
            f"calibration: {person or body.beacon} is in {body.room or '?'}",
            room=body.room,
            person=person,
            source=LIVE,
        )
        return calib.state()

    @r.post("/calibration/stop", response_model=CalibrationState)
    def calibration_stop() -> CalibrationState:
        calib.stop()
        for d in reg.devices.values():
            if d.status == "calibrating":
                d.status = "online"
        mark()
        st = calib.state()
        engine.bus.emit("hardware.calibration", st.model_dump(mode="json"))
        engine.trace(
            "learn",
            CALIB_MODULE,
            f"calibration saved: {len(st.fingerprints)} room fingerprints",
            data={"rooms": sorted(st.fingerprints)},
            source=LIVE,
        )
        return st
