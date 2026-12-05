import json

import numpy as np
import pytest

from homeostat.comfort.pmv import pmv
from homeostat.comfort.service import ComfortService, Occupant, RoomContext
from homeostat.comfort.thermal import CARD, WEIGHTS, ThermalContext, ThermalModel


@pytest.fixture(scope="module")
def model():
    return ThermalModel.load()


@pytest.fixture()
def svc(model):
    s = ComfortService(model)
    s.add_person("ava", s.latent_for_ideal(19.0), light_fraction=0.6, volume_fraction=0.4)
    s.add_person("ben", s.latent_for_ideal(21.0), light_fraction=0.9, volume_fraction=0.7)
    s.add_person("cleo", s.latent_for_ideal(22.0), light_fraction=0.25, volume_fraction=0.3)
    return s


def test_numpy_forward_and_latent_gradient_match_torch(model):
    g = json.loads(WEIGHTS.read_text())["golden"]
    pm, c, z = np.array(g["pmv"]), np.array(g["context"]), np.array(g["z"])
    s, logits = model.forward(pm, c, z)
    np.testing.assert_allclose(s, g["sensation"], atol=1e-4)
    np.testing.assert_allclose(logits, g["prefLogits"], atol=1e-4)
    _, grad = model.sensation_and_grad(pm, c, z)
    np.testing.assert_allclose(grad, g["dSensation_dz"], atol=1e-4)


def test_latent_gradient_matches_finite_difference(model):
    pm, c = model.encode(ThermalContext(ta=23.0, clo=0.7, met=1.2))
    z = np.random.default_rng(1).normal(0, 0.2, model.latent_dim)
    _, g = model.sensation_and_grad(pm, c, z)
    eps = 1e-6
    fd = [
        (model.forward(pm, c, z + eps * e)[0][0] - model.forward(pm, c, z - eps * e)[0][0]) / (2 * eps)
        for e in np.eye(model.latent_dim)
    ]
    np.testing.assert_allclose(g[0], fd, atol=1e-6)


def test_pmv_reference_value():
    assert pmv(25, 25, 0.1, 50, 1.2, 0.5) == pytest.approx(0.08, abs=0.01)


def test_card_has_real_metrics():
    card = json.loads(CARD.read_text())
    for k in ("sensationMAE", "preferenceAccuracy", "gbmSensationMAE", "gbmPreferenceAccuracy", "rfSensationMAE"):
        assert k in card["metrics"]
    assert "building_id" in card["split"]


def test_sensation_increases_with_temperature(model):
    s = model.sweep(ThermalContext(ta=21.0), np.zeros(model.latent_dim), np.arange(16, 28.1, 1.0))
    assert np.all(np.diff(s) > 0)


def test_hoodie_and_activity_lower_the_ideal_through_the_model(model):
    z = np.zeros(model.latent_dim)
    tshirt = model.ideal(ThermalContext(ta=21, clo=0.5, met=1.1), z)[0]
    hoodie = model.ideal(ThermalContext(ta=21, clo=1.0, met=1.1), z)[0]
    cooking = model.ideal(ThermalContext(ta=21, clo=0.5, met=1.8), z)[0]
    assert hoodie < tshirt
    assert cooking < tshirt


def test_seeded_people_hit_their_stated_ideals(svc):
    assert svc.summary("ava")["tempC"] == pytest.approx(19.0, abs=0.1)
    assert svc.summary("cleo")["tempC"] == pytest.approx(22.0, abs=0.1)
    assert svc.summary("ben")["light"] == pytest.approx(0.9, abs=0.01)


def test_unknown_person_starts_at_population_mean(svc, model):
    assert np.all(svc.ensure("newcomer").z == 0)
    assert svc.summary("newcomer")["tempC"] == pytest.approx(
        model.ideal(svc.reference_context(), np.zeros(6))[0], abs=0.01
    )


def test_ava_hoodie_context_shift(svc):
    ctx = RoomContext(room="living", kind="living", hour=19, ta=20.0)
    tshirt = svc.decide_dimension("temperature", ctx, [Occupant("ava", "T-shirt", 0.5, "reading")])
    hoodie = svc.decide_dimension("temperature", ctx, [Occupant("ava", "hoodie", 1.0, "reading")])
    assert hoodie["target"] < tshirt["target"]
    shift = hoodie["perPerson"][0]["contextShift"]
    assert shift["delta"] < 0 and "hoodie" in shift["reason"]


def test_empty_single_and_compromise(svc):
    ctx = RoomContext(room="living", kind="living", hour=20, ta=20.0, lux=100.0)
    assert svc.decide_dimension("light", ctx, [])["method"] == "empty"
    single = svc.decide_dimension("light", ctx, [Occupant("ben", activity="watching TV")])
    assert single["method"] == "single" and single["target"] == single["perPerson"][0]["ideal"]
    d = svc.decide_dimension(
        "light", ctx, [Occupant("ben", activity="watching TV"), Occupant("cleo", activity="watching TV")]
    )
    ben, cleo = d["perPerson"]
    assert d["method"] == "compromise" and cleo["ideal"] < d["target"] < ben["ideal"]
    assert len(d["curves"]["grid"]) == len(d["curves"]["curves"]["ben"])


def test_too_cold_raises_ideal_bounded_and_converges(svc):
    ctx = RoomContext(room="living", kind="living", hour=19, ta=19.0)
    occ = Occupant("ava", "T-shirt", 0.5, "reading")
    ideals, deltas = [], []
    for _ in range(25):
        fb = svc.feedback("ava", ctx, occ, "temperature", 1, 1.0, "I'm too cold")
        ideals.append(fb.ideal_after)
        deltas.append(fb.ideal_after - fb.ideal_before)
    assert deltas[0] > 0
    assert max(abs(d) for d in deltas) <= 1.0 + 1e-6
    assert all(d >= -1e-9 for d in deltas)
    assert abs(deltas[-1]) < 0.02
    assert svc.model.sensation(ctx.thermal(occ), svc.people["ava"].z) <= -0.95
    assert len(svc.people["ava"].updates) == 25


def test_too_hot_lowers_ideal(svc):
    ctx = RoomContext(room="living", kind="living", hour=19, ta=23.0)
    fb = svc.feedback("cleo", ctx, Occupant("cleo", "jumper", 0.8), "temperature", -1, 1.0)
    assert fb.ideal_after < fb.ideal_before


def test_no_change_when_model_already_agrees(svc):
    ctx = RoomContext(room="living", kind="living", hour=19, ta=14.0)
    fb = svc.feedback("ben", ctx, Occupant("ben"), "temperature", 1, 0.5)
    assert not fb.changed


def test_too_bright_lowers_light_bounded_and_converges(svc):
    ctx = RoomContext(room="living", kind="living", hour=20, lux=120.0)
    occ = Occupant("ben", activity="watching TV")
    prev, steps = None, []
    for _ in range(30):
        fb = svc.feedback("ben", ctx, occ, "light", -1, 1.0, "too bright")
        steps.append(fb.ideal_after - fb.ideal_before)
        prev = fb
    assert steps[0] < 0
    assert all(s <= 1e-9 for s in steps)
    assert abs(steps[-1]) < 0.5
    target = 120.0 * np.exp(-0.3) / 350 * 100
    assert prev.ideal_after == pytest.approx(target, abs=1.0)
    first = abs(steps[0]) / 100 * 350
    assert first <= 132 * (1 - np.exp(-0.35)) + 1


def test_light_feedback_is_bucketed(svc):
    ctx = RoomContext(room="living", kind="living", hour=20, lux=40.0)
    occ = Occupant("cleo", activity="watching TV")
    other_ctx, other_occ = RoomContext(room="kitchen", kind="kitchen", hour=8), Occupant("cleo", activity="cooking")
    here_before = svc.level_stake("light", ctx, occ)[0]
    other_before = svc.level_stake("light", other_ctx, other_occ)[0]
    for _ in range(5):
        svc.feedback("cleo", ctx, occ, "light", -1, 1.0)
    here_delta = svc.level_stake("light", ctx, occ)[0] - here_before
    other_delta = svc.level_stake("light", other_ctx, other_occ)[0] - other_before
    assert here_delta < 0 and other_delta <= 0
    assert abs(other_delta) / other_before < abs(here_delta) / here_before


def test_volume_feedback(svc):
    ctx = RoomContext(room="living", kind="living", hour=21, volume_db=45.0)
    fb = svc.feedback("cleo", ctx, Occupant("cleo", activity="watching TV"), "volume", -1, 2.0, "way too loud")
    assert fb.changed and fb.ideal_after < fb.ideal_before
