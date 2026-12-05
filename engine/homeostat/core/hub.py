import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

from pydantic import BaseModel

from ..models.messages import ENGINE_MESSAGE

log = logging.getLogger("homeostat.hub")

REPLAY_TYPES = ("csi.window", "power.frame", "flows", "comfort", "plan", "hardware", "modules", "intelligence")


class Client:
    def __init__(self, maxsize: int = 512) -> None:
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=maxsize)
        self.dropped = 0

    def put(self, text: str) -> None:
        while True:
            try:
                self.queue.put_nowait(text)
                return
            except asyncio.QueueFull:
                try:
                    self.queue.get_nowait()
                    self.dropped += 1
                except asyncio.QueueEmpty:
                    return


class WsHub:
    """Fans typed EngineMessages out to WebSocket clients. Keeps the last message per type for late joiners."""

    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self.last: dict[str, str] = {}
        self.sent: dict[str, int] = defaultdict(int)
        self.listeners: list[Any] = []

    def publish(self, message: BaseModel | dict[str, Any]) -> None:
        if isinstance(message, dict):
            message = ENGINE_MESSAGE.validate_python(message)
        mtype = message.type  # type: ignore[attr-defined]
        text = json.dumps(message.model_dump(mode="json", by_alias=True), separators=(",", ":"))
        self.sent[mtype] += 1
        if mtype in REPLAY_TYPES:
            self.last[mtype] = text
        for listener in list(self.listeners):
            try:
                listener(mtype, text)
            except Exception:
                log.exception("hub listener failed")
        for client in list(self.clients):
            client.put(text)

    def connect(self) -> Client:
        client = Client()
        self.clients.add(client)
        return client

    def disconnect(self, client: Client) -> None:
        self.clients.discard(client)

    def replay(self) -> list[str]:
        return [self.last[t] for t in REPLAY_TYPES if t in self.last]
