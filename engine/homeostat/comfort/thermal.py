import json
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from .pmv import pmv

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "comfort"
WEIGHTS = ARTIFACTS / "thermal_model.json"
CARD = ARTIFACTS / "card.json"

SEASONS = {
    "summer": "season_summer",
    "winter": "season_winter",
    "hot/wet": "season_hotwet",
    "cool/dry": "season_cooldry",
}


@dataclass(frozen=True)
class ThermalContext:
    ta: float
    clo: float = 0.5
    met: float = 1.1
    rh: float = 45.0
    vel: float = 0.1
    t_out: float | None = 8.0
    season: str = "winter"

    def at(self, ta: float) -> "ThermalContext":
        return replace(self, ta=ta)


class ThermalModel:
    """Numpy re-implementation of the trained PMV-structured network (no torch at runtime):
    s = w * (1 + g * tanh(o0)) * PMV + o1, o = out(h), h = tanh(l2(tanh(l1([context, z])))), logits = pref(h) + s*v."""

    def __init__(self, spec: dict):
        self.spec = spec
        self.cont: list[str] = spec["contextContinuous"]
        self.flags: list[str] = spec["contextFlags"]
        self.mean = np.asarray(spec["mean"], dtype=np.float64)
        self.std = np.asarray(spec["std"], dtype=np.float64)
        self.latent_dim: int = spec["latentDim"]
        self.gamma_scale: float = spec["gammaScale"]
        self.w: float = spec["w"]
        self.v = np.asarray(spec["v"], dtype=np.float64)
        layers = spec["layers"]
        self.W1, self.b1 = np.asarray(layers["l1"]["W"]), np.asarray(layers["l1"]["b"])
        self.W2, self.b2 = np.asarray(layers["l2"]["W"]), np.asarray(layers["l2"]["b"])
        self.Wo, self.bo = np.asarray(layers["out"]["W"]), np.asarray(layers["out"]["b"])
        self.Wp, self.bp = np.asarray(layers["pref"]["W"]), np.asarray(layers["pref"]["b"])
        self.pref_classes: list[str] = spec["prefClasses"]
        self.latent_std = np.asarray(spec["latentStd"], dtype=np.float64)
        self.n_c = len(self.cont) + len(self.flags)
        self._ideal_cache: dict[tuple, tuple[float, float]] = {}

    @classmethod
    def load(cls, path: Path = WEIGHTS) -> "ThermalModel":
        return cls(json.loads(path.read_text()))

    def encode(self, ctx: ThermalContext) -> tuple[float, np.ndarray]:
        raw = {
            "ta": ctx.ta,
            "rh": ctx.rh,
            "t_out": 15.0 if ctx.t_out is None else ctx.t_out,
            "t_out_known": 0.0 if ctx.t_out is None else 1.0,
        }
        for name in SEASONS.values():
            raw[name] = 0.0
        if ctx.season in SEASONS:
            raw[SEASONS[ctx.season]] = 1.0
        c = np.array([raw[f] for f in self.cont] + [raw[f] for f in self.flags], dtype=np.float64)
        c[: len(self.cont)] = (c[: len(self.cont)] - self.mean) / self.std
        p = float(np.clip(pmv(ctx.ta, ctx.ta, ctx.vel, ctx.rh, ctx.met, ctx.clo), -4, 4))
        return p, c

    def _core(self, pm: np.ndarray, c: np.ndarray, z: np.ndarray):
        pm, c, z = np.atleast_1d(pm), np.atleast_2d(c), np.atleast_2d(z)
        z = np.broadcast_to(z, (c.shape[0], self.latent_dim))
        h1 = np.tanh(np.concatenate([c, z], axis=-1) @ self.W1.T + self.b1)
        h2 = np.tanh(h1 @ self.W2.T + self.b2)
        o = h2 @ self.Wo.T + self.bo
        t = np.tanh(o[:, 0])
        s = self.w * (1 + self.gamma_scale * t) * pm + o[:, 1]
        return h1, h2, t, s

    def forward(self, pm, c, z) -> tuple[np.ndarray, np.ndarray]:
        _, h2, _, s = self._core(pm, c, z)
        return s, h2 @ self.Wp.T + self.bp + s[:, None] * self.v

    def sensation_and_grad(self, pm, c, z) -> tuple[np.ndarray, np.ndarray]:
        pm = np.atleast_1d(pm)
        h1, h2, t, s = self._core(pm, c, z)
        d_o = np.stack([self.w * self.gamma_scale * (1 - t**2) * pm, np.ones_like(t)], axis=1)
        g2 = (d_o @ self.Wo) * (1 - h2**2)
        g1 = (g2 @ self.W2) * (1 - h1**2)
        return s, g1 @ self.W1[:, self.n_c :]

    def sensation(self, ctx: ThermalContext, z) -> float:
        pm, c = self.encode(ctx)
        return float(self.forward(pm, c, np.asarray(z, dtype=np.float64))[0][0])

    def preference(self, ctx: ThermalContext, z) -> dict[str, float]:
        pm, c = self.encode(ctx)
        logits = self.forward(pm, c, np.asarray(z, dtype=np.float64))[1][0]
        p = np.exp(logits - logits.max())
        p /= p.sum()
        return {k: float(v) for k, v in zip(self.pref_classes, p, strict=True)}

    def sweep(self, ctx: ThermalContext, z, temps: np.ndarray) -> np.ndarray:
        temps = np.asarray(temps, dtype=np.float64)
        _, c0 = self.encode(ctx)
        c = np.tile(c0, (len(temps), 1))
        if "ta" in self.cont:
            k = self.cont.index("ta")
            c[:, k] = (temps - self.mean[k]) / self.std[k]
        pm = np.clip(pmv(temps, temps, ctx.vel, ctx.rh, ctx.met, ctx.clo), -4, 4)
        return self.forward(pm, c, np.asarray(z, dtype=np.float64))[0]

    def ideal(self, ctx: ThermalContext, z, lo: float = 12.0, hi: float = 32.0) -> tuple[float, float]:
        """Air temperature where the predicted sensation is neutral (0), and the tolerance in °C per sensation unit."""
        z = np.asarray(z, dtype=np.float64)
        key = (
            round(ctx.clo, 3),
            round(ctx.met, 3),
            round(ctx.rh),
            round(ctx.vel, 2),
            None if ctx.t_out is None else round(ctx.t_out * 2) / 2,
            ctx.season,
            lo,
            hi,
            z.round(6).tobytes(),
        )
        hit = self._ideal_cache.get(key)
        if hit is not None:
            return hit
        temps = np.arange(lo, hi + 1e-9, 0.5)
        s = self.sweep(ctx, z, temps)
        cross = np.where((s[:-1] <= 0) & (s[1:] > 0))[0]
        if len(cross):
            i = cross[np.argmin(np.abs(temps[cross] - 22.0))]
            fine = np.linspace(temps[i], temps[i + 1], 101)
            sf = self.sweep(ctx, z, fine)
            j = int(np.clip(np.searchsorted(sf, 0.0), 1, len(fine) - 1))
            a, b, sa, sb = fine[j - 1], fine[j], sf[j - 1], sf[j]
            t_ideal = float(a - sa * (b - a) / (sb - sa)) if sb != sa else float(a)
        else:
            t_ideal = float(temps[np.argmin(np.abs(s))])
        s_pm = self.sweep(ctx, z, np.array([t_ideal - 1.0, t_ideal + 1.0]))
        slope = float(s_pm[1] - s_pm[0]) / 2.0
        tolerance = float(np.clip(1.0 / max(slope, 1e-3), 1.0, 5.0))
        if len(self._ideal_cache) > 4096:
            self._ideal_cache.clear()
        self._ideal_cache[key] = (t_ideal, tolerance)
        return t_ideal, tolerance

    def sensitivity_direction(self, ctx: ThermalContext) -> np.ndarray:
        pm, c = self.encode(ctx)
        _, g = self.sensation_and_grad(pm, c, np.zeros(self.latent_dim))
        d = g[0]
        return d / (np.linalg.norm(d) + 1e-12)


@lru_cache(maxsize=1)
def default_model() -> ThermalModel:
    return ThermalModel.load()


def load_card() -> dict:
    return json.loads(CARD.read_text())
