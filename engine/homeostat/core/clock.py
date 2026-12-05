from datetime import date, datetime, time, timedelta

from ..models.core import ClockState, EngineMode

MIN_SPEED = 0.0
MAX_SPEED = 600.0


def parse_time(value: str, day: date) -> datetime:
    value = value.strip()
    if "T" in value or len(value) > 8:
        return datetime.fromisoformat(value).replace(tzinfo=None)
    parts = [int(p) for p in value.split(":")]
    while len(parts) < 3:
        parts.append(0)
    return datetime.combine(day, time(parts[0] % 24, parts[1], parts[2]))


class Clock:
    """Twin time (pause, speed, seek, wraps to the start of the demo day) or wall time in hardware mode."""

    def __init__(
        self,
        *,
        day: date,
        start: str = "06:30",
        speed: float = 1.0,
        playing: bool = True,
        mode: EngineMode = "twin",
        seed: int = 418,
    ) -> None:
        self.day = day
        self.mode: EngineMode = mode
        self.seed = seed
        self.speed = speed
        self.playing = playing
        self.scenario: str | None = None
        self._t = parse_time(start, day)
        self.wraps = 0

    def now(self) -> datetime:
        if self.mode == "hardware":
            return datetime.now().replace(microsecond=0)
        return self._t

    def iso(self) -> str:
        return self.now().isoformat(timespec="seconds")

    @property
    def hour(self) -> float:
        n = self.now()
        return n.hour + n.minute / 60 + n.second / 3600

    @property
    def minute_of_day(self) -> float:
        return self.hour * 60

    def day_start(self) -> datetime:
        return datetime.combine(self.day, time(0, 0))

    def advance(self, real_dt: float) -> float:
        """Advance by real seconds; returns simulated seconds elapsed."""
        if self.mode == "hardware":
            return real_dt
        if not self.playing or real_dt <= 0:
            return 0.0
        sim_dt = real_dt * self.speed
        self._t += timedelta(seconds=sim_dt)
        end = self.day_start() + timedelta(days=1)
        if self._t >= end:
            self._t = self.day_start() + (self._t - end)
            self.wraps += 1
        return sim_dt

    def play(self) -> None:
        self.playing = True

    def pause(self) -> None:
        self.playing = False

    def set_speed(self, speed: float) -> None:
        self.speed = max(MIN_SPEED, min(MAX_SPEED, float(speed)))

    def seek(self, value: str | datetime) -> None:
        t = value if isinstance(value, datetime) else parse_time(value, self.day)
        self._t = datetime.combine(self.day, t.time())

    def set_mode(self, mode: EngineMode) -> None:
        self.mode = mode

    def state(self) -> ClockState:
        return ClockState(
            t=self.iso(),
            speed=self.speed,
            playing=self.playing,
            mode=self.mode,
            seed=self.seed,
            day=self.day.isoformat(),
            scenario=self.scenario,
        )
