from typing import Literal

from .base import Model
from .core import DataSource

FridgePath = Literal["gemini", "local-clip", "fallback"]


class Ingredient(Model):
    name: str
    confidence: float


class DishIdea(Model):
    name: str
    uses: list[str]
    missing: list[str]
    minutes: float | None = None
    url: str | None = None


class FridgeAnalysis(Model):
    id: str
    t: str
    path: FridgePath
    ingredients: list[Ingredient]
    dishes: list[DishIdea]
    image_url: str | None = None
    latency_ms: float
    source: DataSource


class FridgeAnalyzeRequest(Model):
    image: str | None = None
    use_latest_frame: bool | None = None


class FridgeAnalyzeResponse(Model):
    analysis: FridgeAnalysis
