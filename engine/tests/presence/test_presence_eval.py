from homeostat.presence.eval import evaluate, fixture_setup


def test_hybrid_beats_every_single_method_on_fixture():
    setup = fixture_setup(hours=0.4, start_h=7.0, train_days=1)
    res = evaluate(setup, log=lambda *a: None)
    rows = res["rows"]
    singles = [r for r in rows if r["size"] == 1]
    hybrid = res["summary"]["hybrid"]
    best_single = max(singles, key=lambda r: r["accuracy"])
    assert hybrid["accuracy"] > best_single["accuracy"]
    assert hybrid["logScore"] > max(r["logScore"] for r in singles)
    assert res["summary"]["bestTriple"]["accuracy"] > best_single["accuracy"]
    h10 = res["heading"]["10s"]
    assert h10["samples"] > 0 and h10["hybrid"] is not None
