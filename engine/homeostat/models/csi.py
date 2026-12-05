from typing import Literal

from .base import Model
from .core import DataSource


class Keypoint(Model):
    name: str
    x: float
    y: float
    c: float | None = None


class CsiPose(Model):
    kind: Literal["regressed", "prior"]
    label: str
    keypoints: list[Keypoint]
    edges: list[tuple[int, int]]
    source: DataSource


class CsiBreathing(Model):
    bpm: float
    confidence: float
    trace: list[float]
    sample_rate_hz: float
    source: DataSource


class CsiPresence(Model):
    occupied: bool
    prob: float


class CsiActivity(Model):
    label: str
    confidence: float
    probs: dict[str, float]


class CsiInference(Model):
    presence: CsiPresence
    activity: CsiActivity
    pose: CsiPose | None = None
    breathing: CsiBreathing | None = None
    model: str
    latency_ms: float


class CsiTruth(Model):
    activity: str | None = None
    person: str | None = None
    sample_id: str | None = None


class CsiWindow(Model):
    id: str
    t: str
    room: str
    link: str
    subcarriers: int
    samples: int
    sample_rate_hz: float
    amplitude: list[list[float]]
    inference: CsiInference
    truth: CsiTruth | None = None
    source: DataSource


class CsiSample(Model):
    id: str
    activity: str
    dataset: str
    duration_s: float
    subcarriers: int
    source: DataSource


class CsiSamplesResponse(Model):
    samples: list[CsiSample]
    activities: list[str]


class CsiInferRequest(Model):
    sample_id: str | None = None
    room: str | None = None
    activity: str | None = None


class CsiInferResponse(Model):
    window: CsiWindow
