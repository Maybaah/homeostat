from __future__ import annotations

import asyncio
import inspect
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter

from ..models.core import DataSource, ModuleInfo, PluginInfo, synthetic
from ..models.messages import ModulesMessage, SnapshotMessage, TickMessage
from ..models.trace import TraceStage
from .bus import EventBus
from .clock import Clock
from .demo import DEMO_DAY
from .hub import WsHub
from .registry import ModuleRegistry
from .state import StateStore
from .tracelog import TraceLog

log = logging.getLogger("homeostat")

VERSION = "0.1.0"
DEFAULT_DAY = DEMO_DAY

PRIORITY_TWIN = -100
PRIORITY_SENSE = 0
PRIORITY_FUSE = 10
PRIORITY_DECIDE = 20
PRIORITY_ACT = 50
PRIORITY_LEARN = 80


@dataclass
class TickEvent:
    """Payload of the `tick` bus topic (2 Hz real time)."""

    t: datetime
    iso: str
    hour: float
    sim_dt: float
    real_dt: float
    n: int


@dataclass
class _Periodic:
    seconds: float
    fn: Callable[[], Any]
    owner: str | None
    task: asyncio.Task | None = None


class Engine:
    def __init__(
        self,
        *,
        seed: int | None = None,
        day: str | None = None,
        start: str | None = None,
        mode: str | None = None,
        speed: float | None = None,
        tick_hz: float = 2.0,
    ) -> None:
        seed = seed if seed is not None else int(os.environ.get("HOMEOSTAT_SEED", "418"))
        day_s = day or os.environ.get("HOMEOSTAT_DAY", DEFAULT_DAY)
        mode = mode or os.environ.get("HOMEOSTAT_MODE", "twin")
        self.bus = EventBus()
        self.hub = WsHub()
        self.clock = Clock(
            day=date.fromisoformat(day_s),
            start=start or os.environ.get("HOMEOSTAT_START", "06:30"),
            speed=speed if speed is not None else float(os.environ.get("HOMEOSTAT_SPEED", "10")),
            mode=mode,
            seed=seed,
        )  # type: ignore[arg-type]
        self.modules = ModuleRegistry(self._modules_changed)
        self.traces = TraceLog(self.hub.publish, self.clock.iso)
        self.state = StateStore(self)
        self.plugins: list[PluginInfo] = []
        self.routers: list[tuple[str, APIRouter, str | None]] = []
        self.services: dict[str, Any] = {}
        self.focus_room: str | None = None
        self.tick_hz = tick_hz
        self.ticks = 0
        self.started_at = time.time()
        self._owner: str | None = None
        self._periodic: list[_Periodic] = []
        self._startup: list[tuple[Callable[[], Any], str | None]] = []
        self._shutdown: list[tuple[Callable[[], Any], str | None]] = []
        self._snapshot_pending = False
        self._modules_pending = False
        self._last_modules_push = 0.0
        self._loop_task: asyncio.Task | None = None
        self._running = False

    # plugin API -----------------------------------------------------------------------------------------
    def trace(
        self,
        stage: TraceStage,
        module: str,
        title: str,
        *,
        detail: str | None = None,
        room: str | None = None,
        person: str | None = None,
        causes: list[str] | None = None,
        latency_ms: float | None = None,
        data: dict[str, Any] | None = None,
        source: DataSource | None = None,
    ) -> str:
        if source is None:
            info = self.modules.get(module)
            source = info.source if info else synthetic("unregistered module", note=module)
        return self.traces.add(
            stage,
            module,
            title,
            source=source,
            detail=detail,
            room=room,
            person=person,
            causes=causes,
            latency_ms=latency_ms,
            data=data,
        )

    def router(self, prefix: str, **kwargs: Any) -> APIRouter:
        r = APIRouter(**kwargs)
        self.routers.append((prefix.strip("/"), r, self._owner))
        return r

    def register(self, info: ModuleInfo) -> ModuleInfo:
        return self.modules.register(info)

    def every(self, seconds: float, fn: Callable[[], Any]) -> None:
        """Run `fn` (sync or async) every `seconds` of real time while the engine runs."""
        p = _Periodic(seconds, fn, self._owner)
        self._periodic.append(p)
        if self._running:
            p.task = asyncio.get_running_loop().create_task(self._run_periodic(p))

    def on_startup(self, fn: Callable[[], Any]) -> None:
        self._startup.append((fn, self._owner))

    def on_shutdown(self, fn: Callable[[], Any]) -> None:
        self._shutdown.append((fn, self._owner))

    def provide(self, name: str, service: Any) -> None:
        self.services[name] = service

    def service(self, name: str) -> Any:
        return self.services.get(name)

    def request_snapshot(self) -> None:
        if self._snapshot_pending:
            return
        self._snapshot_pending = True
        try:
            asyncio.get_running_loop().call_soon(self.flush)
        except RuntimeError:
            pass

    def publish_snapshot(self) -> None:
        self._snapshot_pending = False
        self.hub.publish(SnapshotMessage(state=self.state.snapshot()))

    def flush(self) -> None:
        if self._snapshot_pending:
            self.publish_snapshot()
        if self._modules_pending or (self.modules.dirty and time.monotonic() - self._last_modules_push > 2.0):
            self._modules_pending = False
            self.modules.dirty = False
            self._last_modules_push = time.monotonic()
            self.hub.publish(ModulesMessage(modules=self.modules.all()))

    def _modules_changed(self) -> None:
        self._modules_pending = True
        self.request_snapshot()

    # plugin ownership (used by the loader to roll back a failed setup) -----------------------------------
    def begin_owner(self, owner: str | None) -> None:
        self._owner = owner
        self.bus.owner = owner

    def rollback_owner(self, owner: str) -> None:
        self.bus.remove_owner(owner)
        self.routers = [r for r in self.routers if r[2] != owner]
        self._periodic = [p for p in self._periodic if p.owner != owner]
        self._startup = [s for s in self._startup if s[1] != owner]
        self._shutdown = [s for s in self._shutdown if s[1] != owner]
        self.services = {k: v for k, v in self.services.items() if getattr(v, "_owner", None) != owner}
        area = owner.split(":", 1)[-1]
        for m in self.modules.by_area(area):
            self.modules.unregister(m.id)

    def load_plugins(self, **kwargs: Any) -> list[PluginInfo]:
        from .plugins import load_plugins

        self.plugins = load_plugins(self, **kwargs)
        return self.plugins

    # running ------------------------------------------------------------------------------------------
    def step(self, real_dt: float | None = None) -> TickEvent:
        """One tick: advance the clock, emit `tick` on the bus, publish the `tick` message, flush pending."""
        real_dt = 1.0 / self.tick_hz if real_dt is None else real_dt
        sim_dt = self.clock.advance(real_dt)
        self.ticks += 1
        ev = TickEvent(
            t=self.clock.now(), iso=self.clock.iso(), hour=self.clock.hour, sim_dt=sim_dt, real_dt=real_dt, n=self.ticks
        )
        self.bus.emit("tick", ev)
        self.hub.publish(TickMessage(tick=self.state.tick()))
        self.flush()
        return ev

    def fire_periodic(self) -> None:
        for p in list(self._periodic):
            result = p.fn()
            if inspect.isawaitable(result):
                asyncio.run(result) if not _loop_running() else asyncio.ensure_future(result)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        for fn, _ in list(self._startup):
            result = fn()
            if inspect.isawaitable(result):
                await result
        loop = asyncio.get_running_loop()
        for p in self._periodic:
            p.task = loop.create_task(self._run_periodic(p))
        self._loop_task = loop.create_task(self._run())
        self.publish_snapshot()

    async def stop(self) -> None:
        self._running = False
        tasks = [p.task for p in self._periodic if p.task] + ([self._loop_task] if self._loop_task else [])
        for t in tasks:
            t.cancel()
        for t in tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        for fn, _ in list(self._shutdown):
            try:
                result = fn()
                if inspect.isawaitable(result):
                    await result
            except Exception:
                log.exception("shutdown hook failed")

    async def _run(self) -> None:
        period = 1.0 / self.tick_hz
        last = time.monotonic()
        while self._running:
            await asyncio.sleep(max(0.0, period - (time.monotonic() - last)))
            now = time.monotonic()
            dt, last = now - last, now
            try:
                self.step(min(dt, 2.0))
            except Exception:
                log.exception("tick failed")

    async def _run_periodic(self, p: _Periodic) -> None:
        while self._running:
            await asyncio.sleep(p.seconds)
            try:
                result = p.fn()
                if inspect.isawaitable(result):
                    await result
            except Exception:
                log.exception("periodic task failed")


def _loop_running() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False
