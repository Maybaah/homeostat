from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .motion import N_PIR_BUCKETS

METHODS = ("ble", "thermal", "motion", "csi", "nilm", "audio")
IDENTITY_METHODS = ("ble",)
ANON_METHODS = ("thermal", "motion", "csi", "nilm", "audio")
K_MAX = 4
C_MAX = 5
CSI_BINS = np.array([0.2, 0.4, 0.6, 0.8])


def _default_thermal() -> list[list[float]]:
    T = np.zeros((K_MAX + 1, C_MAX + 1))
    for k in range(K_MAX + 1):
        for c in range(C_MAX + 1):
            T[k, c] = 0.75 if c == k else 0.25 / (abs(c - k) + 1) ** 2
        T[k] /= T[k].sum()
    return T.tolist()


def _default_pir() -> list[list[float]]:
    empty = np.array([0.03, 0.04, 0.05, 0.05, 0.06, 0.12, 0.65])
    occ = np.array([0.35, 0.15, 0.12, 0.08, 0.08, 0.08, 0.14])
    return [list(empty / empty.sum()), list(occ / occ.sum())]


def _default_csi() -> list[list[float]]:
    empty = np.array([0.6, 0.25, 0.1, 0.04, 0.01])
    occ = np.array([0.04, 0.08, 0.18, 0.3, 0.4])
    return [list(empty), list(occ)]


@dataclass
class EvidenceTables:
    """Measured sensor-model tables (fitted on a calibration day) and per-method fusion weights."""

    thermal: list[list[float]] = field(default_factory=_default_thermal)
    pir: list[list[float]] = field(default_factory=_default_pir)
    csi: list[list[float]] = field(default_factory=_default_csi)
    hint_false: dict[str, float] = field(default_factory=lambda: {"nilm": 0.1, "audio": 0.2})
    hint_tau_s: float = 45.0
    weights: dict[str, float] = field(
        default_factory=lambda: {"ble": 0.5, "thermal": 0.6, "motion": 0.6, "csi": 0.4, "nilm": 0.8, "audio": 0.6}
    )
    single_weights: dict[str, float] = field(
        default_factory=lambda: {"ble": 0.5, "thermal": 0.6, "motion": 0.6, "csi": 0.4, "nilm": 0.8, "audio": 0.6}
    )
    fitted_on: str = "defaults"

    def thermal_lik(self, count: int) -> np.ndarray:
        T = np.asarray(self.thermal)
        c = min(max(int(count), 0), C_MAX)
        return T[:, c]

    def pir_lik(self, bucket: int) -> np.ndarray:
        M = np.asarray(self.pir)
        return np.array([M[0, bucket]] + [M[1, bucket]] * K_MAX)

    def csi_lik(self, presence_prob: float) -> np.ndarray:
        M = np.asarray(self.csi)
        b = int(np.searchsorted(CSI_BINS, presence_prob))
        return np.array([M[0, b]] + [M[1, b]] * K_MAX)

    def hint_lik(self, method: str, age_s: float | None) -> np.ndarray | None:
        if age_s is None:
            return None
        decay = float(np.exp(-age_s / self.hint_tau_s))
        if decay < 0.02:
            return None
        eps = self.hint_false.get(method, 0.2)
        empty = (1 - decay) + decay * eps
        return np.array([empty] + [1.0] * K_MAX)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1))

    @classmethod
    def load(cls, path: Path) -> EvidenceTables:
        if not path.exists():
            return cls()
        data = json.loads(path.read_text())
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


def fit_confusion(pairs: list[tuple[int, int]], rows: int, cols: int, alpha: float = 1.0) -> list[list[float]]:
    M = np.full((rows, cols), alpha)
    for k, c in pairs:
        M[min(k, rows - 1), min(c, cols - 1)] += 1
    return (M / M.sum(axis=1, keepdims=True)).tolist()


def fit_pir(pairs: list[tuple[bool, int]]) -> list[list[float]]:
    M = np.ones((2, N_PIR_BUCKETS))
    for occ, b in pairs:
        M[int(occ), b] += 1
    return (M / M.sum(axis=1, keepdims=True)).tolist()


def fit_csi(pairs: list[tuple[bool, float]]) -> list[list[float]]:
    M = np.ones((2, len(CSI_BINS) + 1))
    for occ, p in pairs:
        M[int(occ), int(np.searchsorted(CSI_BINS, p))] += 1
    return (M / M.sum(axis=1, keepdims=True)).tolist()
