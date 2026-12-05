import time
from datetime import datetime, timedelta

import numpy as np
from fastapi import Query

from ..core import Engine
from ..models.energy import (
    DayPlan,
    FlowGraph,
    FlowLink,
    FlowNode,
    MarketResponse,
    MarketSlot,
    PlanApplyRequest,
    PlanResponse,
    PlanSavings,
    PlanSlot,
    RoomHeatingPlan,
    ScheduledLoad,
    SolverStats,
)
from ..models.messages import FlowsMessage, PlanMessage
from ..models.power import PowerFrame
from ._common import register_stub, rng_for

AREA = "energy"
MODULE = "energy.stub"
FLEX = [("washing_machine", "Washing machine", 19.0, 120, 1.1), ("dishwasher", "Dishwasher", 21.0, 150, 1.0)]
BASE_KW = (
    [0.25] * 12
    + [0.3] * 2
    + [0.9, 1.1, 0.7]
    + [0.4] * 17
    + [0.8, 1.2, 1.4, 1.1, 0.9, 0.7, 0.6, 0.5, 0.4, 0.35, 0.3, 0.3, 0.25, 0.25]
)


def setup(engine: Engine) -> None:
    source = register_stub(
        engine,
        AREA,
        MODULE,
        "Energy planner and flows",
        "Greedy load shifting over a synthetic tariff; flows derived from power frames.",
        "synthetic Agile-shaped prices and carbon, greedy not MILP",
    )
    rng = rng_for(engine, AREA)
    day = engine.clock.day
    hours = np.arange(48) / 2
    price = (
        15
        + 4 * np.sin((hours - 9) / 24 * 2 * np.pi)
        - 6 * ((hours < 6) | (hours >= 23))
        + 16 * ((hours >= 16) & (hours < 19))
        + rng.normal(0, 1.2, 48)
    )
    carbon = (
        190 + 40 * np.cos((hours - 18) / 24 * 2 * np.pi) - 35 * np.exp(-((hours - 13) ** 2) / 8) + rng.normal(0, 6, 48)
    )
    starts = [
        (datetime.combine(day, datetime.min.time()) + timedelta(minutes=30 * i)).isoformat(timespec="minutes")
        for i in range(48)
    ]
    market = [
        MarketSlot(start=s, price_p=round(float(p), 2), carbon_g=round(float(c), 1))
        for s, p, c in zip(starts, price, carbon, strict=True)
    ]
    state: dict = {"plan": None, "frame": None, "water_lpm": {}}

    def plan_for(eco: float) -> DayPlan:
        t0 = time.perf_counter()
        eco = float(np.clip(eco, 0, 1))
        score = (1 - eco) * (price / price.max()) + eco * (carbon / carbon.max())
        baseline = np.array(BASE_KW, dtype=float)
        planned = baseline.copy()
        loads = []
        for aid, label, start_h, dur, kwh in FLEX:
            n = int(np.ceil(dur / 30))
            b0 = int(start_h * 2)
            best = min(range(0, 48 - n), key=lambda s: float(score[s : s + n].sum()))
            per = kwh / (n / 2)
            baseline[b0 : b0 + n] += per
            planned[best : best + n] += per
            loads.append(
                ScheduledLoad(
                    appliance=aid,
                    label=label,
                    baseline_start=starts[b0],
                    planned_start=starts[best],
                    duration_min=dur,
                    kwh=kwh,
                    flexible=True,
                )
            )
        heating = []
        for room in sorted(engine.state.rooms):
            if not any(o.kind == "heating" for o in engine.state.outputs_in(room)):
                continue
            base = [20.0 if (6.5 <= h < 9 or 17 <= h < 23) else 16.0 for h in hours]
            heating.append(
                RoomHeatingPlan(
                    room=room, baseline_c=base, planned_c=[round(b - (eco * 1.0 if b > 16 else 0), 1) for b in base]
                )
            )
        bc = float((baseline * 0.5 * price).sum() / 100)
        pc = float((planned * 0.5 * price).sum() / 100) - eco * 0.1 * len(heating)
        bco = float((baseline * 0.5 * carbon).sum() / 1000)
        pco = float((planned * 0.5 * carbon).sum() / 1000) - eco * 0.15 * len(heating)
        slots = [
            PlanSlot(
                start=m.start,
                price_p=m.price_p,
                carbon_g=m.carbon_g,
                baseline_kw=round(float(b), 3),
                planned_kw=round(float(p), 3),
            )
            for m, b, p in zip(market, baseline, planned, strict=True)
        ]
        savings = PlanSavings(
            cost_gbp=round(bc - pc, 2),
            carbon_kg=round(bco - pco, 2),
            baseline_cost_gbp=round(bc, 2),
            planned_cost_gbp=round(pc, 2),
            baseline_carbon_kg=round(bco, 2),
            planned_carbon_kg=round(pco, 2),
        )
        ms = (time.perf_counter() - t0) * 1000
        engine.modules.record(MODULE, ms)
        return DayPlan(
            id=f"plan-{eco:.2f}",
            date=day.isoformat(),
            eco=eco,
            slots=slots,
            loads=loads,
            heating=heating,
            savings=savings,
            solver=SolverStats(
                name="greedy-stub",
                status="ok",
                time_ms=round(ms, 2),
                variables=0,
                constraints=0,
                objective=round(pc, 3),
            ),
            headline=f"today: -£{savings.cost_gbp:.2f}, -{savings.carbon_kg:.1f} kg CO2 (stub)",
            applied=False,
            source=source,
        )

    def apply(eco: float) -> DayPlan:
        plan = plan_for(eco)
        plan.applied = True
        state["plan"] = plan
        engine.trace("plan", MODULE, plan.headline, data={"eco": eco})
        engine.hub.publish(PlanMessage(plan=plan))
        return plan

    engine.on_startup(lambda: apply(0.5))

    def on_frame(f: PowerFrame) -> None:
        state["frame"] = f

    def on_water(ev: dict) -> None:
        key = ev.get("room", "kitchen")
        if ev.get("on", True):
            state["water_lpm"][key] = float(ev.get("lpm", 6.0))
        else:
            state["water_lpm"].pop(key, None)

    engine.bus.on("power.frame", on_frame)
    engine.bus.on("twin.water", on_water)

    def flows() -> None:
        f: PowerFrame | None = state["frame"]
        nodes = [
            FlowNode(id="grid", label="Grid", kind="source", carrier="electricity"),
            FlowNode(id="gas", label="Gas", kind="source", carrier="gas"),
            FlowNode(id="mains", label="Mains water", kind="source", carrier="water"),
            FlowNode(id="electricity", label="Electricity", kind="carrier", carrier="electricity"),
            FlowNode(id="heat", label="Heat", kind="carrier", carrier="heat"),
            FlowNode(id="water", label="Water", kind="carrier", carrier="water"),
        ]
        links: list[FlowLink] = []
        total = f.aggregate_w if f else 300.0
        links.append(
            FlowLink(source="grid", target="electricity", value=round(total, 1), unit="W", carrier="electricity")
        )
        if f:
            for a in f.appliances:
                if a.estimate_w > 5:
                    nodes.append(FlowNode(id=f"app:{a.id}", label=a.label, kind="appliance", carrier="electricity"))
                    links.append(
                        FlowLink(
                            source="electricity",
                            target=f"app:{a.id}",
                            value=a.estimate_w,
                            unit="W",
                            carrier="electricity",
                        )
                    )
                    if a.room:
                        if not any(n.id == f"room:{a.room}" for n in nodes):
                            nodes.append(FlowNode(id=f"room:{a.room}", label=a.room, kind="room"))
                        links.append(
                            FlowLink(
                                source=f"app:{a.id}",
                                target=f"room:{a.room}",
                                value=a.estimate_w,
                                unit="W",
                                carrier="electricity",
                            )
                        )
        heat_rooms = [o.room for o in engine.state.outputs.values() if o.kind == "heating" and o.on]
        if heat_rooms:
            links.append(FlowLink(source="gas", target="heat", value=1200.0 * len(heat_rooms), unit="W", carrier="gas"))
            for room in heat_rooms:
                if not any(n.id == f"room:{room}" for n in nodes):
                    nodes.append(FlowNode(id=f"room:{room}", label=room, kind="room"))
                links.append(FlowLink(source="heat", target=f"room:{room}", value=1200.0, unit="W", carrier="heat"))
        for room, lpm in state["water_lpm"].items():
            links.append(FlowLink(source="mains", target="water", value=lpm, unit="L/min", carrier="water"))
            if not any(n.id == f"room:{room}" for n in nodes):
                nodes.append(FlowNode(id=f"room:{room}", label=room, kind="room"))
            links.append(FlowLink(source="water", target=f"room:{room}", value=lpm, unit="L/min", carrier="water"))
        engine.hub.publish(FlowsMessage(graph=FlowGraph(t=engine.clock.iso(), nodes=nodes, links=links, source=source)))

    engine.every(1.0, flows)

    r = engine.router("energy")

    @r.get("/plan", response_model=PlanResponse)
    def get_plan(eco: float = Query(0.5, ge=0, le=1)) -> PlanResponse:
        plan = plan_for(eco)
        engine.hub.publish(PlanMessage(plan=plan))
        return PlanResponse(plan=plan)

    @r.post("/plan/apply", response_model=PlanResponse)
    def apply_plan(body: PlanApplyRequest) -> PlanResponse:
        return PlanResponse(plan=apply(body.eco))

    @r.get("/market", response_model=MarketResponse)
    def get_market() -> MarketResponse:
        return MarketResponse(
            date=day.isoformat(), region="C (London)", slots=market, price_source=source, carbon_source=source
        )
