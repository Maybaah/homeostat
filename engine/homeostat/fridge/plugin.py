from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import time
from collections import OrderedDict
from typing import Any, Literal

from fastapi import HTTPException, Query, Request

from ..core import Engine
from ..llm import claude_cli, remote_order
from ..llm import provider as llm_provider
from ..llm.claude_cli import CLAUDE, VISION_MODEL, VISION_TIMEOUT
from ..models.core import DataSource, ModelCard, ModuleInfo
from ..models.fridge import Box, DishIdea, FridgeAnalysis, FridgeAnalyzeRequest, FridgeAnalyzeResponse, Ingredient
from ..worker import WorkerError, describe
from .gemini import PROMPT, SCHEMA, SYSTEM, GeminiClient, shrink
from .recipes import RECIPE_SOURCE, canonical_item, load_recipes, suggest
from .recognize import ARTIFACTS, ImageError, LocalRecognizer, sniff

AREA = "fridge"
CLIP_MODULE = "fridge.clip"
RECIPES_MODULE = "fridge.recipes"
GEMINI_MODULE = "fridge.gemini"

log = logging.getLogger("homeostat.fridge")


def load_card() -> dict[str, Any]:
    p = ARTIFACTS / "card.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def decode_data_url(s: str) -> bytes:
    if s.startswith("data:"):
        s = s.split(",", 1)[-1]
    try:
        return base64.b64decode(s, validate=False)
    except ValueError as e:
        raise HTTPException(422, "image is not valid base64") from e


def setup(engine: Engine) -> None:
    rec = LocalRecognizer.from_card()
    gem = GeminiClient()
    claude_cli.register(engine, AREA)
    card = load_card()
    recipes = load_recipes()
    cache: OrderedDict[str, FridgeAnalysis] = OrderedDict()
    counter = {"n": 0}

    clip_card = None
    if card:
        clip_card = ModelCard(
            architecture=card["architecture"],
            trained_on=card["trainedOn"],
            split=card["split"],
            metrics={k: float(v) for k, v in card["metrics"].items()},
            artifact=card.get("artifact"),
        )
    engine.register(
        ModuleInfo(
            id=CLIP_MODULE,
            area=AREA,
            label="Fridge item recognition (local CLIP)",
            kind="model",
            status="ready" if rec.available else "degraded",
            source=DataSource(kind="dataset", name="OpenAI CLIP zero-shot", note=f"{rec.model}, ONNX, no fine-tuning"),
            description="Zero-shot CLIP over multi-scale crops of the fridge photo, scored against a "
            "vocabulary of common fridge foods; used when Gemini is not available."
            + (
                ""
                if rec.available
                else " Weights missing: run `uv run --project engine python -m homeostat.fridge.fetch_model`."
            ),
            card=clip_card,
        )
    )
    engine.register(
        ModuleInfo(
            id=RECIPES_MODULE,
            area=AREA,
            label="Dish ideas by ingredient overlap",
            kind="algorithm",
            status="ready" if recipes else "degraded",
            source=DataSource(
                kind="dataset", name=RECIPE_SOURCE["name"], note=f"{len(recipes)} recipes, {RECIPE_SOURCE['licence']}"
            ),
            description="Ranks bundled recipes by the share of their fridge ingredients that were seen, then by fewest "
            "missing items. Pantry staples (salt, oil, flour, rice, pasta, spices) are assumed.",
        )
    )
    engine.register(
        ModuleInfo(
            id=GEMINI_MODULE,
            area=AREA,
            label="Fridge vision (Gemini via Worker)",
            kind="model",
            status="degraded",
            source=DataSource(kind="api", name="Gemini structured output", note="Worker POST /api/json"),
            description="Sends the photo to the Worker's structured JSON route; used first when the Worker has a key.",
        )
    )

    async def refresh_gemini() -> None:
        ok, _ = await gem.available()
        engine.modules.set_status(GEMINI_MODULE, "ready" if ok else "degraded")

    engine.on_startup(refresh_gemini)
    engine.every(60.0, refresh_gemini)

    def image_origin() -> tuple[bytes, str, DataSource, str]:
        cam = engine.service("hardware.camera")
        sf = cam.latest() if cam else None
        if sf is None:
            raise HTTPException(409, "no camera frame yet; post one to /engine/hardware/camera/frame or upload a photo")
        reg = engine.service("hardware.registry")
        dev = reg.get(sf.meta.device) if reg else None
        if dev is not None and dev.simulated:
            src = DataSource(
                kind="dataset", name="CC fridge photos via camera simulator", note="tools/sim-devices/assets/fridge"
            )
        else:
            src = DataSource(kind="live-hardware", name=f"camera {sf.meta.device}")
        return sf.data, sf.meta.url, src, sf.meta.id

    def run_local(data: bytes) -> tuple[list[Ingredient], dict]:
        dets, info = rec.detect(data)
        engine.modules.record(CLIP_MODULE, info["ms"])
        items = [Ingredient(name=d.name, confidence=round(d.confidence, 3), box=Box(**d.box)) for d in dets]
        return items, info

    def dishes_for(names: set[str]) -> list[DishIdea]:
        t0 = time.perf_counter()
        out = []
        matches = suggest(names, limit=5, min_uses=2) if len(names) >= 2 else []
        for m in matches or suggest(names, limit=5):
            out.append(
                DishIdea(
                    name=m.recipe["title"],
                    uses=m.uses,
                    missing=m.missing,
                    minutes=m.recipe.get("minutes"),
                    url=m.recipe.get("url"),
                    steps=m.recipe.get("steps"),
                    coverage=round(m.coverage, 2),
                )
            )
        engine.modules.record(RECIPES_MODULE, (time.perf_counter() - t0) * 1000)
        return out

    def from_llm(g: dict[str, Any], name: str) -> tuple[list[Ingredient], list[DishIdea]]:
        items = [
            Ingredient(
                name=str(i["name"]).strip().lower(),
                confidence=float(i.get("confidence", 0.5)),
                box=Box(**i["box"]) if isinstance(i.get("box"), dict) else None,
            )
            for i in g.get("items", [])
            if isinstance(i, dict) and str(i.get("name", "")).strip()
        ]
        dishes = [
            DishIdea(
                name=d["title"],
                uses=list(d.get("uses", [])),
                missing=list(d.get("missing", [])),
                minutes=d.get("minutes"),
                steps=list(d.get("steps", [])),
            )
            for d in g.get("dishes", [])
            if isinstance(d, dict) and d.get("title")
        ]
        if not items:
            raise WorkerError(f"{name} listed no items: {json.dumps(g)[:200]}")
        return items, dishes

    async def analyze_bytes(
        data: bytes,
        origin: DataSource,
        image_source: str,
        image_url: str | None,
        want: Literal["auto", "claude", "gemini", "local"],
    ) -> FridgeAnalysis:
        try:
            media_type = sniff(data)
        except ImageError as e:
            raise HTTPException(422, str(e)) from e
        digest = hashlib.sha1(data).hexdigest() + want
        if digest in cache:
            cache.move_to_end(digest)
            return cache[digest]
        t0 = time.perf_counter()
        notes: list[str] = []
        result: FridgeAnalysis | None = None
        sense_id = engine.trace(
            "sense", AREA, f"fridge photo ({image_source}, {len(data) // 1024} kB)", room="kitchen", source=origin
        )
        if want == "local":
            providers: list[str] = []
        elif want in ("claude", "gemini"):
            providers = [want]
        else:
            providers = remote_order()
        for provider in providers:
            name = "Claude" if provider == "claude" else "Gemini"
            module = claude_cli.MODULE if provider == "claude" else GEMINI_MODULE
            if provider == "claude":
                ok, why = CLAUDE.available()
            else:
                ok, why = await gem.available()
            if not ok:
                notes.append(f"{name} not used: {why}")
                continue
            t1 = time.perf_counter()
            try:
                if provider == "claude":
                    try:
                        small, small_type = shrink(data)
                    except OSError:
                        small, small_type = data, media_type
                    g, used = await asyncio.to_thread(
                        CLAUDE.ask,
                        system=SYSTEM,
                        text=PROMPT,
                        schema=SCHEMA,
                        model=VISION_MODEL,
                        timeout=VISION_TIMEOUT,
                        image=small,
                        media_type=small_type,
                    )
                    source = DataSource(kind="api", name="Claude Code CLI", note=used or VISION_MODEL)
                else:
                    g = await gem.analyze(data, media_type)
                    used = gem.model
                    source = DataSource(kind="api", name="Gemini via Worker", note=used or None)
                items, dishes = from_llm(g, name)
                ms = (time.perf_counter() - t1) * 1000
                engine.modules.record(module, ms)
                engine.modules.set_status(module, "ready")
                result = FridgeAnalysis(
                    id="",
                    t="",
                    path="claude-cli" if provider == "claude" else "gemini",
                    ingredients=items,
                    dishes=dishes,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    source=source,
                    model=used,
                )
                break
            except Exception as e:  # noqa: BLE001
                reason = f"{type(e).__name__}: {str(e)[:200]}" if provider == "claude" else describe(e)
                log.warning("%s fridge path failed after %.1f s: %s", provider, time.perf_counter() - t1, reason)
                notes.append(f"{name} failed ({reason})")
                engine.modules.set_status(module, "degraded")
                if provider == "claude":
                    CLAUDE.failed(reason)
        if result is None and providers and notes:
            notes[-1] += "; used the local model"
        if result is None and want in ("claude", "gemini") and not rec.available:
            raise HTTPException(503, "; ".join(notes) or f"{want} path unavailable")
        if result is None:
            if rec.available:
                try:
                    items, info = await asyncio.to_thread(run_local, data)
                except ImageError as e:
                    raise HTTPException(422, str(e)) from e
                names = {n for n in (canonical_item(i.name) for i in items) if n}
                dishes = dishes_for(names)
                result = FridgeAnalysis(
                    id="",
                    t="",
                    path="local-clip",
                    ingredients=items,
                    dishes=dishes,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    source=DataSource(
                        kind="dataset",
                        name=f"CLIP zero-shot ({rec.model}) + Public Domain Recipes",
                        note=f"{info['crops']} crops; threshold {rec.threshold}",
                    ),
                    model=rec.model,
                )
            else:
                notes.append(
                    "local CLIP weights missing: uv run --project engine python -m homeostat.fridge.fetch_model"
                )
                result = FridgeAnalysis(
                    id="",
                    t="",
                    path="fallback",
                    ingredients=[],
                    dishes=[],
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    source=DataSource(kind="synthetic", name="no recogniser available", note="nothing was recognised"),
                )
        counter["n"] += 1
        result.id = f"fridge-{counter['n']}"
        result.t = engine.clock.iso()
        result.image_source = image_source  # type: ignore[assignment]
        result.image_url = image_url
        result.note = "; ".join(notes) or None
        module = {"claude-cli": claude_cli.MODULE, "gemini": GEMINI_MODULE, "local-clip": CLIP_MODULE}.get(
            result.path, AREA
        )
        engine.trace(
            "infer",
            module,
            f"fridge: {len(result.ingredients)} items, {len(result.dishes)} dish ideas ({result.path})",
            detail=", ".join(i.name for i in result.ingredients[:10]) or None,
            room="kitchen",
            causes=[sense_id],
            latency_ms=result.latency_ms,
            data={
                "path": result.path,
                "items": [i.name for i in result.ingredients],
                "dishes": [d.name for d in result.dishes],
            },
            source=result.source,
        )
        engine.bus.emit("fridge.analysis", result)
        if not notes:
            cache[digest] = result
        while len(cache) > 16:
            cache.popitem(last=False)
        return result

    r = engine.router("fridge")

    @r.post("/analyze", response_model=FridgeAnalyzeResponse)
    async def analyze(
        request: Request, path: Literal["auto", "claude", "gemini", "local"] = Query("auto")
    ) -> FridgeAnalyzeResponse:
        ctype = request.headers.get("content-type", "")
        if ctype.startswith("image/") or ctype == "application/octet-stream":
            data = await request.body()
            if not data:
                raise HTTPException(422, "empty image body")
            origin = DataSource(kind="browser", name="uploaded photo")
            return FridgeAnalyzeResponse(analysis=await analyze_bytes(data, origin, "upload", None, path))
        raw = await request.body()
        try:
            body = FridgeAnalyzeRequest.model_validate_json(raw or b"{}")
        except ValueError as e:
            raise HTTPException(422, f"bad request body: {e}") from e
        if body.image:
            data = decode_data_url(body.image)
            origin = DataSource(kind="browser", name="uploaded photo")
            return FridgeAnalyzeResponse(analysis=await analyze_bytes(data, origin, "upload", None, path))
        data, url, origin, _ = image_origin()
        return FridgeAnalyzeResponse(analysis=await analyze_bytes(data, origin, "camera", url, path))

    @r.get("/card")
    def fridge_card() -> dict[str, Any]:
        return card or {"detail": "no card yet"}

    @r.get("/status")
    async def fridge_status() -> dict[str, Any]:
        ok, why = await gem.available()
        return {
            "llm": llm_provider(),
            "claude": dict(zip(("available", "reason"), CLAUDE.available(), strict=True), model=CLAUDE.model),
            "gemini": {"available": ok, "reason": why, "worker": gem.base},
            "local": {"available": rec.available, "model": rec.model, "missing": rec.missing()},
            "recipes": {"count": len(recipes), **RECIPE_SOURCE},
        }
