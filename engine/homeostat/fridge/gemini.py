from __future__ import annotations

import base64
import io
from typing import Any

import httpx
from PIL import Image, ImageOps

from .. import worker
from ..worker import WorkerError, aclient, ahealth, check, strict, worker_url

SYSTEM = (
    "You look at photos of the inside of a home fridge. You only report food you can actually see. "
    "If you are unsure about an item, leave it out rather than guess."
)
PROMPT = (
    "List the food and drink items visible in this fridge photo, with short generic English names "
    "(for example 'eggs', 'milk', 'cheddar', 'carrots', 'ketchup') and a confidence from 0 to 1. "
    "Optionally give each item's box as fractions of the image (x, y, w, h from the top-left). "
    "Then suggest up to 5 dishes that mainly use these items. For each dish: title, uses (items from your list), "
    "missing (other ingredients needed, not counting salt, pepper, oil, flour, sugar, rice, pasta, spices), "
    "up to 6 short steps, and total minutes."
)
SCHEMA: dict[str, Any] = strict(
    {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "confidence": {"type": "number"},
                        "box": {
                            "type": "object",
                            "properties": {
                                "x": {"type": "number"},
                                "y": {"type": "number"},
                                "w": {"type": "number"},
                                "h": {"type": "number"},
                            },
                            "required": ["x", "y", "w", "h"],
                        },
                    },
                    "required": ["name", "confidence"],
                },
            },
            "dishes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "uses": {"type": "array", "items": {"type": "string"}},
                        "missing": {"type": "array", "items": {"type": "string"}},
                        "steps": {"type": "array", "items": {"type": "string"}},
                        "minutes": {"type": "number"},
                    },
                    "required": ["title", "uses", "missing", "steps", "minutes"],
                },
            },
        },
        "required": ["items", "dishes"],
    }
)
MAX_SIDE = 1024
TIMEOUT = httpx.Timeout(90.0, connect=10.0)


def shrink(data: bytes, max_side: int = MAX_SIDE) -> tuple[bytes, str]:
    """Downscale to at most max_side px and re-encode as JPEG so the Worker request stays small."""
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85)
    return buf.getvalue(), "image/jpeg"


class GeminiClient:
    """Fridge vision through the existing Worker route POST /api/json (Gemini structured output)."""

    def __init__(self, base: str | None = None, timeout: float | httpx.Timeout = TIMEOUT) -> None:
        self._base = base.rstrip("/") if base else None
        self.timeout = timeout

    @property
    def base(self) -> str:
        return self._base or worker_url()

    @property
    def model(self) -> str | None:
        return worker.model(self.base)

    async def available(self) -> tuple[bool, str]:
        return await ahealth(self.base)

    def forget(self) -> None:
        worker.forget(self.base)

    async def analyze(self, data: bytes, media_type: str) -> dict[str, Any]:
        try:
            data, media_type = shrink(data)
        except OSError:
            pass
        body = {
            "system": SYSTEM,
            "prompt": PROMPT,
            "schema": SCHEMA,
            "files": [
                {
                    "kind": "image",
                    "name": "fridge.jpg",
                    "mediaType": media_type,
                    "data": base64.b64encode(data).decode(),
                }
            ],
        }
        async with aclient(self.timeout) as c:
            r = await c.post(f"{self.base}/api/json", json=body)
        out = check(r)
        if not isinstance(out, dict) or not isinstance(out.get("items"), list):
            raise WorkerError(f"unexpected answer shape: {r.text[:200]!r}")
        return out
