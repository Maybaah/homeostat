import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from ..models.core import ModuleInfo, ModuleStats, ModuleStatus


class ModuleRegistry:
    """Models and algorithms shown on the Processes view, with live call and latency stats."""

    def __init__(self, on_change: Callable[[], None]) -> None:
        self._modules: dict[str, ModuleInfo] = {}
        self._on_change = on_change
        self.dirty = False

    def register(self, info: ModuleInfo) -> ModuleInfo:
        self._modules[info.id] = info
        self._on_change()
        return info

    def unregister(self, module_id: str) -> None:
        if self._modules.pop(module_id, None) is not None:
            self._on_change()

    def get(self, module_id: str) -> ModuleInfo | None:
        return self._modules.get(module_id)

    def all(self) -> list[ModuleInfo]:
        return list(self._modules.values())

    def by_area(self, area: str) -> list[ModuleInfo]:
        return [m for m in self._modules.values() if m.area == area]

    def set_status(self, module_id: str, status: ModuleStatus) -> None:
        info = self._modules.get(module_id)
        if info and info.status != status:
            info.status = status
            self._on_change()

    def record(self, module_id: str, latency_ms: float) -> None:
        info = self._modules.get(module_id)
        if info is None:
            return
        s: ModuleStats = info.stats
        s.avg_latency_ms = (s.avg_latency_ms * s.calls + latency_ms) / (s.calls + 1)
        s.calls += 1
        s.last_run_at = datetime.now().isoformat(timespec="seconds")
        self.dirty = True

    @contextmanager
    def timed(self, module_id: str) -> Iterator[dict[str, Any]]:
        box: dict[str, Any] = {}
        start = time.perf_counter()
        try:
            yield box
        finally:
            box["latency_ms"] = (time.perf_counter() - start) * 1000
            self.record(module_id, box["latency_ms"])
