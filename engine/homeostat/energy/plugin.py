from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from fastapi import HTTPException, Query

from ..core import PRIORITY_ACT, Engine
from ..models.core import DataSource, ModelCard, ModuleInfo
from ..models.energy import (
    DayPlan,
    EnergySettings,
    EnergySettingsRequest,
    FlowGraph,
    ForecastSeries,
    MarketResponse,
    MarketSlot,
    PlanApplyRequest,
    PlanResponse,
)
from ..models.messages import FlowsMessage, PlanMessage
from .currency import SUPPORTED, Currency, convert_flows, load_rate, resolve_code
from .flows import FlowInputs, build_flows
from .forecast import base_load, card_metrics, load_card, load_forecasts
from .household import SLOTS, WATER_USES, FlexTask, Household, slot_of
from .market import GAS_CARBON_G_PER_KWH, load_market, refresh
from .optimizer import PlanInputs, PlanResult, optimize, prepare, to_dayplan
from .thermal import build_thermal_model, cop, load_ideal_taus

AREA = "energy"
M_FORECAST = "energy.forecast"
M_OPT = "energy.optimizer"
M_THERMAL = "energy.thermal"
M_MARKET = "energy.market"
M_FLOWS = "energy.flows"
HEAT_SOURCES = ("gas-boiler", "heat-pump")
TASK_WINDOWS = {"washing_machine": (14, 46), "dishwasher": (None, 48), "tumble_dryer": (16, 48)}


def ds(d: dict) -> DataSource:
    return DataSource(kind=d.get("kind", "synthetic"), name=d.get("name", "?"), note=d.get("note"))


@dataclass
class EnergyState:
    plans: dict[tuple, PlanResult] = field(default_factory=dict)
    prepared: dict[str, tuple] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)
    applied: PlanResult | None = None
    applied_plan: DayPlan | None = None
    applied_trace: str | None = None
    last_plan: PlanResult | None = None
    live: PlanResult | None = None
    frame: Any = None
    frame_at: float = 0.0
    beliefs: list = field(default_factory=list)
    water: dict[tuple[str, str], dict] = field(default_factory=dict)
    prev_minute: float | None = None
    started: set[str] = field(default_factory=set)
    household: Household | None = None
    hh_key: Any = None
    market_trace: str | None = None
    currency: str = "PLN"


def twin_household(engine: Engine) -> Household:
    hh = Household()
    rooms = [
        {"id": r.id, "name": r.name, "kind": r.kind, "floor": r.floor, "plan": r.plan.model_dump()}
        for r in engine.state.rooms.values()
    ]
    if rooms:
        hh.rooms = rooms
        hh.edges = [{"a": e.a, "b": e.b, "via": e.via} for e in engine.state.edges.values()]
    for (room, dim), c in engine.state.comfort.items():
        if dim == "temperature" and getattr(c, "method", "empty") != "empty":
            hh.comfort[room] = (round(c.target - 0.5, 1), round(c.target + 2.5, 1))
    twin = engine.service("twin")
    plan = getattr(twin, "plan", None)
    if plan is None:
        return hh
    schedule: dict[str, list] = {}
    for person, segs in getattr(plan, "segments", {}).items():
        schedule[person] = [(s.start, s.end, s.room) for s in segs if s.room in engine.state.rooms]
    if any(schedule.values()):
        hh.schedule = schedule
        hh.schedule_source = {
            "kind": "synthetic",
            "name": "Twin day schedule",
            "note": f"seed {getattr(twin, 'seed', '?')}",
        }
    try:
        from ..twin.house import APPLIANCES, FIXTURES
    except Exception:
        APPLIANCES, FIXTURES = {}, {}
    defaults = {t.id: t for t in hh.tasks}
    tasks: list[FlexTask] = []
    water: list = []
    for i in getattr(plan, "intervals", []):
        if i.kind == "appliance" and i.id in defaults and i.id not in {t.id for t in tasks}:
            d = defaults[i.id]
            bs = slot_of(i.start)
            length = max(1, int(np.ceil((i.end - i.start) / 30)))
            prof = np.interp(
                np.linspace(0, len(d.profile_kwh) - 1, length), np.arange(len(d.profile_kwh)), d.profile_kwh
            )
            prof = prof * d.kwh / prof.sum()
            ws, dl = TASK_WINDOWS.get(i.id, (d.window_start, d.deadline))
            ws = bs if ws is None else min(ws, bs)
            dl = max(dl, bs + length)
            if dl > SLOTS:
                continue
            tasks.append(FlexTask(i.id, d.label, i.room, [float(v) for v in prof], bs, ws, dl, None, d.water_l, d.note))
        elif i.kind == "water" and i.id in WATER_USES:
            lpm = FIXTURES[i.id].lpm if i.id in FIXTURES else 6.0
            water.append((slot_of(i.start), i.id, i.person, lpm * (i.end - i.start)))
        elif i.kind == "appliance" and i.id == "kettle":
            water.append((slot_of(i.start), "kettle", i.person, None))
    if "tumble_dryer" in APPLIANCES and "tumble_dryer" in defaults:
        tasks.append(defaults["tumble_dryer"])
    if tasks:
        hh.tasks = tasks
    if water:
        hh.water = sorted(water, key=lambda e: (e[0], e[1]))
        hh.water_source = {"kind": "synthetic", "name": "Twin water fixtures and appliance fills"}
    hh.shower_from_tank = not ("shower" in APPLIANCES and APPLIANCES["shower"].nominal_w > 3000)
    return hh


def setup(engine: Engine) -> None:
    market = load_market()
    forecasts = load_forecasts()
    fcard = load_card()
    p50, p10, p90, base_src = base_load(forecasts)
    inputs = PlanInputs.from_market(market, p50, p10, p90, base_src)
    st = EnergyState()
    price_src = ds(market.price_source.to_json())
    plan_source = DataSource(
        kind="cache" if market.price_source.kind == "cache" else "synthetic",
        name=f"MILP over Octopus Agile {market.region} + Carbon Intensity, {market.demo_day}",
        note="cached API data; base load is a Chronos forecast of a real IDEAL home; appliance cycles and building "
        "parameters are labelled assumptions",
    )
    by_type, overall, ideal_note = load_ideal_taus()

    engine.register(
        ModuleInfo(
            id=M_MARKET,
            area=AREA,
            label="Market data (Agile, carbon, weather)",
            kind="io",
            description="Octopus Agile half-hourly unit rates, Carbon Intensity API (regional), gas unit rate and "
            "Open-Meteo outdoor temperature, cached for offline demos",
            status="ready" if market.price_source.kind == "cache" else "degraded",
            source=price_src,
        )
    )
    engine.register(
        ModuleInfo(
            id=M_FORECAST,
            area=AREA,
            label="Chronos-Bolt forecaster",
            kind="model",
            description="Zero-shot probabilistic forecasts (p10/p50/p90) of household demand, price and carbon for "
            "the next 48 half-hours; precomputed because torch + chronos take ~20 s to import on CPU",
            status="ready" if forecasts else "degraded",
            source=DataSource(
                kind="cache" if forecasts else "synthetic",
                name="amazon/chronos-bolt-small, precomputed by ml/forecast/run_forecasts.py",
                note=None if forecasts else "forecasts.json missing",
            ),
            card=ModelCard(
                architecture="Chronos-Bolt small (T5 encoder-decoder, ~48M params), zero-shot",
                params=48_000_000,
                trained_on="pretrained by Amazon on public time series; no fine-tuning here",
                split="; ".join(f"{k}: {v['split']}" for k, v in (fcard or {}).get("series", {}).items())
                or "not evaluated",
                metrics=card_metrics(fcard),
                artifact="engine/artifacts/energy/forecast_card.json",
            ),
        )
    )
    engine.register(
        ModuleInfo(
            id=M_THERMAL,
            area=AREA,
            label="Room thermal model",
            kind="simulator",
            description="Two-node RC model per room (air + structure) coupled over the room graph; gas boiler or "
            "heat pump",
            status="ready",
            source=DataSource(
                kind="dataset" if ideal_note else "synthetic",
                name=ideal_note or "typical UK terrace values",
                note="structure time constants fitted on IDEAL room temperatures; heat loss, radiator and coupling "
                "values are labelled assumptions",
            ),
            card=ModelCard(
                architecture="2R2C per room + inter-room conductances, exact zero-order-hold discretisation (30 min)",
                trained_on=ideal_note or "none (assumed values)",
                split="per-room free-cooling fit on nights with the radiator off; median by room type",
                metrics={f"tauH.{k}": round(v, 1) for k, v in by_type.items()}
                | ({"tauH.all": round(overall, 1)} if overall else {}),
                artifact="engine/artifacts/energy/ideal_rc.json",
            ),
        )
    )
    engine.register(
        ModuleInfo(
            id=M_OPT,
            area=AREA,
            label="Day planner (MILP)",
            kind="algorithm",
            description="Schedules flexible appliances, room heating and hot-water reheat over 48 half-hours: "
            "(1 - eco) * cost + eco * carbon + comfort penalty",
            status="ready",
            source=plan_source,
            card=ModelCard(
                architecture="Mixed-integer linear program, HiGHS via scipy.optimize.milp",
                trained_on="no training; real Agile prices and carbon intensity for the demo day",
                split="checked at 11 eco positions in engine/tests/energy",
                metrics={},
            ),
        )
    )
    engine.register(
        ModuleInfo(
            id=M_FLOWS,
            area=AREA,
            label="Energy and water flows",
            kind="algorithm",
            description="Sankey of electricity, heat and water with cost and CO2 rates, attributed to people by "
            "presence beliefs",
            status="ready",
            source=DataSource(kind="synthetic", name="Flow graph from power frames, plan and twin water events"),
        )
    )

    def household() -> Household:
        key = (
            tuple(sorted(engine.state.rooms)),
            tuple(sorted(engine.state.edges)),
            getattr(engine.service("twin"), "seed", None),
        )
        if st.household is None or key != st.hh_key:
            st.household = twin_household(engine)
            st.hh_key = key
            st.plans.clear()
            st.prepared.clear()
        return st.household

    def solve(eco: float, heat: str) -> PlanResult:
        hh = household()
        eco = round(float(np.clip(eco, 0.0, 1.0)), 2)
        key = (eco, heat)
        with st.lock:
            if key in st.plans:
                return st.plans[key]
            hh.heat_source = heat
            if heat not in st.prepared:
                model = build_thermal_model(hh.rooms, hh.edges, heat)
                st.prepared[heat] = (model, prepare(model, hh, inputs))
            model, pre = st.prepared[heat]
            res = optimize(hh, inputs, eco, model, prepared=pre)
            engine.modules.record(M_OPT, res.time_ms)
            st.plans[key] = res
            info = engine.modules.get(M_OPT)
            if info and info.card:
                info.card.metrics = {
                    "solveMs": round(res.time_ms, 1),
                    "variables": res.variables,
                    "constraints": res.constraints,
                    "binaries": res.binaries,
                }
        return st.plans[key]

    rate = load_rate(market.demo_day)
    st.currency = resolve_code(None)

    def cur() -> Currency:
        return Currency.of(st.currency, rate)

    def plan_model(res: PlanResult, applied: bool) -> DayPlan:
        d = to_dayplan(res, f"plan-{res.model.heat_source}-{res.eco:.2f}", plan_source.wire(), applied, cur())
        d["source"]["note"] = (d["source"].get("note") or "") + f"; schedule: {res.household.schedule_source['name']}"
        return DayPlan.model_validate(d)

    def publish(res: PlanResult, applied: bool = False) -> DayPlan:
        plan = plan_model(res, applied)
        causes = [c for c in (st.market_trace,) if c]
        tid = engine.trace(
            "plan",
            M_OPT,
            f"plan eco {res.eco:.2f} ({res.model.heat_source}): {plan.headline}",
            detail="; ".join(ld.reason or "" for ld in plan.loads),
            causes=causes,
            latency_ms=res.time_ms,
            data={
                "eco": res.eco,
                "status": res.status,
                "variables": res.variables,
                "constraints": res.constraints,
                "savingsGbp": plan.savings.cost_gbp,
                "savings": plan.savings.cost,
                "currency": st.currency,
                "savingsKg": plan.savings.carbon_kg,
                "applied": applied,
            },
        )
        st.last_plan = res
        engine.hub.publish(PlanMessage(plan=plan))
        if applied:
            st.applied_trace = tid
        return plan

    def apply(eco: float, heat: str) -> DayPlan:
        res = solve(eco, heat)
        st.applied = res
        st.started = set()
        st.prev_minute = engine.clock.minute_of_day
        twin = engine.service("twin")
        suppressed = getattr(twin, "suppressed", None)
        tplan = getattr(twin, "plan", None)
        if suppressed is not None and tplan is not None:
            for t in res.household.tasks:
                if res.planned.task_starts[t.id] == res.baseline.task_starts[t.id]:
                    continue
                for i in tplan.intervals:
                    if i.id == t.id and i not in suppressed:
                        suppressed.append(i)
        plan = publish(res, applied=True)
        st.applied_plan = plan
        for ld in plan.loads:
            if ld.planned_start != ld.baseline_start:
                engine.trace(
                    "act",
                    M_OPT,
                    f"{ld.label}: {ld.reason}",
                    room=ld.room,
                    causes=[st.applied_trace] if st.applied_trace else None,
                    data={"appliance": ld.appliance, "plannedStart": ld.planned_start},
                )
        return plan

    class EnergyService:
        def plan(self) -> DayPlan | None:
            return st.applied_plan

        def heating_setpoint(self, room: str, minute: float | None = None) -> dict | None:
            res = st.applied
            if res is None:
                return None
            k = min(SLOTS - 1, int((engine.clock.minute_of_day if minute is None else minute) // 30))
            try:
                i = res.model.index(room)
            except KeyError:
                return None
            q = float(res.planned.heat_kw[k, i])
            return {
                "on": q > 0.05,
                "target": round(float(res.planned.temps[min(k + 1, SLOTS), i]), 1),
                "heatKw": round(q, 3),
                "traceId": st.applied_trace,
            }

        def planned_start(self, appliance: str) -> int | None:
            res = st.applied
            return None if res is None else res.planned.task_starts.get(appliance)

    engine.provide("energy", EnergyService())

    def on_tick(ev: Any) -> None:
        res = st.applied
        now = engine.clock.minute_of_day
        prev = st.prev_minute
        st.prev_minute = now
        if res is None or prev is None or now <= prev or now - prev > 90:
            return
        twin = engine.service("twin")
        if twin is None or not hasattr(twin, "trigger"):
            return
        for t in res.household.tasks:
            ps, bs = res.planned.task_starts[t.id], res.baseline.task_starts[t.id]
            start_min = ps * 30
            if ps == bs or t.id in st.started or not (prev < start_min <= now):
                continue
            st.started.add(t.id)
            try:
                twin.trigger("appliance", appliance=t.id, room=t.room, duration_s=t.length * 1800)
                engine.trace(
                    "act",
                    M_OPT,
                    f"started {t.label} at its planned slot",
                    room=t.room,
                    causes=[st.applied_trace] if st.applied_trace else None,
                )
            except Exception as e:
                engine.trace("act", M_OPT, f"could not start {t.label}: {e}", room=t.room)

    engine.bus.on("tick", on_tick, priority=PRIORITY_ACT + 5)

    def on_frame(f: Any) -> None:
        st.frame = f
        st.frame_at = time.monotonic()

    def on_beliefs(b: Any) -> None:
        st.beliefs = list(b or [])

    def on_water(ev: dict) -> None:
        key = (ev.get("room", "kitchen"), ev.get("fixture", "kitchen_tap"))
        if ev.get("on", True):
            st.water[key] = {"room": key[0], "fixture": key[1], "lpm": float(ev.get("lpm") or 6.0)}
        else:
            st.water.pop(key, None)

    engine.bus.on("power.frame", on_frame)
    engine.bus.on("presence.updated", on_beliefs)
    engine.bus.on("twin.water", on_water)
    engine.bus.on("twin.reset", lambda _: (st.water.clear(), st.started.clear()))

    def current_flows() -> dict:
        k = min(SLOTS - 1, int(engine.clock.minute_of_day // 30))
        res = st.applied or st.live
        sched = None
        if res is not None:
            sched = res.planned if st.applied is not None else res.baseline
        appliances: list[dict] = []
        aggregate = None
        f = st.frame
        if f is not None and time.monotonic() - st.frame_at < 10:
            src = f.source.wire() if hasattr(f, "source") else {"kind": "synthetic", "name": "power frame"}
            for a in f.appliances:
                appliances.append({"id": a.id, "label": a.label, "room": a.room, "w": a.estimate_w})
            aggregate = f.aggregate_w
            elec_note = f"electricity: {src['name']} ({src['kind']})"
        else:
            twin = engine.service("twin")
            if twin is not None and hasattr(twin, "appliances"):
                for a in twin.appliances():
                    if a.on:
                        appliances.append({"id": a.id, "label": a.label, "room": a.room, "w": a.nominal_w})
            elec_note = "electricity: twin truth (nominal appliance watts, no NILM frame)"
        room_heat: dict[str, float] = {}
        dhw = 0.0
        heat_source = "gas-boiler"
        if sched is not None and res is not None:
            heat_source = res.model.heat_source
            for i, r in enumerate(res.model.rooms):
                room_heat[r.id] = float(sched.heat_kw[k, i])
            dhw = float(sched.dhw_kw[k])
        beliefs = [b.wire() if hasattr(b, "wire") else b for b in (st.beliefs or list(engine.state.beliefs.values()))]
        people = {pid: p.name for pid, p in engine.state.people.items()}
        rooms = {rid: r.name for rid, r in engine.state.rooms.items()}
        fi = FlowInputs(
            t=engine.clock.iso(),
            appliances=appliances,
            aggregate_w=aggregate,
            room_heat_kw=room_heat,
            dhw_kw=dhw,
            heat_source=heat_source,
            cop=float(cop(inputs.outdoor_c[k])),
            water=list(st.water.values()),
            beliefs=beliefs,
            price_p=float(inputs.price_p[k]),
            carbon_g=float(inputs.carbon_g[k]),
            gas_p=inputs.gas_p,
            gas_carbon_g=GAS_CARBON_G_PER_KWH,
            room_labels=rooms,
            person_labels=people,
            source={
                "kind": "synthetic",
                "name": "Live flows (twin)",
                "note": f"{elec_note}; heat: {'applied plan' if st.applied else 'baseline schedule'} from the RC "
                f"model; water: twin fixtures; prices: cached Agile/Carbon Intensity slot {k}",
            },
        )
        return convert_flows(build_flows(fi), cur())

    def flows_job() -> None:
        with engine.modules.timed(M_FLOWS):
            g = FlowGraph.model_validate(current_flows())
        engine.hub.publish(FlowsMessage(graph=g))

    engine.every(1.0, flows_job)

    def startup() -> None:
        d = market.day()
        st.market_trace = engine.trace(
            "sense",
            M_MARKET,
            f"market {market.demo_day}: {d['price'].min():.1f}-{d['price'].max():.1f} p/kWh, "
            f"{d['carbon'].min():.0f}-{d['carbon'].max():.0f} gCO2/kWh; shown in {st.currency} at "
            f"1 GBP = {rate.rate} PLN ({rate.source['name']})",
            data={
                "product": market.product,
                "region": market.region,
                "fetchedAt": market.fetched_at,
                "currency": cur().wire(),
            },
        )
        st.live = solve(0.5, "gas-boiler")
        publish(st.live)

        def precompute() -> None:
            for heat in HEAT_SOURCES:
                for i in range(11):
                    try:
                        solve(i / 10, heat)
                    except Exception as e:
                        engine.trace("plan", M_OPT, f"precompute eco {i / 10:.1f} {heat} failed: {e}")
                        return

        threading.Thread(target=precompute, name="energy-precompute", daemon=True).start()

    engine.on_startup(startup)

    r = engine.router("energy")

    @r.get("/plan", response_model=None)
    def get_plan(
        eco: float = Query(0.5, ge=0.0, le=1.0),
        heat: str = Query("gas-boiler"),
    ) -> dict:
        if heat not in HEAT_SOURCES:
            raise HTTPException(400, f"heat must be one of {HEAT_SOURCES}")
        res = solve(eco, heat)
        applied = st.applied is res
        current = st.applied or st.live
        same_heat = current is None or current.model.heat_source == heat
        plan = publish(res, applied) if same_heat and st.last_plan is not res else plan_model(res, applied)
        return PlanResponse(plan=plan).wire()

    @r.post("/plan/apply", response_model=None)
    def post_apply(req: PlanApplyRequest) -> dict:
        heat = req.heat_source or "gas-boiler"
        return PlanResponse(plan=apply(req.eco, heat)).wire()

    @r.get("/market", response_model=None)
    def get_market() -> dict:
        d = market.day()
        times = [t.strftime("%Y-%m-%dT%H:%MZ") for t in market.slot_times()[market.day_index()]]
        series = []
        for key in ("price", "carbon", "demand"):
            s = (forecasts or {}).get("series", {}).get(key)
            if s:
                series.append(ForecastSeries.model_validate(s))
        c_ = cur()
        return MarketResponse(
            date=market.demo_day,
            region=market.region,
            slots=[
                MarketSlot(start=t, price_p=round(float(p), 2), carbon_g=round(float(c), 1), price=c_.unit(float(p)))
                for t, p, c in zip(times, d["price"], d["carbon"], strict=True)
            ],
            price_source=price_src,
            carbon_source=ds(market.carbon_source.to_json()),
            product=market.product,
            gas_p=round(market.gas_p, 3),
            gas_price=c_.unit(market.gas_p),
            currency=c_.wire(),
            gas_carbon_g=GAS_CARBON_G_PER_KWH,
            gas_source=ds(market.gas_source.to_json()),
            outdoor_c=[round(float(v), 1) for v in d["outdoor"]],
            weather_source=ds(market.weather_source.to_json()),
            carbon_national_g=[round(float(v), 1) for v in d["carbonNational"]],
            fetched_at=market.fetched_at,
            forecasts=series or None,
            forecast_card=fcard,
        ).wire()

    @r.get("/flows", response_model=None)
    def get_flows() -> dict:
        return FlowGraph.model_validate(current_flows()).wire()

    @r.get("/model", response_model=None)
    def get_model(heat: str = Query("gas-boiler")) -> dict:
        hh = household()
        model = build_thermal_model(hh.rooms, hh.edges, heat if heat in HEAT_SOURCES else "gas-boiler")
        return {
            "thermal": model.describe(),
            "water": {
                "litresByUse": hh.water_litres(),
                "showerFromTank": hh.shower_from_tank,
                "source": hh.water_source,
            },
            "schedule": hh.schedule_source,
            "tasks": [t.__dict__ for t in hh.tasks],
        }

    def settings_model() -> EnergySettings:
        return EnergySettings.model_validate({"currency": cur().wire(), "available": list(SUPPORTED)})

    @r.get("/settings", response_model=None)
    def get_settings() -> dict:
        return settings_model().wire()

    @r.post("/settings", response_model=None)
    def post_settings(req: EnergySettingsRequest) -> dict:
        if req.currency != st.currency:
            st.currency = req.currency
            c_ = cur()
            engine.trace(
                "plan",
                M_OPT,
                f"display currency set to {c_.code} (1 GBP = {c_.rate} {c_.code}, {c_.source['name']})",
                data={"currency": c_.wire()},
            )
            if st.applied is not None:
                st.applied_plan = plan_model(st.applied, True)
            if st.last_plan is not None:
                publish(st.last_plan, st.applied is st.last_plan)
            flows_job()
        return settings_model().wire()

    @r.post("/market/refresh", response_model=None)
    def post_refresh() -> dict:
        status = refresh(market.demo_day)
        return {"status": status, "note": "restart the engine to load the refreshed cache"}
