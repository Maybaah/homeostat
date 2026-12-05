from typing import Any

from fastapi import Request, Response

from ..core import Engine
from ..models.core import DataSource
from ..models.hardware import (
    BleIngest,
    CameraFrame,
    CameraLatestResponse,
    CsiIngest,
    HardwareDevice,
    HardwareDevicesResponse,
    IngestResponse,
    MotionIngest,
    PowerIngest,
    RegisterDeviceRequest,
    RegisterDeviceResponse,
    ThermalIngest,
)
from ..models.messages import HardwareMessage
from ._common import register_stub

AREA = "hardware"
MODULE = "hardware.stub"
KIND_FOR = {"ble": "ble-scanner", "csi": "csi-node", "thermal": "thermal", "motion": "motion", "power": "power-meter"}
LIVE = DataSource(kind="live-hardware", name="device ingest")


def setup(engine: Engine) -> None:
    register_stub(
        engine,
        AREA,
        MODULE,
        "Hardware registry and ingest",
        "Accepts device readings and forwards them on the bus as hardware.reading.",
        "minimal registry; the hardware area replaces it",
        kind="io",
    )
    devices: dict[str, HardwareDevice] = {}
    camera: dict[str, Any] = {"frame": None, "bytes": b""}

    def publish() -> None:
        engine.hub.publish(HardwareMessage(devices=list(devices.values())))

    engine.on_startup(publish)

    def touch(device_id: str, kind: str, reading: dict[str, Any]) -> HardwareDevice:
        now = engine.clock.iso()
        dev = devices.get(device_id)
        new = dev is None
        if dev is None:
            dev = HardwareDevice(
                id=device_id,
                kind=kind,
                label=device_id,
                room=None,
                status="online",  # type: ignore[arg-type]
                first_seen=now,
                last_seen=now,
                source=LIVE,
            )
            devices[device_id] = dev
        was = dev.status
        dev.status = "online"
        dev.last_seen = now
        dev.readings += 1
        dev.last_reading = reading
        engine.bus.emit("hardware.reading", {"device": dev.id, "kind": dev.kind, "room": dev.room, "reading": reading})
        if new or was != "online":
            publish()
        return dev

    r = engine.router("hardware")

    @r.get("/devices", response_model=HardwareDevicesResponse)
    def list_devices() -> HardwareDevicesResponse:
        return HardwareDevicesResponse(devices=list(devices.values()))

    @r.post("/register", response_model=RegisterDeviceResponse)
    def register(body: RegisterDeviceRequest) -> RegisterDeviceResponse:
        did = body.id or engine.state.new_id(body.kind, devices)
        dev = devices.get(did) or HardwareDevice(
            id=did, kind=body.kind, label=body.label or did, status="pending", source=LIVE
        )
        dev.room = body.room
        if body.label:
            dev.label = body.label
        devices[did] = dev
        publish()
        return RegisterDeviceResponse(device=dev)

    def ingest(kind: str, device: str, reading: dict[str, Any]) -> IngestResponse:
        return IngestResponse(device=touch(device, KIND_FOR[kind], reading))

    @r.post("/ingest/ble", response_model=IngestResponse)
    def ingest_ble(body: BleIngest) -> IngestResponse:
        return ingest("ble", body.device, body.wire())

    @r.post("/ingest/csi", response_model=IngestResponse)
    def ingest_csi(body: CsiIngest) -> IngestResponse:
        return ingest(
            "csi",
            body.device,
            {"shape": [len(body.amplitude), len(body.amplitude[0]) if body.amplitude else 0], "rssi": body.rssi},
        )

    @r.post("/ingest/thermal", response_model=IngestResponse)
    def ingest_thermal(body: ThermalIngest) -> IngestResponse:
        return ingest("thermal", body.device, {"w": body.w, "h": body.h, "max": max(body.pixels, default=0)})

    @r.post("/ingest/motion", response_model=IngestResponse)
    def ingest_motion(body: MotionIngest) -> IngestResponse:
        return ingest("motion", body.device, body.wire())

    @r.post("/ingest/power", response_model=IngestResponse)
    def ingest_power(body: PowerIngest) -> IngestResponse:
        return ingest("power", body.device, body.wire())

    @r.post("/camera/frame", response_model=CameraLatestResponse)
    async def camera_frame(request: Request, device: str = "esp32-cam") -> CameraLatestResponse:
        data = await request.body()
        if not data:
            raise ValueError("empty frame body")
        ctype = request.headers.get("content-type", "image/jpeg")
        touch(device, "esp32-cam", {"bytes": len(data), "contentType": ctype})
        n = devices[device].readings
        frame = CameraFrame(
            id=f"frame-{n}",
            t=engine.clock.iso(),
            device=device,
            content_type=ctype,
            url=f"/engine/hardware/camera/latest.jpg?n={n}",
        )
        camera.update(frame=frame, bytes=data)
        return CameraLatestResponse(frame=frame)

    @r.get("/camera/latest", response_model=CameraLatestResponse)
    def camera_latest() -> CameraLatestResponse:
        return CameraLatestResponse(frame=camera["frame"])

    @r.get("/camera/latest.jpg")
    def camera_latest_bytes() -> Response:
        frame = camera["frame"]
        if frame is None:
            return Response(status_code=404)
        return Response(content=camera["bytes"], media_type=frame.content_type)
