from __future__ import annotations

import asyncio
import io
from collections import deque
from dataclasses import dataclass

from ..models.hardware import CameraFrame

MAX_FRAME_BYTES = 4 * 1024 * 1024


class FrameError(ValueError):
    pass


def sniff_image(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    raise FrameError("frame must be a JPEG or PNG image")


def image_size(data: bytes) -> tuple[int | None, int | None]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            return im.width, im.height
    except Exception:  # noqa: BLE001
        return None, None


@dataclass
class StoredFrame:
    meta: CameraFrame
    data: bytes


class CameraStore:
    def __init__(self, keep: int = 8) -> None:
        self.frames: deque[StoredFrame] = deque(maxlen=keep)
        self.by_device: dict[str, StoredFrame] = {}
        self.counter = 0
        self.cond = asyncio.Condition()

    def add(self, device: str, data: bytes, t: str, trigger: str | None) -> StoredFrame:
        if not data:
            raise FrameError("empty frame body")
        if len(data) > MAX_FRAME_BYTES:
            raise FrameError("frame larger than 4 MB")
        ctype = sniff_image(data)
        w, h = image_size(data)
        if w is None:
            raise FrameError("frame could not be decoded")
        self.counter += 1
        fid = f"frame-{self.counter}"
        meta = CameraFrame(
            id=fid,
            t=t,
            device=device,
            content_type=ctype,
            width=w,
            height=h,
            url=f"/engine/hardware/camera/latest.jpg?device={device}&n={self.counter}",
            trigger=trigger,
            bytes=len(data),
        )
        sf = StoredFrame(meta, data)
        self.frames.append(sf)
        self.by_device[device] = sf
        return sf

    async def notify(self) -> None:
        async with self.cond:
            self.cond.notify_all()

    def latest(self, device: str | None = None) -> StoredFrame | None:
        if device:
            return self.by_device.get(device)
        return self.frames[-1] if self.frames else None
