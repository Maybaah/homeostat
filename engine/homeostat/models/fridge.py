from typing import Literal

from .base import Model
from .core import DataSource

FridgePath = Literal["claude-cli", "gemini", "local-clip", "fallback"]


class Box(Model):
    x: float
    y: float
    w: float
    h: float


class Ingredient(Model):
    name: str
    confidence: float
    box: Box | None = None


class DishIdea(Model):
    name: str
    uses: list[str]
    missing: list[str]
    minutes: float | None = None
    url: str | None = None
    steps: list[str] | None = None
    coverage: float | None = None


class FridgeAnalysis(Model):
    id: str
    t: str
    path: FridgePath
    ingredients: list[Ingredient]
    dishes: list[DishIdea]
    image_url: str | None = None
    latency_ms: float
    source: DataSource
    image_source: Literal["upload", "camera"] | None = None
    note: str | None = None
    model: str | None = None


class FridgeAnalyzeRequest(Model):
    image: str | None = None
    use_latest_frame: bool | None = None


class FridgeAnalyzeResponse(Model):
    analysis: FridgeAnalysis
