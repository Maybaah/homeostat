import zlib

import numpy as np

from ..core import Engine
from ..models.core import DataSource, ModuleInfo, ModuleKind


def stub_source(area: str, note: str) -> DataSource:
    return DataSource(kind="synthetic", name=f"{area} stub", note=note)


def register_stub(
    engine: Engine, area: str, module_id: str, label: str, description: str, note: str, kind: ModuleKind = "algorithm"
) -> DataSource:
    source = stub_source(area, note)
    engine.register(
        ModuleInfo(
            id=module_id,
            area=area,
            label=f"{label} (stub)",
            kind=kind,
            description=description,
            status="stub",
            source=source,
        )
    )
    return source


def rng_for(engine: Engine, name: str) -> np.random.Generator:
    return np.random.default_rng([engine.clock.seed, zlib.crc32(name.encode())])


def room_of(engine: Engine, person: str) -> str | None:
    b = engine.state.beliefs.get(person)
    if b and b.room in engine.state.rooms:
        return b.room
    t = engine.state.truth.get(person)
    return t.room if t else None
