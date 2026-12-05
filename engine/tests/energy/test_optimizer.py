import numpy as np
import pytest

from homeostat.energy.forecast import base_load, load_forecasts
from homeostat.energy.household import Household
from homeostat.energy.market import load_market
from homeostat.energy.optimizer import SLOTS, PlanInputs, optimize, to_dayplan

ECOS = [round(i / 10, 1) for i in range(11)]


@pytest.fixture(scope="module")
def inputs():
    p50, p10, p90, src = base_load(load_forecasts())
    return PlanInputs.from_market(load_market(), p50, p10, p90, src)


def check_constraints(res, hh):
    pl = res.planned
    by_id = {t.id: t for t in hh.tasks}
    for t in hh.tasks:
        s = pl.task_starts[t.id]
        assert t.window_start <= s and s + t.length <= t.deadline
        if t.after:
            a = by_id[t.after]
            assert s >= pl.task_starts[a.id] + a.length
    assert np.all(pl.grid_kw <= hh.fuse_kw + 1e-6)
    assert np.all(pl.grid_kw >= -1e-6)
    qmax = np.array([r.radiator_w for r in res.model.rooms]) / 1000
    assert np.all(pl.heat_kw <= qmax + 1e-6) and np.all(pl.heat_kw >= -1e-6)
    lo, _, used = hh.comfort_bands()
    for k in range(SLOTS):
        for i in range(res.model.n):
            if used[k, i]:
                assert pl.temps[k + 1, i] >= lo[k, i] - 0.25
    assert pl.tank_kwh[1:].min() >= 0


@pytest.mark.parametrize("heat_source", ["gas-boiler", "heat-pump"])
def test_eleven_slider_positions(inputs, heat_source):
    hh = Household(heat_source=heat_source)
    results = [optimize(hh, inputs, eco) for eco in ECOS]
    for eco, r in zip(ECOS, results, strict=True):
        assert r.status == "optimal", r.status
        best_ms = r.time_ms if r.time_ms < 2000 else min(optimize(hh, inputs, eco).time_ms for _ in range(2))
        assert best_ms < 2000, best_ms
        check_constraints(r, hh)
        assert r.planned.comfort["score"] >= r.baseline.comfort["score"] - 0.5
    cost = np.array([r.planned.cost_p for r in results])
    carbon = np.array([r.planned.carbon_g for r in results])
    base_cost, base_carbon = results[0].baseline.cost_p, results[0].baseline.carbon_g
    tol_c, tol_k = 0.002 * base_cost, 0.002 * base_carbon
    assert np.all(np.diff(cost) >= -tol_c), cost
    assert np.all(np.diff(carbon) <= tol_k), carbon
    assert cost[0] <= base_cost
    assert carbon[-1] <= carbon[0] + tol_k


def test_dayplan_shape_and_model(inputs):
    from homeostat.models.energy import DayPlan

    hh = Household()
    res = optimize(hh, inputs, 0.5)
    d = to_dayplan(res, "plan-test", {"kind": "cache", "name": "test"})
    plan = DayPlan.model_validate(d)
    assert len(plan.slots) == SLOTS and len(plan.heating) == len(hh.rooms)
    assert {ld.appliance for ld in plan.loads} == {t.id for t in hh.tasks}
    assert all(ld["reason"] for ld in d["loads"])
    s = d["savings"]
    assert abs(s["costGbp"] - (s["baselineCostGbp"] - s["plannedCostGbp"])) < 1e-2
    assert d["solver"]["variables"] > 0 and d["solver"]["constraints"] > 0


def test_tight_fuse_prevents_overlap(inputs):
    hh = Household(fuse_kw=4.0)
    res = optimize(hh, inputs, 0.0)
    assert res.status == "optimal"
    assert res.planned.grid_kw.max() <= 4.0 + 1e-6


def test_battery_option_runs(inputs):
    hh = Household(battery_kwh=5.0, battery_kw=2.5)
    res = optimize(hh, inputs, 0.0)
    assert res.status == "optimal"
    assert res.planned.cost_p <= optimize(Household(), inputs, 0.0).planned.cost_p + 1e-6
