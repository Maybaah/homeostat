from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .core import VERSION, Engine
from .models.core import ClockState, EngineHealthResponse, ModeRequest, ModulesResponse, synthetic
from .models.home import HomeState
from .models.messages import SnapshotMessage
from .models.trace import TraceChainResponse, TraceResponse

log = logging.getLogger("homeostat.app")


def core_router(engine: Engine) -> APIRouter:
    r = APIRouter()

    @r.get("/health", response_model=EngineHealthResponse)
    def health() -> EngineHealthResponse:
        return EngineHealthResponse(
            version=VERSION,
            mode=engine.clock.mode,
            uptime_s=round(time.time() - engine.started_at, 1),
            clients=len(engine.hub.clients),
            plugins=engine.plugins,
        )

    @r.get("/state", response_model=HomeState)
    def state() -> HomeState:
        return engine.state.snapshot()

    @r.post("/mode", response_model=ClockState)
    def mode(body: ModeRequest) -> ClockState:
        engine.clock.set_mode(body.mode)
        engine.bus.emit("mode.changed", body.mode)
        engine.trace("plan", "engine", f"mode: {body.mode}", source=synthetic("engine", "mode switch"))
        engine.request_snapshot()
        return engine.clock.state()

    @r.get("/modules", response_model=ModulesResponse)
    def modules() -> ModulesResponse:
        return ModulesResponse(modules=engine.modules.all())

    @r.get("/trace", response_model=TraceResponse)
    def trace(
        limit: int = Query(100, ge=1, le=5000),
        stage: str | None = None,
        module: str | None = None,
        room: str | None = None,
    ) -> TraceResponse:
        return TraceResponse(events=engine.traces.recent(limit, stage=stage, module=module, room=room))

    @r.get("/trace/{trace_id}/chain", response_model=TraceChainResponse)
    def chain(trace_id: str) -> TraceChainResponse:
        if engine.traces.get(trace_id) is None:
            raise HTTPException(404, f"unknown trace {trace_id}")
        return TraceChainResponse(root=trace_id, events=engine.traces.chain(trace_id))

    @r.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        await websocket.accept()
        client = engine.hub.connect()
        try:
            await websocket.send_text(json.dumps(SnapshotMessage(state=engine.state.snapshot()).wire()))
            for text in engine.hub.replay():
                await websocket.send_text(text)

            async def reader() -> None:
                while True:
                    raw = await websocket.receive_text()
                    try:
                        msg: dict[str, Any] = json.loads(raw)
                    except ValueError:
                        continue
                    if msg.get("type") == "focus":
                        engine.focus_room = msg.get("room")
                        engine.bus.emit("client.focus", engine.focus_room)

            async def writer() -> None:
                while True:
                    await websocket.send_text(await client.queue.get())

            tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                with contextlib.suppress(WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
                    t.result()
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            engine.hub.disconnect(client)

    return r


def create_app(engine: Engine | None = None, *, load_plugins: bool = True, **plugin_kwargs: Any) -> FastAPI:
    engine = engine or Engine()
    if load_plugins and not engine.plugins:
        engine.load_plugins(**plugin_kwargs)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await engine.start()
        try:
            yield
        finally:
            await engine.stop()

    app = FastAPI(title="Homeostat engine", version=VERSION, lifespan=lifespan)
    app.state.engine = engine
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(KeyError)
    async def key_error(_: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse({"detail": str(exc.args[0]) if exc.args else "not found"}, status_code=404)

    @app.exception_handler(ValueError)
    async def value_error(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    app.include_router(core_router(engine), prefix="/engine")
    for prefix, router, _owner in engine.routers:
        app.include_router(router, prefix=f"/engine/{prefix}" if prefix else "/engine")
    return app
