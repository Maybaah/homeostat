from ..core import Engine
from ..models.fridge import DishIdea, FridgeAnalysis, FridgeAnalyzeRequest, FridgeAnalyzeResponse, Ingredient
from ._common import register_stub

AREA = "fridge"
MODULE = "fridge.stub"


def setup(engine: Engine) -> None:
    source = register_stub(
        engine,
        AREA,
        MODULE,
        "Fridge ingredients and dish ideas",
        "Returns a fixed example list; the fridge area replaces it with recognition.",
        "fixed example, the image is not looked at",
        kind="model",
    )
    counter = {"n": 0}
    r = engine.router("fridge")

    @r.post("/analyze", response_model=FridgeAnalyzeResponse)
    def analyze(body: FridgeAnalyzeRequest) -> FridgeAnalyzeResponse:
        counter["n"] += 1
        ingredients = [
            Ingredient(name=n, confidence=c)
            for n, c in [("eggs", 0.9), ("milk", 0.85), ("cheddar", 0.7), ("spinach", 0.6), ("tomatoes", 0.55)]
        ]
        dishes = [
            DishIdea(name="Spinach and cheddar omelette", uses=["eggs", "spinach", "cheddar"], missing=[], minutes=15),
            DishIdea(name="Shakshuka", uses=["eggs", "tomatoes"], missing=["onion", "cumin"], minutes=30),
        ]
        engine.trace("infer", MODULE, "fridge analysed (stub example)", data={"ingredients": len(ingredients)})
        engine.modules.record(MODULE, 1.0)
        return FridgeAnalyzeResponse(
            analysis=FridgeAnalysis(
                id=f"fridge-{counter['n']}",
                t=engine.clock.iso(),
                path="fallback",
                ingredients=ingredients,
                dishes=dishes,
                latency_ms=1.0,
                source=source,
            )
        )
