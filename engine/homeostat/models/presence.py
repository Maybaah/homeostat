from typing import Literal, get_args

from .base import Model

SensingMethod = Literal["ble", "thermal", "motion", "csi", "nilm", "audio"]
SENSING_METHODS: tuple[str, ...] = get_args(SensingMethod)


class MethodPosterior(Model):
    probs: dict[str, float]
    weight: float
    enabled: bool


class HeadingTo(Model):
    room: str
    prob: float
    eta_s: float


class ActivityBelief(Model):
    label: str
    confidence: float
    via: SensingMethod


class PresenceBelief(Model):
    person: str
    room: str
    probs: dict[str, float]
    heading_to: HeadingTo | None = None
    per_method: dict[SensingMethod, MethodPosterior] = {}
    activity: ActivityBelief | None = None
    truth_room: str | None = None


class PatchMethodsRequest(Model):
    methods: dict[SensingMethod, bool]


class MethodsResponse(Model):
    methods: dict[SensingMethod, bool]


class BeliefsResponse(Model):
    beliefs: list[PresenceBelief]
