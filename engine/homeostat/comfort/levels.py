import math
from dataclasses import dataclass, field

LIGHT_ROOM_LUX = {
    "living": 150.0,
    "kitchen": 300.0,
    "bedroom": 100.0,
    "study": 400.0,
    "bathroom": 200.0,
    "hall": 100.0,
    "landing": 100.0,
    "other": 150.0,
}
LIGHT_TIME = {"morning": 0.9, "day": 1.0, "evening": 0.7, "night": 0.15}
LIGHT_ACTIVITY = {"focus": 1.6, "relax": 0.6, "active": 1.2, "sleep": 0.02, "general": 1.0}

VOLUME_ROOM_DB = {
    "living": 58.0,
    "kitchen": 60.0,
    "bedroom": 50.0,
    "study": 50.0,
    "bathroom": 55.0,
    "hall": 55.0,
    "landing": 55.0,
    "other": 55.0,
}
VOLUME_TIME = {"morning": -2.0, "day": 0.0, "evening": -2.0, "night": -10.0}
VOLUME_ACTIVITY = {"focus": -8.0, "relax": 0.0, "active": 3.0, "sleep": -20.0, "general": 0.0}

LIGHT_RANGE = (0.0, 800.0)
VOLUME_RANGE = (30.0, 75.0)

ACTIVITY_GROUPS = {
    "sleep": ("sleep", "nap", "bed"),
    "focus": ("work", "study", "read", "computer", "desk", "homework", "office", "call", "meeting", "laptop", "focus"),
    "relax": ("tv", "relax", "watch", "sofa", "film", "movie", "music", "chill", "rest", "lounge", "game", "sit"),
    "active": (
        "cook",
        "clean",
        "exercise",
        "workout",
        "chore",
        "laundry",
        "dish",
        "wash",
        "tidy",
        "hoover",
        "vacuum",
        "shower",
        "bath",
        "dress",
        "walk",
        "kettle",
        "breakfast",
        "dinner",
        "lunch",
        "eat",
    ),
}


def time_bucket(hour: float) -> str:
    h = hour % 24
    if 6 <= h < 9:
        return "morning"
    if 9 <= h < 17:
        return "day"
    if 17 <= h < 23:
        return "evening"
    return "night"


def activity_group(activity: str | None) -> str:
    a = (activity or "").lower()
    for group, words in ACTIVITY_GROUPS.items():
        if any(w in a for w in words):
            return group
    return "general"


def bucket_key(room_kind: str, hour: float, activity: str | None) -> str:
    return f"{room_kind}|{time_bucket(hour)}|{activity_group(activity)}"


@dataclass
class LevelPrefs:
    """Per-person preferred level for light (lux, modelled in log space) or volume (dB), conditioned on
    room kind x time bucket x activity group. person_bias is a lux multiplier for light and a dB offset for
    volume. Priors are documented defaults; offsets are learned from feedback."""

    dimension: str
    person_bias: float
    tolerance_frac: float
    global_offset: float = 0.0
    offsets: dict[str, float] = field(default_factory=dict)
    precision: dict[str, float] = field(default_factory=dict)
    observations: int = 0

    @property
    def unit(self) -> str:
        return "lx" if self.dimension == "light" else "dB"

    def _prior(self, room_kind: str, hour: float, activity: str | None) -> float:
        tb, ag = time_bucket(hour), activity_group(activity)
        if self.dimension == "light":
            lux = LIGHT_ROOM_LUX.get(room_kind, LIGHT_ROOM_LUX["other"]) * LIGHT_TIME[tb] * LIGHT_ACTIVITY[ag]
            return math.log(max(lux * self.person_bias, 1.0))
        return (
            VOLUME_ROOM_DB.get(room_kind, VOLUME_ROOM_DB["other"])
            + VOLUME_TIME[tb]
            + VOLUME_ACTIVITY[ag]
            + self.person_bias
        )

    def _baseline(self, room_kind: str) -> float:
        return self._prior(room_kind, 12.0, None)

    def _internal(self, room_kind: str, hour: float, activity: str | None) -> float:
        key = bucket_key(room_kind, hour, activity)
        return self._prior(room_kind, hour, activity) + self.global_offset + self.offsets.get(key, 0.0)

    def _to_level(self, v: float) -> float:
        return math.exp(v) if self.dimension == "light" else v

    def _from_level(self, level: float) -> float:
        return math.log(max(level, 1.0)) if self.dimension == "light" else level

    def ideal(self, room_kind: str, hour: float, activity: str | None) -> float:
        lo, hi = LIGHT_RANGE if self.dimension == "light" else VOLUME_RANGE
        return float(min(max(self._to_level(self._internal(room_kind, hour, activity)), lo), hi))

    def tolerance(self, ideal: float) -> float:
        if self.dimension == "light":
            return max(self.tolerance_frac * ideal, 15.0)
        return self.tolerance_frac

    def context_shift(self, room_kind: str, hour: float, activity: str | None) -> tuple[str, float]:
        base = self._to_level(self._baseline(room_kind) + self.global_offset)
        now = self.ideal(room_kind, hour, activity)
        return f"{time_bucket(hour)}, {activity_group(activity)} vs daytime baseline in {room_kind}", now - base

    def step(self, magnitude: float) -> float:
        return (0.3 if self.dimension == "light" else 3.0) * magnitude

    def max_change(self) -> float:
        return 0.35 if self.dimension == "light" else 4.0

    def update(
        self, room_kind: str, hour: float, activity: str | None, measured: float, direction: int, magnitude: float
    ) -> bool:
        """One-sided, bounded nudge toward `measured` moved in the asked direction. Returns False if the current
        preference already agrees with the complaint (only the room setting is wrong, nothing to learn)."""
        key = bucket_key(room_kind, hour, activity)
        cur = self._internal(room_kind, hour, activity)
        wanted = self._from_level(measured) + direction * self.step(magnitude)
        gap = wanted - cur
        if gap * direction <= 0:
            return False
        prec = self.precision.get(key, 1.0)
        frac = max(magnitude / (prec + magnitude), 0.25)
        delta = max(-self.max_change(), min(self.max_change(), frac * gap))
        self.offsets[key] = self.offsets.get(key, 0.0) + 0.75 * delta
        self.global_offset += 0.25 * delta
        self.precision[key] = prec + magnitude
        self.observations += 1
        return True

    def vector(self, room_kind: str, hour: float, activity: str | None) -> list[float]:
        ideal = self.ideal(room_kind, hour, activity)
        return [
            round(ideal, 3),
            round(self.tolerance(ideal), 3),
            round(self.global_offset, 4),
            round(self.offsets.get(bucket_key(room_kind, hour, activity), 0.0), 4),
        ]

    def dump(self) -> dict:
        return {
            "dimension": self.dimension,
            "unit": self.unit,
            "personBias": self.person_bias,
            "toleranceFrac": self.tolerance_frac,
            "globalOffset": round(self.global_offset, 4),
            "offsets": {k: round(v, 4) for k, v in self.offsets.items()},
            "observations": self.observations,
        }
