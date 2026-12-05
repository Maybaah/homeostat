from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.special import log_ndtr

from .graph import RoomGraph

TX_DBM_AT_1M = {"phone": -59.0, "watch": -66.0, "beacon": -62.0}


@dataclass
class PathLoss:
    exponent: float = 2.2
    wall_db: float = 5.0
    floor_db: float = 14.0
    sigma_db: float = 5.0
    sensitivity_dbm: float = -95.0
    p_adv: float = 0.85


@dataclass
class Receiver:
    id: str
    room: str
    xy: tuple[float, float]


def receivers_for_rooms(graph: RoomGraph, rooms: list[str]) -> list[Receiver]:
    out = []
    for room in rooms:
        r = graph.spec[room]
        out.append(Receiver(id=f"ble-{room}", room=room, xy=(r.x + 0.25 * r.w, r.y + 0.25 * r.h)))
    return out


def expected_rssi(graph: RoomGraph, room: str, xy: np.ndarray, rx: Receiver, tx_dbm: float, pl: PathLoss) -> np.ndarray:
    p = np.atleast_2d(xy)
    dz = (graph.spec[room].floor - graph.spec[rx.room].floor) * 2.6
    d = np.sqrt((p[:, 0] - rx.xy[0]) ** 2 + (p[:, 1] - rx.xy[1]) ** 2 + dz**2)
    d = np.maximum(d, 0.5)
    walls, floors = graph.walls_between(room, rx.room)
    return tx_dbm - 10 * pl.exponent * np.log10(d) - pl.wall_db * walls - pl.floor_db * floors


@dataclass
class Fingerprint:
    p_seen: np.ndarray
    mean: np.ndarray
    std: np.ndarray
    samples: int


class BleModel:
    """Room likelihood from an RSSI vector: log-distance path loss with wall and floor
    attenuation over the room graph, or per-room fingerprints after a calibration walk."""

    def __init__(
        self, graph: RoomGraph, receivers: list[Receiver], pl: PathLoss | None = None, left_behind: float = 0.05
    ):
        self.graph = graph
        self.receivers = receivers
        self.pl = pl or PathLoss()
        self.left_behind = left_behind
        self.fingerprint: Fingerprint | None = None
        self._tables: dict[float, tuple[np.ndarray, np.ndarray]] = {}

    @property
    def rx_ids(self) -> list[str]:
        return [r.id for r in self.receivers]

    def _table(self, tx_dbm: float) -> tuple[np.ndarray, np.ndarray]:
        cached = self._tables.get(tx_dbm)
        if cached is not None:
            return cached
        g = self.graph
        R, K = g.n_rooms, len(self.receivers)
        mu = np.zeros((R, K))
        sd = np.zeros((R, K))
        for i, room in enumerate(g.ids):
            pts = g.grid_points(room)
            for k, rx in enumerate(self.receivers):
                e = expected_rssi(g, room, pts, rx, tx_dbm, self.pl)
                mu[i, k] = e.mean()
                sd[i, k] = np.sqrt(self.pl.sigma_db**2 + e.var())
        self._tables[tx_dbm] = (mu, sd)
        return mu, sd

    def loglik(self, rssi: np.ndarray, tx_dbm: float = TX_DBM_AT_1M["phone"]) -> np.ndarray:
        """rssi: [K] dBm with NaN where the receiver did not hear the device. Returns [S] log-likelihood."""
        seen = np.isfinite(rssi)
        if self.fingerprint is not None:
            fp = self.fingerprint
            ps = np.clip(fp.p_seen, 0.02, 0.98)
            z = (rssi[None, :] - fp.mean) / fp.std
            ll_seen = np.log(ps) - 0.5 * z**2 - np.log(fp.std)
            ll_miss = np.log1p(-ps)
        else:
            mu, sd = self._table(tx_dbm)
            p_det = np.log(self.pl.p_adv) + log_ndtr((mu - self.pl.sensitivity_dbm) / sd)
            z = (rssi[None, :] - mu) / sd
            ll_seen = p_det - 0.5 * z**2 - np.log(sd)
            ll_miss = np.log1p(-np.exp(p_det).clip(max=0.999))
        ll_rooms = np.where(seen[None, :], np.nan_to_num(ll_seen, nan=-50.0), ll_miss).sum(axis=1)
        ll_away = np.where(seen, -12.0 - 0.5 * np.log(2 * np.pi) - np.log(self.pl.sigma_db), 0.0).sum()
        ll = np.append(ll_rooms, ll_away)
        ll = ll - ll.max()
        if self.left_behind > 0:
            lik = np.exp(ll)
            lik = (1 - self.left_behind) * lik + self.left_behind * lik.mean()
            ll = np.log(lik)
        return ll

    def fit_fingerprint(self, samples: dict[str, list[np.ndarray]], min_samples: int = 5) -> Fingerprint | None:
        g = self.graph
        R, K = g.n_rooms, len(self.receivers)
        mu_model, sd_model = self._table(TX_DBM_AT_1M["phone"])
        p_seen = np.full((R, K), 0.5)
        mean = mu_model.copy()
        std = sd_model.copy()
        total = 0
        for room, vecs in samples.items():
            if room not in g.index or len(vecs) < min_samples:
                continue
            i = g.index[room]
            X = np.array(vecs, dtype=float)
            total += len(X)
            seen = np.isfinite(X)
            n = len(X)
            p_seen[i] = (seen.sum(axis=0) + 1) / (n + 2)
            for k in range(K):
                vals = X[seen[:, k], k]
                if len(vals) >= 3:
                    w = len(vals) / (len(vals) + 5)
                    mean[i, k] = w * vals.mean() + (1 - w) * mu_model[i, k]
                    std[i, k] = np.sqrt(w * vals.var() + (1 - w) * sd_model[i, k] ** 2 + 2.0**2)
        if total == 0:
            return None
        self.fingerprint = Fingerprint(p_seen=p_seen, mean=mean, std=std, samples=total)
        return self.fingerprint


@dataclass
class RssiSmoother:
    """Median of the last three readings per (device, receiver); stale readings become missing."""

    stale_s: float = 6.0
    history: dict[tuple[str, str], list[tuple[float, float]]] = field(default_factory=dict)

    def push(self, device: str, receiver: str, t: float, rssi: float) -> None:
        h = self.history.setdefault((device, receiver), [])
        h.append((t, rssi))
        if len(h) > 3:
            del h[0]

    def vector(self, device: str, receivers: list[str], t: float) -> np.ndarray:
        out = np.full(len(receivers), np.nan)
        for k, rx in enumerate(receivers):
            h = self.history.get((device, rx))
            if not h:
                continue
            vals = sorted(v for (ts, v) in h if t - ts <= self.stale_s)
            if vals:
                n = len(vals)
                out[k] = vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])
        return out
