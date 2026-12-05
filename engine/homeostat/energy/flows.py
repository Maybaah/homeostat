from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .household import WATER_USES
from .thermal import BOILER_EFFICIENCY

FIXTURE_ALIASES = {
    "shower": "shower",
    "bath": "shower",
    "basin": "basin",
    "sink": "kitchen_tap",
    "tap": "kitchen_tap",
    "kitchen_tap": "kitchen_tap",
    "toilet": "toilet",
    "kettle": "kettle",
    "washing_machine": "washing_machine",
    "dishwasher": "dishwasher",
}


@dataclass
class FlowInputs:
    t: str
    appliances: list[dict] = field(default_factory=list)
    aggregate_w: float | None = None
    room_heat_kw: dict[str, float] = field(default_factory=dict)
    dhw_kw: float = 0.0
    heat_source: str = "gas-boiler"
    cop: float = 3.0
    water: list[dict] = field(default_factory=list)
    beliefs: list[dict] = field(default_factory=list)
    price_p: float = 0.0
    carbon_g: float = 0.0
    gas_p: float = 0.0
    gas_carbon_g: float = 0.0
    room_labels: dict[str, str] = field(default_factory=dict)
    person_labels: dict[str, str] = field(default_factory=dict)
    source: dict = field(default_factory=lambda: {"kind": "synthetic", "name": "flows"})


class _Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.links: dict[tuple[str, str, str], float] = defaultdict(float)
        self.units: dict[str, str] = {}

    def node(self, nid: str, label: str, kind: str, carrier: str | None = None) -> str:
        if nid not in self.nodes:
            n = {"id": nid, "label": label, "kind": kind}
            if carrier:
                n["carrier"] = carrier
            self.nodes[nid] = n
        return nid

    def link(self, a: str, b: str, value: float, carrier: str, unit: str) -> None:
        if value > 1e-6:
            self.links[(a, b, carrier)] += value
            self.units[carrier] = unit

    def out(self) -> tuple[list[dict], list[dict]]:
        used = {a for a, _, _ in self.links} | {b for _, b, _ in self.links}
        nodes = [n for nid, n in self.nodes.items() if nid in used]
        links = [
            {"source": a, "target": b, "value": round(v, 5), "unit": self.units[c], "carrier": c}
            for (a, b, c), v in self.links.items()
        ]
        return nodes, links


def person_shares(beliefs: list[dict]) -> dict[str, dict[str, float]]:
    shares: dict[str, dict[str, float]] = defaultdict(dict)
    for b in beliefs:
        person = b.get("person")
        probs = b.get("probs") or {}
        if not person:
            continue
        for room, p in probs.items():
            if p > 0.05:
                shares[room][person] = shares[room].get(person, 0.0) + float(p)
    return shares


def build_flows(fi: FlowInputs) -> dict:
    g = _Graph()
    shares = person_shares(fi.beliefs)
    room_label = lambda r: fi.room_labels.get(r, r.replace("_", " ").title())  # noqa: E731
    person_label = lambda p: fi.person_labels.get(p, p.title())  # noqa: E731
    attribution: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    grid = g.node("grid", "Grid", "source", "electricity")
    elec_by_room: dict[str, float] = defaultdict(float)
    appl_total = 0.0
    for a in fi.appliances:
        kw = max(float(a.get("w", 0.0)), 0.0) / 1000.0
        if kw <= 0.001:
            continue
        aid = g.node(f"appl:{a['id']}", a.get("label", a["id"]), "appliance", "electricity")
        g.link(grid, aid, kw, "electricity", "kW")
        room = a.get("room") or "shared"
        rid = g.node(f"room:{room}", room_label(room) if room != "shared" else "Whole house", "room")
        g.link(aid, rid, kw, "electricity", "kW")
        elec_by_room[room] += kw
        appl_total += kw
    if fi.aggregate_w is not None:
        other = max(fi.aggregate_w / 1000.0 - appl_total, 0.0)
        if other > 0.001:
            aid = g.node("appl:other", "Always-on & other", "appliance", "electricity")
            g.link(grid, aid, other, "electricity", "kW")
            rid = g.node("room:shared", "Whole house", "room")
            g.link(aid, rid, other, "electricity", "kW")
            elec_by_room["shared"] += other

    heat_total = sum(max(v, 0.0) for v in fi.room_heat_kw.values()) + max(fi.dhw_kw, 0.0)
    gas_kw = 0.0
    hp_el = 0.0
    if heat_total > 1e-6:
        if fi.heat_source == "heat-pump":
            conv = g.node("conv:heat_pump", "Heat pump", "appliance", "heat")
            hp_el = heat_total / max(fi.cop, 1e-6)
            g.link(grid, conv, hp_el, "electricity", "kW")
            amb = g.node("ambient", "Outdoor air (ambient heat)", "source", "heat")
            g.link(amb, conv, heat_total - hp_el, "heat", "kW")
        else:
            gas = g.node("gas", "Gas", "source", "gas")
            conv = g.node("conv:boiler", "Gas boiler", "appliance", "heat")
            gas_kw = heat_total / BOILER_EFFICIENCY
            g.link(gas, conv, gas_kw, "gas", "kW")
            g.link(conv, g.node("sink:flue", "Flue & boiler losses", "sink", "heat"), gas_kw - heat_total, "heat", "kW")
        fabric = g.node("sink:fabric", "Walls, windows & air", "sink", "heat")
        for room, kw in sorted(fi.room_heat_kw.items()):
            if kw <= 1e-6:
                continue
            rad = g.node(f"rad:{room}", f"Radiator {room_label(room)}", "appliance", "heat")
            rid = g.node(f"room:{room}", room_label(room), "room")
            g.link(conv, rad, kw, "heat", "kW")
            g.link(rad, rid, kw, "heat", "kW")
            g.link(rid, fabric, kw, "heat", "kW")
            share = shares.get(room, {})
            tot = sum(share.values())
            for p, v in share.items():
                attribution[p]["heatKw"] += kw * v / max(tot, 1.0)
        if fi.dhw_kw > 1e-6:
            cyl = g.node("heat:cylinder", "Hot water cylinder", "appliance", "heat")
            g.link(conv, cyl, fi.dhw_kw, "heat", "kW")
            g.link(cyl, g.node("sink:stored", "Stored hot water", "sink", "heat"), fi.dhw_kw, "heat", "kW")

    for room, kw in elec_by_room.items():
        rid = f"room:{room}"
        share = shares.get(room, {})
        tot = sum(share.values())
        assigned = 0.0
        for p, v in sorted(share.items()):
            part = kw * v / max(tot, 1.0)
            g.link(rid, g.node(f"person:{p}", person_label(p), "person"), part, "electricity", "kW")
            attribution[p]["electricityKw"] += part
            assigned += part
        if kw - assigned > 1e-6:
            g.link(
                rid,
                g.node("sink:nobody", "Nobody present / shared", "sink", "electricity"),
                kw - assigned,
                "electricity",
                "kW",
            )

    water_total = 0.0
    if fi.water:
        mains = g.node("mains", "Mains water", "source", "water")
        drain = g.node("drain", "Drain", "sink", "water")
        cyl_w = None
        for w in fi.water:
            lpm = max(float(w.get("lpm", 0.0)), 0.0)
            if lpm <= 0:
                continue
            fixture = FIXTURE_ALIASES.get(str(w.get("fixture", "")).lower(), "kitchen_tap")
            use = WATER_USES[fixture]
            hot = lpm * use.hot_fraction
            uid = g.node(f"use:{fixture}", use.label, "appliance", "water")
            g.link(mains, uid, lpm - hot, "water", "L/min")
            if hot > 0:
                cyl_w = cyl_w or g.node("water:cylinder", "Hot water (cylinder)", "appliance", "water")
                g.link(mains, cyl_w, hot, "water", "L/min")
                g.link(cyl_w, uid, hot, "water", "L/min")
            g.link(uid, drain, lpm, "water", "L/min")
            water_total += lpm
            room = w.get("room") or use.room
            share = shares.get(room, {})
            tot = sum(share.values())
            for p, v in share.items():
                attribution[p]["waterLpm"] += lpm * v / max(tot, 1.0)

    elec_kw = (fi.aggregate_w / 1000.0 if fi.aggregate_w is not None else appl_total) + hp_el
    cost = elec_kw * fi.price_p / 100 + gas_kw * fi.gas_p / 100
    co2 = elec_kw * fi.carbon_g / 1000 + gas_kw * fi.gas_carbon_g / 1000
    people = []
    for p, a in sorted(attribution.items()):
        pe, ph, pw = a.get("electricityKw", 0.0), a.get("heatKw", 0.0), a.get("waterLpm", 0.0)
        pgas = ph / BOILER_EFFICIENCY if fi.heat_source != "heat-pump" else 0.0
        pel = pe + (ph / max(fi.cop, 1e-6) if fi.heat_source == "heat-pump" else 0.0)
        people.append(
            {
                "person": p,
                "electricityKw": round(pe, 4),
                "heatKw": round(ph, 4),
                "waterLpm": round(pw, 3),
                "costGbpPerH": round(pel * fi.price_p / 100 + pgas * fi.gas_p / 100, 4),
                "co2KgPerH": round(pel * fi.carbon_g / 1000 + pgas * fi.gas_carbon_g / 1000, 4),
            }
        )
    nodes, links = g.out()
    return {
        "t": fi.t,
        "nodes": nodes,
        "links": links,
        "source": fi.source,
        "rates": {
            "electricityKw": round(elec_kw, 4),
            "gasKw": round(gas_kw, 4),
            "heatKw": round(heat_total, 4),
            "waterLpm": round(water_total, 3),
            "costGbpPerH": round(cost, 4),
            "co2KgPerH": round(co2, 4),
            "priceP": round(fi.price_p, 2),
            "carbonG": round(fi.carbon_g, 1),
        },
        "attribution": people,
    }


def balance(graph: dict) -> dict[str, dict]:
    """Per carrier: flow leaving sources vs entering sinks and the worst pass-through imbalance.

    Converter nodes (`conv:*`) count as a sink for what enters and a source for what leaves; their own
    energy balance across kW carriers is reported under the key "converters".
    """
    out: dict[str, dict] = {}
    by_c: dict[str, list[dict]] = defaultdict(list)
    conv_in: dict[str, float] = defaultdict(float)
    conv_out: dict[str, float] = defaultdict(float)
    for link in graph["links"]:
        by_c[link["carrier"]].append(link)
        if link["target"].startswith("conv:"):
            conv_in[link["target"]] += link["value"]
        if link["source"].startswith("conv:"):
            conv_out[link["source"]] += link["value"]
    for c, links in by_c.items():
        inflow: dict[str, float] = defaultdict(float)
        outflow: dict[str, float] = defaultdict(float)
        for link in links:
            outflow[link["source"]] += link["value"]
            inflow[link["target"]] += link["value"]
        nodes = set(inflow) | set(outflow)
        src = sum(outflow[n] for n in nodes if n not in inflow or n.startswith("conv:"))
        snk = sum(inflow[n] for n in nodes if n not in outflow or n.startswith("conv:"))
        through = [
            abs(inflow[n] - outflow[n]) for n in nodes if n in inflow and n in outflow and not n.startswith("conv:")
        ]
        out[c] = {"sources": src, "sinks": snk, "maxNodeImbalance": max(through, default=0.0)}
    out["converters"] = {n: {"in": conv_in[n], "out": conv_out[n]} for n in set(conv_in) | set(conv_out)}
    return out
