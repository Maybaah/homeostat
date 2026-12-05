from __future__ import annotations

import asyncio
import logging

import httpx

log = logging.getLogger("sim")


class EngineClient:
    def __init__(self, base: str, key: str | None = None, timeout: float = 5.0):
        self.base = base.rstrip("/")
        headers = {"X-Homeostat-Key": key} if key else {}
        self.http = httpx.AsyncClient(base_url=self.base, headers=headers, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def register(self, body: dict) -> dict | None:
        try:
            r = await self.http.post("/engine/hardware/register", json=body)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as e:
            log.warning("register %s failed: %s", body.get("id"), e)
            return None

    async def ingest(self, kind: str, body: dict) -> int:
        try:
            r = await self.http.post(f"/engine/hardware/ingest/{kind}", json=body)
            return r.status_code
        except httpx.HTTPError as e:
            log.warning("ingest %s failed: %s", kind, e)
            return 0

    async def frame(self, device: str, jpeg: bytes, trigger: str) -> int:
        try:
            r = await self.http.post(
                "/engine/hardware/camera/frame",
                content=jpeg,
                headers={"Content-Type": "image/jpeg", "X-Device-Id": device, "X-Trigger": trigger},
            )
            return r.status_code
        except httpx.HTTPError as e:
            log.warning("frame failed: %s", e)
            return 0

    async def wait_ready(self, timeout: float = 30.0) -> bool:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            try:
                r = await self.http.get("/engine/health")
                if r.status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)
        return False
