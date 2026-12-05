from __future__ import annotations

from typing import Any

import numpy as np
from pydantic import ValidationError

from ..models.base import Model
from ..models.hardware import BleIngest, CsiIngest, MotionIngest, PowerIngest, ThermalIngest

READING_KINDS: dict[str, tuple[type[Model], str]] = {
    "ble": (BleIngest, "ble-scanner"),
    "csi": (CsiIngest, "csi-node"),
    "thermal": (ThermalIngest, "thermal"),
    "motion": (MotionIngest, "motion"),
    "power": (PowerIngest, "power-meter"),
}
MAX_CSI_FRAMES = 500
MAX_SUBCARRIERS = 256
MAX_THERMAL_SIDE = 64
MAX_BATCH = 200


class IngestError(ValueError):
    pass


def parse_batch(kind: str, body: Any) -> list[Model]:
    """A body is one reading object, a list of them, or `{device, batch: [...]}` (fields inherited)."""
    model, _ = READING_KINDS[kind]
    if isinstance(body, dict) and isinstance(body.get("batch"), list):
        base = {k: v for k, v in body.items() if k != "batch"}
        items = [{**base, **x} for x in body["batch"] if isinstance(x, dict)]
    elif isinstance(body, list):
        items = body
    else:
        items = [body]
    if not items:
        raise IngestError("empty batch")
    if len(items) > MAX_BATCH:
        raise IngestError(f"batch larger than {MAX_BATCH}")
    out = []
    for raw in items:
        try:
            out.append(model.model_validate(raw))
        except ValidationError as e:
            raise IngestError(e.errors(include_url=False)[0].get("msg", "invalid reading")) from e
    return out


def check(kind: str, r: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate ranges; return (payload for the bus, compact summary for the device list)."""
    if kind == "ble":
        for x in r.readings:
            if not -127 <= x.rssi <= 20:
                raise IngestError(f"rssi {x.rssi} out of range")
            if not x.beacon or len(x.beacon) > 96:
                raise IngestError("bad beacon id")
        payload = r.model_dump(mode="json", exclude={"device"})
        summary = {"readings": [{"beacon": x.beacon, "rssi": x.rssi} for x in r.readings][:12]}
        return payload, summary
    if kind == "csi":
        a = r.amplitude
        if not a or not a[0]:
            raise IngestError("empty amplitude matrix")
        if len(a) > MAX_CSI_FRAMES or len(a[0]) > MAX_SUBCARRIERS:
            raise IngestError("amplitude matrix too large")
        if any(len(row) != len(a[0]) for row in a):
            raise IngestError("amplitude rows differ in length")
        m = np.asarray(a, dtype=np.float32)
        if not np.isfinite(m).all():
            raise IngestError("non-finite amplitude")
        payload = r.model_dump(mode="json", exclude={"device"})
        summary = {
            "frames": int(m.shape[0]),
            "subcarriers": int(m.shape[1]),
            "meanAmp": round(float(m.mean()), 2),
            "motion": round(float(m.std(0).mean()), 3),
            "rssi": r.rssi,
        }
        return payload, summary
    if kind == "thermal":
        if not (0 < r.w <= MAX_THERMAL_SIDE and 0 < r.h <= MAX_THERMAL_SIDE) or len(r.pixels) != r.w * r.h:
            raise IngestError("pixels must have w*h values (max 64x64)")
        if any(not -40 <= p <= 300 for p in r.pixels):
            raise IngestError("thermal value out of range")
        px = np.asarray(r.pixels, dtype=np.float32)
        payload = r.model_dump(mode="json", exclude={"device"})
        summary = {
            "w": r.w,
            "h": r.h,
            "min": round(float(px.min()), 1),
            "max": round(float(px.max()), 1),
            "mean": round(float(px.mean()), 1),
        }
        return payload, summary
    if kind == "motion":
        payload = r.model_dump(mode="json", exclude={"device"})
        return payload, {"motion": r.motion}
    if kind == "power":
        if not -50_000 <= r.watts <= 100_000:
            raise IngestError("watts out of range")
        if r.voltage is not None and not 0 <= r.voltage <= 500:
            raise IngestError("voltage out of range")
        payload = r.model_dump(mode="json", exclude={"device"})
        return payload, dict(payload)
    raise IngestError(f"unknown kind {kind}")
