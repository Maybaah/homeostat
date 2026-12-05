from typing import Any, Literal

from .base import Model
from .core import DataSource

HardwareDeviceKind = Literal[
    "ble-scanner", "csi-node", "esp32-cam", "microphone", "power-meter", "smart-plug", "thermal", "motion"
]
HardwareDeviceStatus = Literal["pending", "online", "offline", "calibrating"]


class HardwareDevice(Model):
    keep_null = frozenset({"room", "first_seen", "last_seen"})
    id: str
    kind: HardwareDeviceKind
    label: str
    room: str | None = None
    status: HardwareDeviceStatus
    first_seen: str | None = None
    last_seen: str | None = None
    readings: int = 0
    last_reading: dict[str, Any] | None = None
    firmware: str | None = None
    source: DataSource
    ip: str | None = None
    capabilities: list[str] | None = None
    simulated: bool | None = None
    rate_per_min: float | None = None
    rejected: int | None = None


class HardwareDevicesResponse(Model):
    devices: list[HardwareDevice]


class RegisterDeviceRequest(Model):
    id: str | None = None
    kind: HardwareDeviceKind
    label: str | None = None
    room: str | None = None
    firmware: str | None = None
    capabilities: list[str] | None = None
    ip: str | None = None
    simulated: bool | None = None


class UpdateDeviceRequest(Model):
    room: str | None = None
    label: str | None = None


class RegisterDeviceResponse(Model):
    device: HardwareDevice


class BleReading(Model):
    beacon: str
    rssi: float
    max: float | None = None
    n: int | None = None


class BleIngest(Model):
    device: str
    t: str | None = None
    readings: list[BleReading]
    window_ms: int | None = None


class CsiIngest(Model):
    device: str
    t: str | None = None
    amplitude: list[list[float]]
    rssi: float | None = None
    mac: str | None = None
    rate_hz: float | None = None
    channel: int | None = None
    subcarriers: int | None = None
    dropped: int | None = None


class ThermalIngest(Model):
    device: str
    t: str | None = None
    w: int
    h: int
    pixels: list[float]
    unit: str | None = None


class MotionIngest(Model):
    device: str
    t: str | None = None
    motion: bool


class PowerIngest(Model):
    device: str
    t: str | None = None
    watts: float
    voltage: float | None = None
    kwh: float | None = None


class IngestResponse(Model):
    ok: Literal[True] = True
    device: HardwareDevice


class CameraFrame(Model):
    id: str
    t: str
    device: str
    content_type: str
    width: int | None = None
    height: int | None = None
    url: str
    trigger: str | None = None
    bytes: int | None = None


class CameraLatestResponse(Model):
    keep_null = frozenset({"frame"})
    frame: CameraFrame | None = None


class CalibrationRequest(Model):
    person: str | None = None
    room: str | None = None
    beacon: str | None = None


class CalibrationState(Model):
    keep_null = frozenset({"person", "room"})
    active: bool
    person: str | None = None
    room: str | None = None
    beacon: str | None = None
    started_at: str | None = None
    samples: int = 0
    fingerprints: dict[str, dict[str, float]] = {}
    counts: dict[str, int] = {}
