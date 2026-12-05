from __future__ import annotations

from typing import Any

from ..models.hardware import CalibrationState, HardwareDevice


class Calibration:
    """BLE fingerprinting walk: while active, each scanner's RSSI of the walker's beacon is averaged per room."""

    def __init__(self) -> None:
        self.active = False
        self.person: str | None = None
        self.room: str | None = None
        self.beacon: str | None = None
        self.started_at: str | None = None
        self.samples = 0
        self.sums: dict[str, dict[str, list[float]]] = {}

    def start(self, person: str | None, room: str | None, beacon: str | None, now: str) -> None:
        if not self.active:
            self.started_at = now
            self.samples = 0
        self.active = True
        self.person = person
        self.room = room
        self.beacon = beacon

    def stop(self) -> None:
        self.active = False
        self.room = None

    def matches(self, beacon: str) -> bool:
        b = beacon.lower()
        if self.beacon:
            return b == self.beacon.lower()
        return bool(self.person) and (b == self.person.lower() or b.startswith(self.person.lower() + "-"))

    def observe(self, dev: HardwareDevice, payload: dict[str, Any], now: str) -> None:
        if not self.active or not self.room:
            return
        scanner = dev.room or dev.id
        for r in payload.get("readings", []):
            if self.matches(str(r.get("beacon", ""))):
                acc = self.sums.setdefault(self.room, {}).setdefault(scanner, [0.0, 0.0])
                acc[0] += float(r["rssi"])
                acc[1] += 1
                self.samples += 1

    def state(self) -> CalibrationState:
        fp = {
            room: {s: round(v[0] / v[1], 1) for s, v in scanners.items() if v[1]}
            for room, scanners in self.sums.items()
        }
        counts = {room: int(sum(v[1] for v in scanners.values())) for room, scanners in self.sums.items()}
        return CalibrationState(
            active=self.active,
            person=self.person,
            room=self.room,
            beacon=self.beacon,
            started_at=self.started_at,
            samples=self.samples,
            fingerprints=fp,
            counts=counts,
        )
