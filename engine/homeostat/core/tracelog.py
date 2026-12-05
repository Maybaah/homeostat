from collections import deque
from collections.abc import Callable
from typing import Any

from ..models.core import DataSource
from ..models.messages import TraceMessage
from ..models.trace import TraceEvent, TraceStage


class TraceLog:
    def __init__(self, publish: Callable[[Any], None], now: Callable[[], str], maxlen: int = 5000) -> None:
        self._events: deque[TraceEvent] = deque(maxlen=maxlen)
        self._index: dict[str, TraceEvent] = {}
        self._publish = publish
        self._now = now
        self._counter = 0

    def add(
        self,
        stage: TraceStage,
        module: str,
        title: str,
        *,
        source: DataSource,
        detail: str | None = None,
        room: str | None = None,
        person: str | None = None,
        causes: list[str] | None = None,
        latency_ms: float | None = None,
        data: dict[str, Any] | None = None,
    ) -> str:
        self._counter += 1
        event = TraceEvent(
            id=f"tr-{self._counter}",
            t=self._now(),
            stage=stage,
            module=module,
            title=title,
            detail=detail,
            room=room,
            person=person,
            causes=[c for c in (causes or []) if c] or None,
            latency_ms=latency_ms,
            data=data,
            source=source,
        )
        if len(self._events) == self._events.maxlen:
            self._index.pop(self._events[0].id, None)
        self._events.append(event)
        self._index[event.id] = event
        self._publish(TraceMessage(event=event))
        return event.id

    def get(self, trace_id: str) -> TraceEvent | None:
        return self._index.get(trace_id)

    def recent(
        self, limit: int = 100, *, stage: str | None = None, module: str | None = None, room: str | None = None
    ) -> list[TraceEvent]:
        out: list[TraceEvent] = []
        for event in reversed(self._events):
            if stage and event.stage != stage:
                continue
            if module and event.module != module:
                continue
            if room and event.room != room:
                continue
            out.append(event)
            if len(out) >= limit:
                break
        out.reverse()
        return out

    def chain(self, trace_id: str, max_depth: int = 50) -> list[TraceEvent]:
        seen: set[str] = set()
        out: list[TraceEvent] = []
        frontier = [trace_id]
        depth = 0
        while frontier and depth < max_depth:
            nxt: list[str] = []
            for tid in frontier:
                if tid in seen:
                    continue
                seen.add(tid)
                event = self._index.get(tid)
                if event is None:
                    continue
                out.append(event)
                nxt.extend(event.causes or [])
            frontier = nxt
            depth += 1
        return out

    def __len__(self) -> int:
        return len(self._events)
