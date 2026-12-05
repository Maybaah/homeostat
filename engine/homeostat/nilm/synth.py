import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from .disaggregator import ARTIFACTS, SAMPLE_S

LONG_CYCLE = frozenset({"washing_machine", "dishwasher"})
ALIASES = {
    "washer": "washing_machine",
    "washingmachine": "washing_machine",
    "washing machine": "washing_machine",
    "dish_washer": "dishwasher",
    "dish washer": "dishwasher",
    "fridge_freezer": "fridge",
    "fridge freezer": "fridge",
    "microwave_oven": "microwave",
}


def canonical(appliance: str) -> str:
    a = appliance.strip().lower()
    return ALIASES.get(a, a.replace("-", "_").replace(" ", "_"))


class ActivationLibrary:
    def __init__(self, artifacts: Path = ARTIFACTS):
        self.meta = json.loads((artifacts / "library.json").read_text())
        with np.load(artifacts / "library.npz", allow_pickle=False) as z:
            data = {k: z[k] for k in z.files}
        self.activations: dict[str, list[np.ndarray]] = {}
        for name in self.meta["appliances"]:
            w, off = data[f"{name}_w"].astype(np.float64), data[f"{name}_offsets"]
            self.activations[name] = [w[a:b] for a, b in zip(off[:-1], off[1:], strict=True)]
        self.base_days = data["base_days"].astype(np.float64)
        self.fridge_off_s = data.get("fridge_off_s", np.array([1800]))

    def appliances(self) -> list[str]:
        return list(self.activations)


@dataclass
class Running:
    trace: np.ndarray
    pos: int
    room: str | None
    label: str
    person: str | None = None


class MainsSynth:
    """Twin mains at 6 s: a real base-load day plus real appliance activations spliced in on twin events."""

    def __init__(self, library: ActivationLibrary, seed: int = 0, fridge: bool = True):
        self.lib = library
        self.rng = np.random.default_rng(seed)
        self.running: dict[str, Running] = {}
        self.extra: dict[str, dict] = {}
        self.base_index = int(self.rng.integers(len(library.base_days)))
        self.fridge_auto = fridge
        self._fridge_wait = int(self.rng.choice(library.fridge_off_s) // SAMPLE_S) if fridge else 0

    def switch(
        self,
        appliance: str,
        on: bool,
        *,
        room: str | None = None,
        label: str | None = None,
        nominal_w: float | None = None,
        person: str | None = None,
    ) -> str | None:
        a = canonical(appliance)
        if a in self.lib.activations:
            if on:
                acts = self.lib.activations[a]
                trace = acts[int(self.rng.integers(len(acts)))]
                self.running[a] = Running(trace, 0, room, label or a.replace("_", " "), person)
                return a
            if a in self.running and a not in LONG_CYCLE:
                del self.running[a]
            return a
        if on:
            self.extra[a] = {"w": float(nominal_w or 0.0), "room": room, "label": label or a}
        else:
            self.extra.pop(a, None)
        return None

    def base_w(self, t: datetime) -> float:
        day = self.lib.base_days[self.base_index]
        sec = t.hour * 3600 + t.minute * 60 + t.second
        return float(day[int(sec // SAMPLE_S) % len(day)])

    def step(self, t: datetime, splice: bool = True) -> tuple[float, dict[str, float]]:
        if not splice:
            truth = {a: e["w"] for a, e in self.extra.items()}
            return self.base_w(t) + sum(truth.values()), truth
        if self.fridge_auto and "fridge" not in self.running:
            self._fridge_wait -= 1
            if self._fridge_wait <= 0:
                self.switch("fridge", True, room="kitchen", label="Fridge")
                self._fridge_wait = int(self.rng.choice(self.lib.fridge_off_s) // SAMPLE_S)
        truth: dict[str, float] = {}
        for a in list(self.running):
            r = self.running[a]
            truth[a] = float(r.trace[r.pos])
            r.pos += 1
            if r.pos >= len(r.trace):
                del self.running[a]
        for a, e in self.extra.items():
            truth[a] = e["w"]
        base = self.base_w(t)
        if t.hour == 0 and t.minute == 0 and t.second < SAMPLE_S:
            self.base_index = int(self.rng.integers(len(self.lib.base_days)))
        return base + sum(truth.values()), truth
