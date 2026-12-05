from __future__ import annotations

import os
import time
from typing import Any

import httpx

HEALTH_OK_TTL = 300.0
HEALTH_FAIL_TTL = 30.0
HEALTH_TIMEOUT = httpx.Timeout(8.0, connect=5.0)

_health: dict[str, tuple[float, bool, str, str | None]] = {}
transport: httpx.BaseTransport | None = None
atransport: httpx.AsyncBaseTransport | None = None


def client(timeout: float | httpx.Timeout) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=transport)


def aclient(timeout: float | httpx.Timeout) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=atransport)


def worker_url() -> str:
    return os.environ.get("HOMEOSTAT_WORKER_URL", "http://localhost:8787").rstrip("/")


class WorkerError(RuntimeError):
    pass


def describe(exc: BaseException) -> str:
    """Type, HTTP status and the start of the body, so an empty str(exc) (timeouts) still explains itself."""
    name = type(exc).__name__
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{name}: HTTP {exc.response.status_code} {exc.response.text[:200]!r}"
    if isinstance(exc, httpx.TimeoutException):
        return f"{name}: no answer within the timeout"
    msg = str(exc).strip()
    return f"{name}: {msg[:200]}" if msg else name


def check(r: httpx.Response) -> Any:
    if r.status_code != 200:
        raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
    try:
        return r.json()
    except ValueError as e:
        raise WorkerError(f"non-JSON body {r.text[:200]!r}") from e


def _store(base: str, ok: bool, why: str, model: str | None) -> tuple[bool, str]:
    _health[base] = (time.monotonic(), ok, why, model)
    return ok, why


def cached(base: str) -> tuple[bool, str, str | None] | None:
    hit = _health.get(base)
    if hit is None:
        return None
    t, ok, why, model = hit
    if time.monotonic() - t < (HEALTH_OK_TTL if ok else HEALTH_FAIL_TTL):
        return ok, why, model
    return None


def _judge(base: str, r: httpx.Response) -> tuple[bool, str]:
    body = check(r)
    if not isinstance(body, dict):
        raise WorkerError(f"health body is not an object: {r.text[:200]!r}")
    if not body.get("key"):
        return _store(base, False, "Worker has no GEMINI_API_KEY", body.get("model"))
    return _store(base, True, "ok", body.get("model"))


def health(base: str) -> tuple[bool, str]:
    hit = cached(base)
    if hit:
        return hit[0], hit[1]
    try:
        with client(HEALTH_TIMEOUT) as c:
            return _judge(base, c.get(f"{base}/api/health"))
    except (httpx.HTTPError, WorkerError) as e:
        return _store(base, False, f"Worker unreachable at {base} ({describe(e)})", None)


async def ahealth(base: str) -> tuple[bool, str]:
    hit = cached(base)
    if hit:
        return hit[0], hit[1]
    try:
        async with aclient(HEALTH_TIMEOUT) as c:
            return _judge(base, await c.get(f"{base}/api/health"))
    except (httpx.HTTPError, WorkerError) as e:
        return _store(base, False, f"Worker unreachable at {base} ({describe(e)})", None)


def model(base: str) -> str | None:
    hit = _health.get(base)
    return hit[3] if hit else None


def forget(base: str | None = None) -> None:
    if base is None:
        _health.clear()
    else:
        _health.pop(base, None)


def strict(schema: dict[str, Any]) -> dict[str, Any]:
    """Copy of a JSON schema with additionalProperties: false on every object, as the Worker contract requires."""
    out = {k: (strict(v) if isinstance(v, dict) else v) for k, v in schema.items()}
    if out.get("type") == "object":
        out["additionalProperties"] = False
        out["properties"] = {k: strict(v) for k, v in out.get("properties", {}).items()}
    return out
