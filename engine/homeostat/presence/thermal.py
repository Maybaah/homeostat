from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from .graph import RoomSpec

RES = 8


@dataclass
class ThermalSimParams:
    ambient_c: float = 20.0
    noise_c: float = 0.25
    fpn_c: float = 0.3
    blob_sigma_px: float = 0.75
    coverage: float = 0.9


BODY_DELTA_C = {"standing": 3.2, "sitting": 2.6, "lying": 1.3, "fallen": 2.2}


class ThermalArraySim:
    """Low-resolution thermopile frame (Grid-EYE style, 8x8) of a ceiling-mounted sensor."""

    def __init__(self, room: RoomSpec, rng: np.random.Generator, params: ThermalSimParams | None = None):
        self.room = room
        self.rng = rng
        self.p = params or ThermalSimParams()
        self.fpn = rng.normal(0.0, self.p.fpn_c, (RES, RES))
        self.gradient = np.linspace(-0.4, 0.4, RES)[None, :] * rng.uniform(0.5, 1.5)
        yy, xx = np.mgrid[0:RES, 0:RES]
        self._xx = xx + 0.5
        self._yy = yy + 0.5

    def to_px(self, x: float, y: float) -> tuple[float, float]:
        r = self.room
        c = self.p.coverage
        u = ((x - r.x) / r.w - 0.5) / c + 0.5
        v = ((y - r.y) / r.h - 0.5) / c + 0.5
        return u * RES, v * RES

    def frame(
        self,
        bodies: list[tuple[float, float, float]],
        hot: list[tuple[float, float, float]] = (),
        ambient: float | None = None,
    ) -> np.ndarray:
        amb = self.p.ambient_c if ambient is None else ambient
        f = amb + self.fpn + self.gradient + self.rng.normal(0.0, self.p.noise_c, (RES, RES))
        s2 = 2 * self.p.blob_sigma_px**2
        for x, y, delta in list(bodies) + list(hot):
            u, v = self.to_px(x, y)
            if not (-0.5 <= u <= RES + 0.5 and -0.5 <= v <= RES + 0.5):
                continue
            f += delta * np.exp(-((self._xx - u) ** 2 + (self._yy - v) ** 2) / s2)
        return f


class ThermalCounter:
    """Anonymous person count: background-subtracted frame, threshold, connected blobs, large blobs split."""

    def __init__(self, threshold_c: float = 1.0, split_area: int = 7, learn: float = 0.02):
        self.threshold = threshold_c
        self.split_area = split_area
        self.learn = learn
        self.fpn: np.ndarray | None = None

    def count(self, frame: np.ndarray) -> tuple[int, list[dict]]:
        f = np.asarray(frame, dtype=float)
        if self.fpn is None or self.fpn.shape != f.shape:
            self.fpn = np.zeros_like(f)
        resid = f - np.median(f) - self.fpn
        mask = resid > self.threshold
        labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
        blobs = []
        total = 0
        for i in range(1, n + 1):
            sel = labels == i
            area = int(sel.sum())
            peak = float(resid[sel].max())
            if area == 1 and peak < self.threshold + 0.6:
                continue
            k = 1 + (area - 1) // self.split_area if area >= self.split_area else 1
            total += k
            ys, xs = np.nonzero(sel)
            blobs.append(
                {"x": float(xs.mean()), "y": float(ys.mean()), "area": area, "peakC": round(peak, 2), "count": k}
            )
        bg = ~ndimage.binary_dilation(mask)
        self.fpn[bg] += self.learn * (resid[bg])
        return total, blobs
