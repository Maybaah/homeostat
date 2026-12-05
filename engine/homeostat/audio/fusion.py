import math
from dataclasses import dataclass, field
from typing import Any

FUSE_WINDOW_S = 1.5
NODE_STALE_S = 12.0
CONFIDENCE_CAP = 0.99
QUIET_DB = -60.0


@dataclass
class Node:
    node_id: str
    node_name: str
    room: str
    seen: float
    last_seen: str
    level_db: float | None = None
    last_label: str | None = None
    last_confidence: float | None = None
    last_heard: str | None = None


class NodeRegistry:
    def __init__(self, stale_s: float = NODE_STALE_S) -> None:
        self.stale_s = stale_s
        self.nodes: dict[str, Node] = {}

    def touch(
        self, node_id: str, node_name: str, room: str, now: float, iso: str, level_db: float | None = None
    ) -> Node:
        n = self.nodes.get(node_id)
        if n is None:
            n = self.nodes[node_id] = Node(node_id, node_name, room, now, iso)
        n.node_name, n.room, n.seen, n.last_seen = node_name, room, now, iso
        if level_db is not None:
            n.level_db = level_db
        return n

    def prune(self, now: float) -> list[str]:
        gone = [k for k, n in self.nodes.items() if now - n.seen > self.stale_s]
        for k in gone:
            del self.nodes[k]
        return gone

    def live(self, now: float) -> list[Node]:
        self.prune(now)
        return list(self.nodes.values())


@dataclass
class Detection:
    node_id: str
    node_name: str
    room: str
    label: str
    class_id: str | None
    confidence: float
    level_db: float | None = None
    trace_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def score(self) -> float:
        level = QUIET_DB if self.level_db is None else max(-100.0, min(0.0, self.level_db))
        return self.confidence * math.pow(10.0, level / 40.0)


def noisy_or(confidences: list[float]) -> float:
    miss = 1.0
    for c in confidences:
        miss *= 1.0 - max(0.0, min(1.0, c))
    return min(CONFIDENCE_CAP, 1.0 - miss)


@dataclass
class Group:
    key: str
    opened: float
    detections: list[Detection] = field(default_factory=list)
    result: Any = None

    def add(self, d: Detection) -> None:
        for i, old in enumerate(self.detections):
            if old.node_id == d.node_id:
                if d.score > old.score:
                    self.detections[i] = d
                return
        self.detections.append(d)

    def winner(self) -> Detection:
        return max(self.detections, key=lambda d: d.score)

    def confidence(self) -> float:
        if len(self.detections) == 1:
            return self.detections[0].confidence
        return noisy_or([d.confidence for d in self.detections])


class Fuser:
    def __init__(self, window_s: float = FUSE_WINDOW_S) -> None:
        self.window_s = window_s
        self.open: dict[str, Group] = {}

    def offer(self, key: str, d: Detection, now: float) -> tuple[Group, bool]:
        g = self.open.get(key)
        if g is not None and now - g.opened <= self.window_s:
            g.add(d)
            return g, False
        g = Group(key, now, [d])
        self.open[key] = g
        return g, True

    def close(self, g: Group) -> Group:
        if self.open.get(g.key) is g:
            del self.open[g.key]
        return g

    def due(self, now: float) -> list[Group]:
        return [self.close(g) for g in list(self.open.values()) if now - g.opened >= self.window_s]
