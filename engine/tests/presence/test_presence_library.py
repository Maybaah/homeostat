import numpy as np

from homeostat.presence.ble import TX_DBM_AT_1M, BleModel, receivers_for_rooms
from homeostat.presence.fixture import fixture_graph
from homeostat.presence.fusion import FusionBank, RoomCommitter, StepEvidence
from homeostat.presence.heading import HabitModel, predict_heading
from homeostat.presence.tables import K_MAX, EvidenceTables
from homeostat.presence.thermal import RES, ThermalArraySim, ThermalCounter


def test_transition_rows_and_adjacency():
    g = fixture_graph()
    T = g.transition(1.0)
    assert np.allclose(T.sum(axis=1), 1.0)
    i = g.index["bedroom"]
    far = [g.index[r] for r in g.ids if g.hops[i, g.index[r]] >= 2] + [g.away]
    assert T[i, far].max() < 1e-3


def test_filter_never_jumps_to_non_adjacent_room_without_evidence():
    g = fixture_graph()
    bank = FusionBank(g, ["ava"], [{"ble": 1.0}])
    for start in g.ids:
        bank.B[:] = 0.0
        bank.B[0, 0, g.index[start]] = 1.0
        post = bank.step(1.0, StepEvidence())
        s = g.index[start]
        allowed = {s} | {int(j) for j in np.flatnonzero(g.state_adj[s])}
        others = [j for j in range(g.n_states) if j not in allowed]
        assert int(post[0, 0].argmax()) in allowed
        assert post[0, 0, others].sum() < 1e-3


def test_strong_non_adjacent_evidence_needs_more_than_one_step():
    g = fixture_graph()
    bank = FusionBank(g, ["ava"], [{"ble": 0.5}])
    bank.B[:] = 0.0
    bank.B[0, 0, g.index["kitchen"]] = 1.0
    LL = np.full((1, g.n_states), -6.0)
    LL[0, g.index["bedroom"]] = 0.0
    post = bank.step(1.0, StepEvidence(identity={"ble": LL}))
    assert int(post[0, 0].argmax()) != g.index["bedroom"]


def test_ble_likelihood_peaks_in_true_room():
    g = fixture_graph()
    model = BleModel(g, receivers_for_rooms(g, g.ids), left_behind=0.0)
    mu, _ = model._table(TX_DBM_AT_1M["phone"])
    for room in g.ids:
        ll = model.loglik(mu[g.index[room]].copy())
        assert g.states[int(ll.argmax())] == room
    ll = model.loglik(np.full(len(g.ids), np.nan))
    assert g.states[int(ll.argmax())] == "away"


def test_ble_fingerprint_calibration_learns_shifted_room():
    g = fixture_graph()
    model = BleModel(g, receivers_for_rooms(g, g.ids), left_behind=0.0)
    mu, _ = model._table(TX_DBM_AT_1M["phone"])
    rng = np.random.default_rng(0)
    shifted = mu[g.index["study"]] - 9.0
    samples = {room: [mu[g.index[room]] + rng.normal(0, 2, len(g.ids)) for _ in range(30)] for room in g.ids}
    samples["study"] = [shifted + rng.normal(0, 2, len(g.ids)) for _ in range(30)]
    assert model.fit_fingerprint(samples) is not None
    assert g.states[int(model.loglik(shifted).argmax())] == "study"


def test_thermal_counter_counts_separate_people():
    g = fixture_graph()
    room = g.spec["living"]
    sim = ThermalArraySim(room, np.random.default_rng(1))
    counter = ThermalCounter()
    for _ in range(20):
        counter.count(sim.frame([]))
    one, _ = counter.count(sim.frame([(room.x + 1.0, room.y + 1.0, 3.0)]))
    two, _ = counter.count(sim.frame([(room.x + 1.0, room.y + 1.0, 3.0), (room.x + 3.6, room.y + 2.8, 3.0)]))
    empty, _ = counter.count(sim.frame([]))
    assert (empty, one, two) == (0, 1, 2)
    assert sim.frame([]).shape == (RES, RES)


def test_anonymous_evidence_is_shared_by_data_association():
    g = fixture_graph()
    tables = EvidenceTables()
    bank = FusionBank(g, ["ava", "ben"], [{"thermal": 1.0, "ble": 1.0}])
    LL = np.zeros((2, g.n_states))
    LL[0, :] = -3.0
    LL[0, g.index["kitchen"]] = 0.0
    A = np.ones((g.n_rooms, K_MAX + 1))
    for room in g.ids:
        A[g.index[room]] = tables.thermal_lik(0)
    A[g.index["kitchen"]] = tables.thermal_lik(1)
    A[g.index["living"]] = tables.thermal_lik(1)
    for _ in range(30):
        bank.step(1.0, StepEvidence(identity={"ble": LL}, anon={"thermal": A}))
    rooms = [g.states[i] for i in bank.map_states()[0]]
    assert rooms == ["kitchen", "living"]


def test_heading_learns_planted_habit():
    g = fixture_graph()
    habits = HabitModel(g)
    for _ in range(12):
        habits.observe_path("ava", 8, "bedroom", ["landing", "hall", "kitchen"])
        habits.observe_path("ava", 21, "living", ["hall", "landing", "bedroom"])
    morning = habits.next_dist("ava", 8, "landing", "hall")
    assert max(morning, key=morning.get) == "kitchen" and morning["kitchen"] > 0.6
    evening = habits.next_dist("ava", 21, "hall", "landing")
    assert max(evening, key=evening.get) == "bedroom"
    untrained = habits.next_dist("ben", 8, "landing", "hall")
    assert max(untrained.values()) < 0.5
    belief = np.zeros(g.n_states)
    belief[g.index["hall"]] = 1.0
    h = predict_heading(g, habits, "ava", 8, "landing", "hall", belief, elapsed_s=2.0)
    assert h is not None and h.room == "kitchen" and h.eta_s > 0


def test_committer_hysteresis():
    c = RoomCommitter(enter_prob=0.6, hold_s=2.0)
    a = np.array([0.9, 0.1])
    b = np.array([0.3, 0.7])
    assert c.update("p", a, 0.0) == (0, None)
    assert c.update("p", b, 1.0) == (0, None)
    assert c.update("p", np.array([0.45, 0.55]), 2.0) == (0, None)
    assert c.update("p", b, 3.0) == (0, None)
    assert c.update("p", b, 5.0) == (1, 0)
