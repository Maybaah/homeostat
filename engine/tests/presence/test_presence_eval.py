from homeostat.presence.eval import evaluate, fixture_setup


def test_small_hybrid_beats_every_single_method_on_fixture():
    setup = fixture_setup(hours=0.4, start_h=7.0, train_days=1)
    res = evaluate(setup, log=lambda *a: None)
    rows = res["rows"]
    singles = [r for r in rows if r["size"] == 1]
    best_single = max(singles, key=lambda r: r["accuracy"])
    small = [r for r in rows if r["size"] in (2, 3)]
    assert max(r["accuracy"] for r in small) > best_single["accuracy"]
    assert max(r["logScore"] for r in small) > max(r["logScore"] for r in singles)
    h10 = res["heading"]["10s"]
    assert h10["samples"] > 0 and h10["hybrid"] is not None
