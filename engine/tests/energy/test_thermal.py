import numpy as np

from homeostat.energy.household import Household
from homeostat.energy.thermal import build_thermal_model, cop


def model():
    hh = Household()
    return build_thermal_model(hh.rooms, hh.edges)


def test_parameters_are_physical():
    m = model()
    assert m.n == 7
    for r in m.rooms:
        assert 5 < r.ua_w_per_k < 100
        assert 10 < r.tau_h < 120
        assert r.c_mass > 10 * r.c_air
        assert r.radiator_w > r.ua_w_per_k * 20
    ad, bq, bo = m.discrete()
    assert np.all(np.abs(np.linalg.eigvals(ad)) < 1)
    assert np.allclose(ad.sum(axis=1) + bo, 1.0, atol=1e-9)
    assert np.all(bq >= -1e-12)


def test_free_cooling_decays_towards_outdoor():
    m = model()
    temps = m.simulate(m.uniform(20.0), np.zeros((96, m.n)), np.full(96, 5.0))
    assert np.all(np.diff(temps, axis=0) <= 1e-9)
    assert np.all(temps[-1] > 5.0) and np.all(temps[-1] < 20.0)


def test_steady_state_matches_conductance_network():
    m = model()
    q = np.array([r.radiator_w * 0.4 for r in m.rooms])
    temps = m.simulate(m.uniform(10.0), np.tile(q, (48 * 40, 1)), np.full(48 * 40, 5.0))
    ac, bq, bo = m.continuous()
    ss = np.linalg.solve(-ac, bq @ q + bo * 5.0)
    assert np.allclose(temps[-1], ss, atol=0.05)
    ua_a = np.array([r.ua_air for r in m.rooms])
    ua_m = np.array([r.ua_mass for r in m.rooms])
    loss = float(ua_a @ (ss[: m.n] - 5.0) + ua_m @ (ss[m.n :] - 5.0))
    assert abs(loss - q.sum()) < 1e-6 * q.sum()


def test_discrete_step_matches_fine_euler():
    m = model()
    ac, bq, bo = m.continuous()
    t = np.linspace(15, 21, 2 * m.n)
    q = np.array([r.radiator_w for r in m.rooms]) * 0.5
    x = t.copy()
    dt = 0.5
    for _ in range(3600):
        x = x + dt * (ac @ x + bq @ q + bo * 3.0)
    assert np.allclose(m.step(t, q, 3.0), x, atol=2e-3)


def test_thermostat_reaches_setpoint_and_respects_capacity():
    m = model()
    sp = np.full((48, m.n), np.nan)
    sp[10:30] = 20.0
    states, heat = m.thermostat(m.uniform(16.0), sp, np.full(48, 5.0), np.zeros((48, m.n)))
    temps = m.air(states)
    qmax = np.array([r.radiator_w for r in m.rooms])
    assert np.all(heat <= qmax + 1e-6) and np.all(heat >= -1e-9)
    assert np.all(temps[11] - temps[10] > 2.0)
    assert np.all(temps[25:31] > 19.9)
    assert np.all(temps[11:31] < 20.05)
    assert np.all(heat[:10] == 0) and np.all(heat[30:] == 0)


def test_heat_pump_cop_rises_with_outdoor_temperature():
    c = cop(np.array([-5.0, 0.0, 7.0, 15.0]))
    assert np.all(np.diff(c) > 0) and c.min() >= 1.8 and c.max() <= 4.5
