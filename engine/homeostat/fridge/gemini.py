from __future__ import annotations

import base64
import os
import time
from typing import Any

import httpx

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
SCHEMA: dict[str, Any] = {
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


def worker_url() -> str:
    return os.environ.get("HOMEOSTAT_WORKER_URL", "http://localhost:8787").rstrip("/")


class GeminiClient:
    """Fridge vision through the existing Worker route POST /api/json (Gemini structured output)."""

    def __init__(self, base: str | None = None, timeout: float = 45.0) -> None:
        self.base = (base or worker_url()).rstrip("/")
        self.timeout = timeout
        self._health: tuple[float, bool, str] = (0.0, False, "not checked")
        self.model: str | None = None

    async def available(self) -> tuple[bool, str]:
        checked, ok, why = self._health
        if time.monotonic() - checked < 30:
            return ok, why
        try:
            async with httpx.AsyncClient(timeout=2.0) as c:
                r = await c.get(f"{self.base}/api/health")
            body = r.json() if r.status_code == 200 else {}
            ok = bool(body.get("key"))
            self.model = body.get("model")
            why = "ok" if ok else "Worker has no GEMINI_API_KEY"
        except (httpx.HTTPError, ValueError) as e:
            ok, why = False, f"Worker unreachable at {self.base} ({type(e).__name__})"
        self._health = (time.monotonic(), ok, why)
        return ok, why

    def forget(self) -> None:
        self._health = (0.0, False, "reset")

    async def analyze(self, data: bytes, media_type: str) -> dict[str, Any]:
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
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await c.post(f"{self.base}/api/json", json=body)
        if r.status_code != 200:
            raise RuntimeError(f"Worker returned {r.status_code}: {r.text[:200]}")
        out = r.json()
        if not isinstance(out, dict) or not isinstance(out.get("items"), list):
            raise RuntimeError("Worker returned an unexpected shape")
        return out
