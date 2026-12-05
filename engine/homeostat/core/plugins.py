from __future__ import annotations

import importlib
import logging
import os
import pkgutil
from collections.abc import Iterable
from types import ModuleType
from typing import TYPE_CHECKING

from ..models.core import PluginInfo

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger("homeostat.plugins")

AREAS: tuple[str, ...] = (
    "twin",
    "home",
    "hardware",
    "csi",
    "nilm",
    "audio",
    "presence",
    "comfort",
    "energy",
    "fridge",
)
STUB_AREAS: frozenset[str] = frozenset({"presence", "comfort", "csi", "nilm", "energy", "audio", "hardware", "fridge"})
NOT_AREAS = frozenset({"core", "models", "stubs", "tests"})


def _env_set(name: str) -> set[str]:
    return {s.strip() for s in os.environ.get(name, "").split(",") if s.strip()}


def discover_areas() -> list[str]:
    import homeostat

    found = [m.name for m in pkgutil.iter_modules(homeostat.__path__) if m.ispkg and m.name not in NOT_AREAS]
    return list(AREAS) + sorted(a for a in found if a not in AREAS)


def import_real(area: str) -> tuple[ModuleType | None, str | None]:
    name = f"homeostat.{area}.plugin"
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name in (f"homeostat.{area}", name):
            return None, None
        log.exception("plugin %s failed to import", name)
        return None, f"import failed: {e}"
    except Exception as e:
        log.exception("plugin %s failed to import", name)
        return None, f"import failed: {type(e).__name__}: {e}"
    if getattr(module, "AREA", None) != area or not callable(getattr(module, "setup", None)):
        return None, f"{name} must define AREA = {area!r} and setup(engine)"
    return module, None


def import_stub(area: str) -> ModuleType | None:
    if area not in STUB_AREAS:
        return None
    return importlib.import_module(f"homeostat.stubs.{area}")


def load_plugins(
    engine: Engine,
    *,
    extra: Iterable[ModuleType] = (),
    force_stub: Iterable[str] | None = None,
    disabled: Iterable[str] | None = None,
    areas: Iterable[str] | None = None,
) -> list[PluginInfo]:
    """Import every area; a real `homeostat.<area>.plugin` replaces `homeostat.stubs.<area>`.

    `extra` injects plugin modules (tests). Env `HOMEOSTAT_STUBS=csi,nilm` forces stubs,
    `HOMEOSTAT_DISABLE=fridge` skips an area entirely.
    """
    forced = set(force_stub if force_stub is not None else _env_set("HOMEOSTAT_STUBS"))
    skip = set(disabled if disabled is not None else _env_set("HOMEOSTAT_DISABLE"))
    injected = {m.AREA: m for m in extra}
    order = list(areas) if areas is not None else discover_areas()
    for a in injected:
        if a not in order:
            order.append(a)
    infos: list[PluginInfo] = []
    for area in order:
        if area in skip:
            continue
        error: str | None = None
        real = injected.get(area)
        if real is None and area not in forced:
            real, error = import_real(area)
        if real is not None and area not in forced:
            owner = f"real:{area}"
            engine.begin_owner(owner)
            try:
                real.setup(engine)
                infos.append(PluginInfo(area=area, kind="real", module=real.__name__))
                continue
            except Exception as e:
                log.exception("plugin %s setup failed; falling back to stub", area)
                engine.rollback_owner(owner)
                error = f"setup failed: {type(e).__name__}: {e}"
            finally:
                engine.begin_owner(None)
        stub = import_stub(area)
        if stub is None:
            if error:
                infos.append(PluginInfo(area=area, kind="real", module=f"homeostat.{area}.plugin", error=error))
            continue
        owner = f"stub:{area}"
        engine.begin_owner(owner)
        try:
            stub.setup(engine)
            infos.append(PluginInfo(area=area, kind="stub", module=stub.__name__, error=error))
        except Exception as e:
            log.exception("stub %s setup failed", area)
            engine.rollback_owner(owner)
            infos.append(PluginInfo(area=area, kind="stub", module=stub.__name__, error=f"stub failed: {e}"))
        finally:
            engine.begin_owner(None)
    return infos
