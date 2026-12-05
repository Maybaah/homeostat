from typing import Literal

from .base import Model
from .core import DataSource

Carried = Literal["phone", "watch", "beacon"]
ComfortDimension = Literal["temperature", "light", "volume"]
ComfortMethod = Literal["empty", "single", "compromise"]


class Clothing(Model):
    label: str
    clo: float


class PreferenceSummary(Model):
    temp_c: float
    light: float
    volume: float


class PrefUpdate(Model):
    t: str
    room: str
    dimension: ComfortDimension
    direction: Literal[-1, 1]
    magnitude: float
    text: str | None = None
    before: list[float]
    after: list[float]
    summary_before: PreferenceSummary
    summary_after: PreferenceSummary
    trace_id: str | None = None


class PreferenceVector(Model):
    latent: list[float]
    summary: PreferenceSummary
    confidence: float
    updates: list[PrefUpdate] = []


class Person(Model):
    id: str
    name: str
    color: str
    carries: list[Carried]
    clothing: Clothing
    prefs: PreferenceVector
    traits: list[str] | None = None
    bio: str | None = None
    sleeps_in: str | None = None


class ContextShift(Model):
    reason: str
    delta: float


class PersonComfort(Model):
    person: str
    ideal: float
    tolerance: float
    weight: float
    dissatisfaction: float
    context_shift: ContextShift | None = None


class ComfortDecision(Model):
    room: str
    dimension: ComfortDimension
    target: float
    unit: str
    method: ComfortMethod
    per_person: list[PersonComfort]
    explanation: str
    trace_id: str
    source: DataSource | None = None


class ComfortResponse(Model):
    decisions: list[ComfortDecision]


class FeedbackRequest(Model):
    person: str
    text: str
    room: str | None = None


class FeedbackIntent(Model):
    person: str
    dimension: ComfortDimension
    direction: Literal[-1, 1]
    magnitude: float
    parser: Literal["claude-cli", "gemini", "deterministic"]


class FeedbackResponse(Model):
    intent: FeedbackIntent
    room: str
    before: PreferenceVector
    after: PreferenceVector
    trace_id: str


class CreatePersonRequest(Model):
    id: str | None = None
    name: str
    color: str | None = None
    carries: list[Carried] | None = None
    clothing: Clothing | None = None
    traits: list[str] | None = None


class UpdatePersonRequest(Model):
    name: str | None = None
    color: str | None = None
    carries: list[Carried] | None = None
    clothing: Clothing | None = None
    traits: list[str] | None = None
    bio: str | None = None
    sleeps_in: str | None = None


class PeopleResponse(Model):
    people: list[Person]
