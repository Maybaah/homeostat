from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .graph import RoomGraph
from .tables import K_MAX, METHODS


@dataclass
class StepEvidence:
    identity: dict[str, np.ndarray] = field(default_factory=dict)
    anon: dict[str, np.ndarray] = field(default_factory=dict)


class FusionBank:
    """A batch of per-person HMM forward filters over rooms + away, one per method configuration.

    Each configuration is a {method: weight} map; a likelihood enters the filter raised to its weight.
    Identity evidence (BLE) is per person. Anonymous evidence is a per-room likelihood over the
    occupant count and is shared out by soft data association: person i's likelihood of being in
    room r is E[L(n_r = 1 + others)] / E[L(n_r = others)], with the others' count drawn from their
    current predicted beliefs (Poisson-binomial)."""

    def __init__(self, graph: RoomGraph, people: list[str], configs: list[dict[str, float]]):
        self.graph = graph
        self.people = list(people)
        self.configs = configs
        self.W = np.array([[cfg.get(m, 0.0) for m in METHODS] for cfg in configs], dtype=float)
        C, P, S = len(configs), len(self.people), graph.n_states
        self.B = np.full((C, P, S), 1.0 / S)

    def reset(self, person: str | None = None) -> None:
        if person is None:
            self.B[:] = 1.0 / self.graph.n_states
        elif person in self.people:
            self.B[:, self.people.index(person)] = 1.0 / self.graph.n_states

    def predict(self, dt: float) -> np.ndarray:
        return self.B @ self.graph.transition(dt)

    def step(self, dt: float, ev: StepEvidence) -> np.ndarray:
        g = self.graph
        R = g.n_rooms
        P = len(self.people)
        prior = self.predict(dt)
        log_post = np.log(np.maximum(prior, 1e-300))
        for m, LL in ev.identity.items():
            w = self.W[:, METHODS.index(m)]
            if np.any(w):
                log_post += w[:, None, None] * LL[None, :, :]
        anon = [(METHODS.index(m), A) for m, A in ev.anon.items()]
        if anon and P > 0:
            idx = np.minimum(np.arange(P + 1), K_MAX)
            logA = np.zeros((len(self.configs), R, P + 1))
            for mi, A in anon:
                w = self.W[:, mi]
                if np.any(w):
                    logA += w[:, None, None] * np.log(np.maximum(A[:, idx], 1e-12))[None]
            A = np.exp(logA)
            occ = prior[:, :, :R]
            for i in range(P):
                dist = np.zeros((len(self.configs), R, P))
                dist[..., 0] = 1.0
                for j in range(P):
                    if j == i:
                        continue
                    p = occ[:, j, :][..., None]
                    shifted = np.zeros_like(dist)
                    shifted[..., 1:] = dist[..., :-1]
                    dist = dist * (1 - p) + shifted * p
                num = (dist * A[..., 1:]).sum(-1)
                den = (dist * A[..., :-1]).sum(-1)
                log_post[:, i, :R] += np.log(np.maximum(num, 1e-300)) - np.log(np.maximum(den, 1e-300))
        log_post -= log_post.max(axis=-1, keepdims=True)
        post = np.exp(log_post)
        post /= post.sum(axis=-1, keepdims=True)
        bad = ~np.isfinite(post).all(axis=-1)
        if bad.any():
            post[bad] = prior[bad]
        self.B = post
        return post

    def map_states(self) -> np.ndarray:
        return self.B.argmax(axis=-1)


class RoomCommitter:
    """Asymmetric hysteresis on the MAP room: entering a new room needs a clear margin held briefly,
    so the published room and the learned transitions do not flicker at doorways."""

    def __init__(self, enter_prob: float = 0.55, hold_s: float = 2.0):
        self.enter_prob = enter_prob
        self.hold_s = hold_s
        self.room: dict[str, int] = {}
        self.since: dict[str, float] = {}
        self._cand: dict[str, tuple[int, float]] = {}

    def forget(self, person: str | None = None) -> None:
        for d in (self.room, self.since, self._cand):
            if person is None:
                d.clear()
            else:
                d.pop(person, None)

    def update(self, person: str, probs: np.ndarray, t: float) -> tuple[int, int | None]:
        best = int(np.argmax(probs))
        cur = self.room.get(person)
        if cur is None:
            self.room[person] = best
            self.since[person] = t
            return best, None
        if best == cur or probs[best] < self.enter_prob:
            self._cand.pop(person, None)
            return cur, None
        cand = self._cand.get(person)
        if cand is None or cand[0] != best:
            self._cand[person] = (best, t)
            if self.hold_s > 0:
                return cur, None
        if t - self._cand[person][1] >= self.hold_s:
            self.room[person] = best
            self.since[person] = t
            self._cand.pop(person, None)
            return best, cur
        return cur, None
