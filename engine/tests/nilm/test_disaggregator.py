import time
from pathlib import Path

import numpy as np
import pytest

from homeostat.nilm.disaggregator import (
    HALF,
    WINDOW,
    ApplianceModel,
    StreamingDisaggregator,
    disaggregate_offline,
    load_card,
    load_models,
    online_windows,
)
from homeostat.nilm.synth import ActivationLibrary, MainsSynth

DATA = Path(__file__).parent / "data" / "h2_kettle_segment.npz"


@pytest.fixture(scope="module")
def models():
    return load_models()


@pytest.fixture(scope="module")
def segment():
    with np.load(DATA, allow_pickle=False) as z:
        return z["mains_w"].astype(np.float64), z["kettle_w"].astype(np.float64)


def test_card_has_real_metrics_for_all_appliances():
    card = load_card()
    assert set(card["appliances"]) == {"kettle", "fridge", "washing_machine", "dishwasher", "microwave"}
    for info in card["appliances"].values():
        assert {"maeW", "sae", "f1"} <= set(info["metrics"])
        assert info["metrics"]["testWindows"] > 100_000


def test_online_windows_mirror_future_about_newest():
    hist = np.arange(2000, dtype=np.float32)
    w = online_windows(hist, 1, lag=0)[0]
    assert w.shape == (WINDOW,)
    assert w[HALF] == 1999
    assert w[HALF + 1] == 1998 and w[-1] == 1999 - HALF
    w5 = online_windows(hist, 1, lag=5)[0]
    assert w5[HALF] == 1994 and w5[HALF + 5] == 1999 and w5[HALF + 6] == 1998


def test_offline_recovers_real_kettle_activation(models, segment):
    mains, kettle = segment
    est = disaggregate_offline({"kettle": models["kettle"]}, mains)["kettle"]
    truth_on = kettle >= 2000
    pred_on = est >= 2000
    assert truth_on.sum() >= 5
    overlap = (truth_on & pred_on).sum() / truth_on.sum()
    assert overlap >= 0.8
    assert abs(est[truth_on].mean() - kettle[truth_on].mean()) < 600
    assert np.abs(est - kettle).mean() < 60
    energy_truth = kettle.sum()
    assert abs(est.sum() - energy_truth) / energy_truth < 0.35


def test_streaming_detects_kettle_on_and_off(models, segment):
    mains, kettle = segment
    dis = StreamingDisaggregator({"kettle": models["kettle"]}, lag=5)
    events = []
    for i in range(0, len(mains), 37):
        rows = dis.push(mains[i : i + 37])
        for j, row in enumerate(rows):
            if row[0].changed:
                events.append((i + j - dis.lag, row[0].on))
    on_idx = np.flatnonzero(kettle >= 2000)
    ons = [k for k, on in events if on]
    offs = [k for k, on in events if not on]
    assert ons and offs
    assert min(abs(k - on_idx[0]) for k in ons) <= 6
    assert min(abs(k - on_idx[-1]) for k in offs) <= 8


def test_streaming_is_faster_than_real_time(models):
    dis = StreamingDisaggregator(models, lag=5)
    dis.push(np.full(200, 300.0))
    t0 = time.perf_counter()
    dis.push(np.full(100, 300.0))
    elapsed = time.perf_counter() - t0
    assert elapsed < 100 * 6.0 / 600


def test_synth_splices_real_activation_on_base_load():
    lib = ActivationLibrary()
    synth = MainsSynth(lib, seed=1, fridge=False)
    from datetime import datetime, timedelta

    t = datetime(2025, 11, 18, 7, 0, 0)
    base, truth = synth.step(t)
    assert truth == {} and base >= 0
    synth.switch("kettle", True, room="kitchen")
    trace = synth.running["kettle"].trace
    seen = []
    for k in range(len(trace) + 3):
        agg, truth = synth.step(t + timedelta(seconds=6 * (k + 1)))
        seen.append(truth.get("kettle", 0.0))
        assert agg >= truth.get("kettle", 0.0)
    assert max(seen) == trace.max() >= 2000
    assert "kettle" not in synth.running


class _FixedSession:
    def __init__(self, watts: float, prob: float | None):
        self.watts, self.prob = watts, prob

    def run(self, _names, feeds):
        n = len(feeds["mains_w"])
        out = [np.full(n, self.watts, np.float32)]
        if self.prob is not None:
            out.append(np.full(n, self.prob, np.float32))
        return out


def test_kettle_suppresses_washer_onset_and_min_on_is_per_model():
    kettle = ApplianceModel(
        "kettle", "Kettle", 2000.0, 3100.0, _FixedSession(2500.0, 0.9), detect_w=2000.0, detect_p=0.5
    )
    washer = ApplianceModel(
        "washing_machine",
        "Washer",
        20.0,
        2500.0,
        _FixedSession(800.0, 0.9),
        detect_w=20.0,
        detect_p=0.5,
        suppressed_by=("kettle",),
    )
    micro = ApplianceModel(
        "microwave", "Microwave", 200.0, 3000.0, _FixedSession(900.0, 0.9), detect_w=200.0, detect_p=0.5, min_on=5
    )
    dis = StreamingDisaggregator({"kettle": kettle, "washing_machine": washer, "microwave": micro}, lag=5)
    rows = dis.push(np.full(6, 3000.0))
    assert [r[0].on for r in rows] == [False, True, True, True, True, True]
    assert not any(r[1].on for r in rows)
    assert [r[2].on for r in rows] == [False, False, False, False, True, True]
    kettle.session = _FixedSession(0.0, 0.05)
    rows = dis.push(np.full(16, 300.0))
    assert not rows[3][1].on
    assert rows[-1][1].on and not rows[-1][0].on
