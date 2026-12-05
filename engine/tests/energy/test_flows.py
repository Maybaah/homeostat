import pytest

from homeostat.energy.flows import FlowInputs, balance, build_flows

BELIEFS = [
    {"person": "ava", "probs": {"kitchen": 0.9, "living": 0.1}},
    {"person": "ben", "probs": {"living": 1.0}},
]


def inputs(heat_source):
    return FlowInputs(
        t="2026-12-04T18:00Z",
        appliances=[
            {"id": "kettle", "label": "Kettle", "room": "kitchen", "w": 2200},
            {"id": "tv", "label": "TV", "room": "living", "w": 120},
            {"id": "fridge", "label": "Fridge", "room": "kitchen", "w": 80},
        ],
        aggregate_w=2700,
        room_heat_kw={"living": 1.1, "kitchen": 0.6, "bedroom": 0.0},
        dhw_kw=2.0,
        heat_source=heat_source,
        cop=2.9,
        water=[
            {"room": "bathroom", "fixture": "shower", "lpm": 7.8},
            {"room": "kitchen", "fixture": "sink", "lpm": 4.0},
        ],
        beliefs=BELIEFS,
        price_p=60.0,
        carbon_g=280.0,
        gas_p=8.1,
        gas_carbon_g=182.9,
    )


@pytest.mark.parametrize("heat_source", ["gas-boiler", "heat-pump"])
def test_each_carrier_conserves(heat_source):
    g = build_flows(inputs(heat_source))
    b = balance(g)
    for carrier in ("electricity", "heat", "water") + (("gas",) if heat_source == "gas-boiler" else ()):
        assert carrier in b
        assert b[carrier]["sources"] == pytest.approx(b[carrier]["sinks"], rel=1e-6, abs=1e-6)
        assert b[carrier]["maxNodeImbalance"] < 1e-6
    for node, v in b["converters"].items():
        assert v["in"] == pytest.approx(v["out"], rel=1e-6), node
    ids = {n["id"] for n in g["nodes"]}
    assert all(link["source"] in ids and link["target"] in ids for link in g["links"])
    assert g["rates"]["costGbpPerH"] > 0 and g["rates"]["co2KgPerH"] > 0


def test_attribution_follows_presence():
    g = build_flows(inputs("gas-boiler"))
    people = {p["person"]: p for p in g["attribution"]}
    assert set(people) == {"ava", "ben"}
    assert people["ava"]["electricityKw"] > people["ben"]["electricityKw"]
    to_people = sum(link["value"] for link in g["links"] if link["target"].startswith("person:"))
    assert to_people == pytest.approx(sum(p["electricityKw"] for p in g["attribution"]), rel=1e-6)


def test_empty_house_has_no_dangling_nodes():
    g = build_flows(FlowInputs(t="x", aggregate_w=150))
    assert {n["id"] for n in g["nodes"]} == {"grid", "appl:other", "room:shared", "sink:nobody"}
