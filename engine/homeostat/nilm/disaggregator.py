import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import onnxruntime as ort

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "nilm"
WINDOW = 599
HALF = WINDOW // 2
SAMPLE_S = 6.0


@dataclass
class ApplianceModel:
    id: str
    label: str
    on_w: float
    max_w: float
    session: ort.InferenceSession
    card: dict = field(default_factory=dict)
    detect_w: float = 0.0
    detect_p: float | None = None
    min_on: int | None = None
    suppressed_by: tuple[str, ...] = ()

    def run(self, windows: np.ndarray) -> np.ndarray:
        return self.run_both(windows)[0]

    def run_both(self, windows: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        out = self.session.run(None, {"mains_w": windows.astype(np.float32, copy=False)})
        return out[0].astype(np.float64), (out[1].astype(np.float64) if len(out) > 1 else None)

    def raw_on(self, watts: float, prob: float | None) -> bool:
        if prob is not None and self.detect_p is not None:
            return prob >= self.detect_p
        return watts >= self.detect_w


def load_card(artifacts: Path = ARTIFACTS) -> dict:
    return json.loads((artifacts / "card.json").read_text())


def load_models(
    artifacts: Path = ARTIFACTS, only: list[str] | None = None, threads: int = 2
) -> dict[str, ApplianceModel]:
    card = load_card(artifacts)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    models = {}
    for app_id, info in card["appliances"].items():
        if only and app_id not in only:
            continue
        sess = ort.InferenceSession(str(artifacts / info["artifact"]), opts, providers=["CPUExecutionProvider"])
        models[app_id] = ApplianceModel(
            app_id,
            info["label"],
            float(info["onW"]),
            float(info["maxW"]),
            sess,
            info,
            float(info.get("detectW", info["onW"])),
            info.get("detectP"),
            info.get("minOnSamples"),
            tuple(info.get("suppressedBy", ())),
        )
    return models


def online_windows(history: np.ndarray, n_new: int, lag: int = 0) -> np.ndarray:
    """For each of the last n_new samples, the window centred `lag` samples before it; the unseen future beyond
    that newest sample is mirrored about it."""
    newest = np.arange(len(history) - n_new, len(history))[:, None]
    idx = newest - lag - HALF + np.arange(WINDOW)[None, :]
    idx = np.where(idx > newest, 2 * newest - idx, idx)
    return history[np.clip(idx, 0, len(history) - 1)]


def offline_windows(mains: np.ndarray) -> np.ndarray:
    padded = np.pad(mains, HALF, mode="edge")
    return np.lib.stride_tricks.sliding_window_view(padded, WINDOW)


@dataclass
class Estimate:
    id: str
    watts: float
    on: bool
    confidence: float
    changed: bool = False


def confidence(watts: float, on_w: float, on: bool) -> float:
    margin = (watts - on_w) / max(0.25 * on_w, 5.0)
    c = 0.5 + 0.5 * float(np.tanh(abs(margin)))
    return round(c if (watts >= on_w) == on else 1.0 - c, 3)


class StreamingDisaggregator:
    """Ring buffer of 6 s mains samples; each new sample gets a per-appliance estimate.

    Row i of `push` estimates the sample `lag` steps before the i-th new sample: the seq2point window is centred
    there and the part of it beyond the newest reading is mirrored from the past (lag 0 = zero latency).
    `settled` gives the training-time estimate (real future context) for the sample HALF steps back.
    """

    def __init__(
        self,
        models: dict[str, ApplianceModel],
        *,
        lag: int = 5,
        capacity: int = 4 * WINDOW,
        min_on_samples: int = 2,
        min_off_samples: int = 2,
        hold_off_samples: int = 10,
    ):
        self.models = models
        self.lag = lag
        self.capacity = max(capacity, WINDOW + lag + 1)
        self.buf = np.zeros(0, dtype=np.float32)
        self.count = 0
        self.min_on = min_on_samples
        self.min_off = min_off_samples
        self.hold_off = hold_off_samples
        self.state = {k: False for k in models}
        self._streak = {k: 0 for k in models}
        self._hold = {k: 0 for k in models}
        self.latency_ms = 0.0
        self.calls = 0

    def reset(self) -> None:
        self.buf = np.zeros(0, dtype=np.float32)
        self.count = 0
        self.state = {k: False for k in self.models}
        self._streak = {k: 0 for k in self.models}
        self._hold = {k: 0 for k in self.models}

    def push(self, samples_w) -> list[list[Estimate]]:
        """Append 6 s samples; returns one list of estimates (order of self.models) per new sample."""
        new = np.atleast_1d(np.asarray(samples_w, dtype=np.float32))
        out: list[list[Estimate]] = []
        chunk = self.capacity - WINDOW - self.lag
        for i in range(0, len(new), chunk):
            out.extend(self._push(new[i : i + chunk]))
        return out

    def _push(self, new: np.ndarray) -> list[list[Estimate]]:
        if self.count == 0:
            self.buf = np.full(HALF + self.lag, new[0], dtype=np.float32)
        self.buf = np.concatenate([self.buf, new])[-self.capacity :]
        self.count += len(new)
        t0 = time.perf_counter()
        windows = online_windows(self.buf, len(new), self.lag)
        outs = [m.run_both(windows) for m in self.models.values()]
        self.latency_ms = (time.perf_counter() - t0) * 1000
        self.calls += 1
        keys = list(self.models)
        rows = []
        for i in range(len(new)):
            raw = {}
            for k, (w, p) in zip(keys, outs, strict=True):
                raw[k] = self.models[k].raw_on(float(w[i]), None if p is None else float(p[i]))
            row = []
            for k, (w, p) in zip(keys, outs, strict=True):
                m = self.models[k]
                wi = float(w[i])
                raw_on = raw[k]
                if (
                    raw_on
                    and not self.state[k]
                    and any(raw.get(s) or self.state.get(s) or self._hold.get(s) for s in m.suppressed_by)
                ):
                    raw_on = False
                changed = False
                if raw_on != self.state[k]:
                    self._streak[k] += 1
                    need = (m.min_on or self.min_on) if raw_on else self.min_off
                    if self._streak[k] >= need:
                        self.state[k] = raw_on
                        self._streak[k] = 0
                        changed = True
                else:
                    self._streak[k] = 0
                if p is not None and m.detect_p is not None:
                    pi = float(p[i])
                    conf = round(pi if self.state[k] else 1.0 - pi, 3)
                else:
                    conf = confidence(wi, m.detect_w, self.state[k])
                self._hold[k] = self.hold_off if self.state[k] else max(self._hold[k] - 1, 0)
                row.append(Estimate(k, wi, self.state[k], conf, changed))
            rows.append(row)
        return rows

    def settled(self) -> dict[str, float] | None:
        if self.count < WINDOW:
            return None
        w = self.buf[-WINDOW:][None, :]
        return {k: float(m.run(w)[0]) for k, m in self.models.items()}


def disaggregate_offline(
    models: dict[str, ApplianceModel], mains: np.ndarray, batch: int = 2048
) -> dict[str, np.ndarray]:
    windows = offline_windows(np.asarray(mains, dtype=np.float32))
    out = {}
    for k, m in models.items():
        out[k] = np.concatenate(
            [m.run(np.ascontiguousarray(windows[i : i + batch])) for i in range(0, len(windows), batch)]
        )
    return out
