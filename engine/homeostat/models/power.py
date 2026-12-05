from .base import Model
from .core import DataSource

KNOWN_APPLIANCES = ("kettle", "fridge", "washing_machine", "dishwasher", "microwave")


class ApplianceEstimate(Model):
    id: str
    label: str
    room: str | None = None
    estimate_w: float
    truth_w: float | None = None
    on: bool
    confidence: float | None = None
    source: DataSource


class PowerTruth(Model):
    total_w: float
    per_appliance: dict[str, float]


class PowerFrame(Model):
    t: str
    aggregate_w: float
    residual_w: float
    appliances: list[ApplianceEstimate]
    truth: PowerTruth | None = None
    model: str
    source: DataSource


class PowerHistoryResponse(Model):
    frames: list[PowerFrame]
