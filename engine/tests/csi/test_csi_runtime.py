import math

import numpy as np
import pytest

from homeostat.csi import breathing as br
from homeostat.csi.mapping import steady, transition
from homeostat.csi.runtime import default_runtime
from homeostat.models.csi import CsiWindow

RT = default_runtime()


@pytest.mark.parametrize("sid", sorted(s for s, e in RT.samples.items() if e.family in ("ntufi", "uthar")))
def test_activity_samples_reproduce_build_predictions(sid):
    s = RT.samples[sid]
    w = RT.infer(sid)
    probs = [w.inference.activity.probs[c] for c in RT.classes[s.model]]
    assert w.inference.activity.label == s.expected["label"]
    assert np.allclose(probs, s.expected["probs"], atol=1e-3)
    assert w.inference.model == f"csi.{s.model}"


def test_activity_library_mostly_matches_truth():
    act = [e for e in RT.samples.values() if e.family in ("ntufi", "uthar")]
    correct = sum(RT.infer(e.id).inference.activity.label == e.activity for e in act)
    assert correct / len(act) >= 0.8


@pytest.mark.parametrize("sid", sorted(s for s, e in RT.samples.items() if e.family == "wallhack"))
def test_presence_samples(sid):
    s = RT.samples[sid]
    w = RT.infer(sid)
    assert w.inference.presence.occupied == (s.activity != "empty")
    assert math.isclose(w.inference.presence.prob, s.expected["probs"][1], abs_tol=1e-3)


@pytest.mark.parametrize("sid", sorted(s for s, e in RT.samples.items() if e.model == "breathing"))
def test_breathing_samples_reproduce_build(sid):
    s = RT.samples[sid]
    w = RT.infer(sid, step=0)
    b = w.inference.breathing
    assert b is not None and br.BAND_HZ[0] * 60 <= b.bpm <= br.BAND_HZ[1] * 60
    assert b.reference_bpm == s.reference_bpm
    assert math.isclose(b.bpm, s.expected["bpm"], abs_tol=0.05)
    assert math.isclose(b.confidence, s.expected["confidence"], abs_tol=1e-3)
    assert b.source.kind == "dataset"


def test_window_shape_and_sources():
    for sid in ("ntufi-walk27", *list(RT.samples)[:1]):
        if sid not in RT.samples:
            continue
        w = RT.infer(sid, room="kitchen")
        CsiWindow.model_validate(w.model_dump())
        assert len(w.amplitude) == w.subcarriers <= 64
        assert all(len(r) == w.samples <= 120 for r in w.amplitude)
        assert {"amplitude", "activity", "presence"} <= set(w.inference.sources)
        assert w.inference.pose is not None and w.inference.pose.kind == "prior"
        assert "not regressed" in w.inference.pose.label
        assert w.inference.pose.source.kind == "synthetic"
        assert w.source.kind == "dataset"


@pytest.mark.parametrize("sid", sorted(s for s, e in RT.samples.items() if e.family == "mmfi"))
def test_mmfi_samples_get_regressed_pose(sid):
    w = RT.infer(sid, step=3)
    CsiWindow.model_validate(w.model_dump())
    pose = w.inference.pose
    assert pose is not None and pose.kind == "regressed"
    assert "MM-Fi" in pose.source.name and pose.source.kind == "dataset"
    assert "not regressed" not in pose.label
    assert pose.frames and len(pose.frames) == RT.arrays(sid)["frames"].shape[0]
    assert all(0 <= k.x <= 1 and 0 <= k.y <= 1 for k in pose.keypoints)
    assert w.inference.model == "csi.pose_mmfi"
    assert w.source.name == "MM-Fi"


def test_pose_card_reports_held_out_subject():
    card = RT.cards.get("pose")
    if card is None:
        pytest.skip("pose model not built")
    assert "subject-disjoint" in card["split"]
    assert card["metrics"]["mpjpeMm"] > 0 and card["metrics"]["meanPoseBaselineMpjpeMm"] > 0


def test_breathing_estimator_on_modelled_signal():
    fs, n = 10.0, 320
    t = np.arange(n) / fs
    rng = np.random.default_rng(0)
    amp = (
        10
        + 0.05 * np.sin(2 * np.pi * (15 / 60) * t)[None, :] * rng.normal(1, 0.2, (20, 1))
        + rng.normal(0, 0.01, (20, n))
    )
    est = br.estimate(amp, fs=fs)
    assert abs(est.bpm - 15) < 0.5
    assert est.confidence > 0.5
    noise = br.estimate(10 + rng.normal(0, 0.05, (20, n)), fs=fs)
    assert noise.confidence < est.confidence


def test_mapping():
    assert steady(None, None).activity == "empty"
    assert steady("walking", "standing").activity == "walk"
    assert steady("cooking", "standing").activity == "clean"
    assert steady("sleeping", "lying").family == "intel"
    assert steady("watching TV", "fallen").activity == "fall"
    assert transition("standing", "sitting").activity == "sit_down"
    assert transition("sitting", "standing").activity == "stand_up"
    assert transition("sitting", "sitting") is None
    for sp in (
        steady(None, None),
        steady("walking", "standing"),
        steady("cooking", "standing"),
        steady("loading dishwasher", "standing"),
        steady("brushing teeth", "standing"),
        transition("standing", "lying"),
    ):
        assert RT.ids(sp.family, sp.activity)
        if sp.presence:
            assert RT.ids(*sp.presence)
