import asyncio
import inspect
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger("homeostat.bus")

Handler = Callable[[Any], Any]


@dataclass
class _Sub:
    handler: Handler
    priority: int
    order: int
    owner: str | None = None


class EventBus:
    """In-process pub/sub. Sync handlers run inline in priority order; async handlers are scheduled as tasks.

    Topic "*" receives every event as a `(topic, payload)` tuple.
    """

    def __init__(self) -> None:
        self._subs: dict[str, list[_Sub]] = defaultdict(list)
        self._order = 0
        self.errors: dict[str, int] = defaultdict(int)
        self.counts: dict[str, int] = defaultdict(int)
        self._tasks: set[asyncio.Task] = set()
        self.owner: str | None = None

    def on(self, topic: str, handler: Handler, *, priority: int = 0) -> Callable[[], None]:
        self._order += 1
        sub = _Sub(handler, priority, self._order, self.owner)
        subs = self._subs[topic]
        subs.append(sub)
        subs.sort(key=lambda s: (s.priority, s.order))

        def off() -> None:
            if sub in self._subs[topic]:
                self._subs[topic].remove(sub)

        return off

    def emit(self, topic: str, payload: Any = None) -> None:
        self.counts[topic] += 1
        for sub in list(self._subs.get(topic, ())):
            self._call(topic, sub, payload)
        if topic != "*":
            for sub in list(self._subs.get("*", ())):
                self._call(topic, sub, (topic, payload))

    def _call(self, topic: str, sub: _Sub, payload: Any) -> None:
        try:
            result = sub.handler(payload)
            if inspect.isawaitable(result):
                self._schedule(topic, result)
        except Exception:
            self.errors[topic] += 1
            log.exception("bus handler failed for %s", topic)

    def remove_owner(self, owner: str) -> int:
        removed = 0
        for topic, subs in self._subs.items():
            keep = [s for s in subs if s.owner != owner]
            removed += len(subs) - len(keep)
            self._subs[topic] = keep
        return removed

    def _schedule(self, topic: str, awaitable: Any) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(awaitable)
            return

        async def guarded() -> None:
            try:
                await awaitable
            except Exception:
                self.errors[topic] += 1
                log.exception("async bus handler failed for %s", topic)

        task = loop.create_task(guarded())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def topics(self) -> list[str]:
        return sorted(t for t, subs in self._subs.items() if subs)
