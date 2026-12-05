from dataclasses import dataclass, field
from itertools import product

import numpy as np


@dataclass(frozen=True)
class Stake:
    person: str
    ideal: float
    tolerance: float
    weight: float = 1.0

    def dissatisfaction(self, x: float) -> float:
        return abs(x - self.ideal) / self.tolerance


@dataclass(frozen=True)
class Resolution:
    target: float
    method: str
    dissatisfaction: dict[str, float]
    weighted: dict[str, float]
    worst: float


def resolve(stakes: list[Stake], lo: float | None = None, hi: float | None = None) -> Resolution:
    """Exact minimax of weighted |x - ideal| / tolerance. The optimum of a max of V-shaped lines is either an
    ideal (single person) or the crossing of one rising and one falling line, so all such points are checked."""
    if not stakes:
        raise ValueError("no stakes")
    candidates = [s.ideal for s in stakes]
    for a, b in product(stakes, stakes):
        if a.ideal < b.ideal:
            ka, kb = a.weight / a.tolerance, b.weight / b.tolerance
            candidates.append((ka * a.ideal + kb * b.ideal) / (ka + kb))

    def cost(x: float) -> float:
        return max(s.weight * s.dissatisfaction(x) for s in stakes)

    clipped = [
        float(np.clip(c, lo if lo is not None else -np.inf, hi if hi is not None else np.inf)) for c in candidates
    ]
    target = min(clipped, key=lambda x: (round(cost(x), 12), x))
    d = {s.person: s.dissatisfaction(target) for s in stakes}
    w = {s.person: s.weight * s.dissatisfaction(target) for s in stakes}
    return Resolution(
        target=target,
        method="single" if len(stakes) == 1 else "compromise",
        dissatisfaction=d,
        weighted=w,
        worst=max(w.values()),
    )


def curves(stakes: list[Stake], lo: float, hi: float, n: int = 41) -> dict:
    grid = np.linspace(lo, hi, n)
    return {
        "grid": [round(float(g), 3) for g in grid],
        "curves": {s.person: [round(s.weight * s.dissatisfaction(float(g)), 4) for g in grid] for s in stakes},
    }


@dataclass
class FairnessLedger:
    """Long-run memory of who lost. Each compromise adds every participant's dissatisfaction minus the room mean
    (zero-sum), with slow decay; weights grow with accumulated loss so the last loser is favoured next time."""

    gain: float = 0.6
    decay: float = 0.9
    min_weight: float = 0.5
    max_weight: float = 2.0
    balance: dict[str, dict[str, float]] = field(default_factory=dict)
    rounds: dict[str, int] = field(default_factory=dict)

    def weight(self, dimension: str, person: str) -> float:
        b = self.balance.get(dimension, {}).get(person, 0.0)
        return float(np.clip(np.exp(self.gain * b), self.min_weight, self.max_weight))

    def weights(self, dimension: str, people: list[str]) -> dict[str, float]:
        return {p: self.weight(dimension, p) for p in people}

    def record(self, dimension: str, dissatisfaction: dict[str, float]) -> None:
        if len(dissatisfaction) < 2:
            return
        bal = self.balance.setdefault(dimension, {})
        mean = sum(dissatisfaction.values()) / len(dissatisfaction)
        for p in bal:
            bal[p] *= self.decay
        for p, d in dissatisfaction.items():
            bal[p] = bal.get(p, 0.0) + (d - mean)
        self.rounds[dimension] = self.rounds.get(dimension, 0) + 1

    def snapshot(self) -> dict:
        return {
            dim: {p: {"balance": round(b, 4), "weight": round(self.weight(dim, p), 4)} for p, b in bal.items()}
            for dim, bal in self.balance.items()
        }
