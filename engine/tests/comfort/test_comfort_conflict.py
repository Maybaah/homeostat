import numpy as np
import pytest

from homeostat.comfort.conflict import FairnessLedger, Stake, curves, resolve


def random_stakes(rng, n):
    return [
        Stake(f"p{i}", float(rng.uniform(10, 90)), float(rng.uniform(2, 20)), float(rng.uniform(0.5, 2.0)))
        for i in range(n)
    ]


@pytest.mark.parametrize("seed", range(200))
def test_target_lies_within_ideals(seed):
    rng = np.random.default_rng(seed)
    stakes = random_stakes(rng, int(rng.integers(1, 6)))
    res = resolve(stakes)
    assert min(s.ideal for s in stakes) - 1e-9 <= res.target <= max(s.ideal for s in stakes) + 1e-9


@pytest.mark.parametrize("seed", range(100))
def test_target_is_minimax_optimal(seed):
    rng = np.random.default_rng(1000 + seed)
    stakes = random_stakes(rng, int(rng.integers(2, 6)))
    res = resolve(stakes)
    grid = np.linspace(0, 100, 20001)
    brute = np.max([s.weight * np.abs(grid - s.ideal) / s.tolerance for s in stakes], axis=0).min()
    assert res.worst <= brute + 1e-6


@pytest.mark.parametrize("seed", range(50))
def test_symmetric_pair_gives_midpoint(seed):
    rng = np.random.default_rng(seed)
    a, b, tol = float(rng.uniform(0, 50)), float(rng.uniform(50, 100)), float(rng.uniform(1, 20))
    res = resolve([Stake("a", a, tol), Stake("b", b, tol)])
    assert res.target == pytest.approx((a + b) / 2)
    assert res.dissatisfaction["a"] == pytest.approx(res.dissatisfaction["b"])


def test_single_person_gets_ideal_and_bounds_clip():
    assert resolve([Stake("a", 21.3, 3.0)]).target == pytest.approx(21.3)
    assert resolve([Stake("a", 30.0, 3.0)], lo=16, hi=26).target == pytest.approx(26.0)
    assert resolve([Stake("a", 30.0, 3.0)]).method == "single"


def test_narrow_tolerance_pulls_target():
    res = resolve([Stake("ben", 80, 20), Stake("cleo", 20, 5)])
    assert res.target < 50
    assert res.dissatisfaction["ben"] == pytest.approx(res.dissatisfaction["cleo"])


def test_heavier_weight_pulls_target():
    even = resolve([Stake("a", 20, 5), Stake("b", 80, 5)]).target
    tilted = resolve([Stake("a", 20, 5, 2.0), Stake("b", 80, 5, 1.0)]).target
    assert tilted < even


def test_ledger_rotates_the_loser():
    ledger = FairnessLedger()
    ledger.balance["light"] = {"ben": 1.0, "cleo": 0.0}
    losers, targets, ratios = [], [], []
    for _ in range(12):
        w = ledger.weights("light", ["ben", "cleo"])
        res = resolve([Stake("ben", 80, 15, w["ben"]), Stake("cleo", 20, 15, w["cleo"])])
        loser = max(res.dissatisfaction, key=res.dissatisfaction.get)
        other = "cleo" if loser == "ben" else "ben"
        if losers:
            prev = losers[-1]
            assert w[prev] / w["cleo" if prev == "ben" else "ben"] > ratios[-1]
        losers.append(loser)
        targets.append(res.target)
        ratios.append(w[loser] / w[other])
        ledger.record("light", res.dissatisfaction)
    assert losers[0] == "cleo"
    assert "ben" in losers
    assert abs(targets[-1] - 50) < abs(targets[0] - 50)


def test_ledger_symmetric_stays_balanced():
    ledger = FairnessLedger()
    for _ in range(5):
        w = ledger.weights("temperature", ["a", "b"])
        res = resolve([Stake("a", 19, 3, w["a"]), Stake("b", 23, 3, w["b"])])
        ledger.record("temperature", res.dissatisfaction)
        assert res.target == pytest.approx(21.0)


def test_curves_sampled_on_grid():
    stakes = [Stake("ben", 70, 15), Stake("cleo", 15, 8)]
    c = curves(stakes, 0, 100, 11)
    assert len(c["grid"]) == 11
    assert set(c["curves"]) == {"ben", "cleo"}
    assert c["curves"]["cleo"][0] == pytest.approx(15 / 8, abs=1e-3)
