from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, milp

from .currency import GBP, Currency
from .household import (
    BASELINE_REF,
    HOT_WATER_TIMER,
    KWH_PER_L_K,
    SETBACK_C,
    TANK,
    Household,
    baseline_setpoints,
    slot_of,
)
from .market import GAS_CARBON_G_PER_KWH, MarketData
from .thermal import BOILER_EFFICIENCY, BOILER_KW, HEAT_PUMP_KW, ThermalModel, build_thermal_model, cop

SLOTS = 48
H = 0.5
COMFORT_WEIGHT = 0.01
MIP_GAP = 1e-4
AD_EPS = 1e-6
DISP = False


@dataclass
class PlanInputs:
    date: str
    starts: list[datetime]
    price_p: np.ndarray
    carbon_g: np.ndarray
    outdoor_c: np.ndarray
    gas_p: float
    gas_carbon_g: float
    base_kw: np.ndarray
    base_p10_kw: np.ndarray
    base_p90_kw: np.ndarray
    sources: dict = field(default_factory=dict)

    @classmethod
    def from_market(
        cls,
        market: MarketData,
        base_kw: np.ndarray,
        base_p10: np.ndarray | None = None,
        base_p90: np.ndarray | None = None,
        base_source: dict | None = None,
    ) -> PlanInputs:
        d = market.day()
        s = market.day_index()
        starts = market.slot_times()[s]
        return cls(
            date=market.demo_day,
            starts=starts,
            price_p=d["price"],
            carbon_g=d["carbon"],
            outdoor_c=d["outdoor"],
            gas_p=market.gas_p,
            gas_carbon_g=GAS_CARBON_G_PER_KWH,
            base_kw=np.asarray(base_kw, dtype=float),
            base_p10_kw=np.asarray(base_p10 if base_p10 is not None else base_kw, dtype=float),
            base_p90_kw=np.asarray(base_p90 if base_p90 is not None else base_kw, dtype=float),
            sources={
                "price": market.price_source.to_json(),
                "carbon": market.carbon_source.to_json(),
                "gas": market.gas_source.to_json(),
                "weather": market.weather_source.to_json(),
                "baseLoad": base_source or {"kind": "synthetic", "name": "flat base load"},
            },
        )


@dataclass
class Schedule:
    task_starts: dict[str, int]
    heat_kw: np.ndarray
    temps: np.ndarray
    dhw_kw: np.ndarray
    tank_kwh: np.ndarray
    battery_kw: np.ndarray
    grid_kw: np.ndarray
    gas_kw: np.ndarray
    flex_kw: np.ndarray
    cost_p: float
    carbon_g: float
    comfort: dict
    states: np.ndarray | None = None


def task_kw(hh: Household, starts: dict[str, int]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    total = np.zeros(SLOTS)
    per = {}
    for t in hh.tasks:
        row = np.zeros(SLOTS)
        s = starts[t.id]
        for j, e in enumerate(t.profile_kwh):
            if s + j < SLOTS:
                row[s + j] += e / H
        per[t.id] = row
        total += row
    return total, per


def tank_params() -> dict:
    full = TANK["litres"] * KWH_PER_L_K * (TANK["setC"] - TANK["mainsC"])
    return {
        "full": full,
        "min": TANK["minFrac"] * full,
        "loss": TANK["lossKwhPerDay"] / SLOTS / full,
        "kw": TANK["heaterKw"],
    }


def simulate_tank_timer(hh: Household, e0: float, draw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    tp = tank_params()
    on = np.zeros(SLOTS, dtype=bool)
    for a, b in HOT_WATER_TIMER:
        on[slot_of(a) : slot_of(b)] = True
    e = np.zeros(SLOTS + 1)
    q = np.zeros(SLOTS)
    e[0] = e0
    for k in range(SLOTS):
        after_loss = e[k] * (1 - tp["loss"]) - draw[k]
        if on[k]:
            q[k] = min(tp["kw"], max(0.0, (tp["full"] - after_loss) / H))
        e[k + 1] = max(0.0, after_loss + q[k] * H)
    return e, q


def comfort_bands_at_boundaries(hh: Household) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lo, hi, used = hh.comfort_bands()
    lo_b = np.zeros((SLOTS + 1, lo.shape[1]))
    hi_b = np.zeros((SLOTS + 1, lo.shape[1]))
    used_b = np.zeros((SLOTS + 1, lo.shape[1]), dtype=bool)
    for t in range(1, SLOTS + 1):
        prev, nxt = t - 1, min(t, SLOTS - 1)
        lo_b[t] = np.maximum(lo[prev], lo[nxt])
        hi_b[t] = np.minimum(hi[prev], hi[nxt])
        used_b[t] = used[prev] | used[nxt]
    return lo_b, hi_b, used_b


def comfort_metrics(temps: np.ndarray, hh: Household) -> dict:
    lo_b, hi_b, used_b = comfort_bands_at_boundaries(hh)
    dev = np.maximum(lo_b[1:] - temps[1:], 0) + np.maximum(temps[1:] - hi_b[1:], 0)
    used = used_b[1:]
    occ_dev = dev[used]
    score = float(100 * np.mean(np.clip(1 - occ_dev / 2.0, 0, 1))) if occ_dev.size else 100.0
    return {
        "score": round(score, 1),
        "degreeHoursOutside": round(float(occ_dev.sum() * H), 2),
        "occupiedSlots": int(used.sum()),
    }


def cost_carbon(inp: PlanInputs, grid_kw: np.ndarray, gas_kw: np.ndarray) -> tuple[float, float]:
    cost = float(np.sum(grid_kw * H * inp.price_p) + np.sum(gas_kw * H) * inp.gas_p)
    carbon = float(np.sum(grid_kw * H * inp.carbon_g) + np.sum(gas_kw * H) * inp.gas_carbon_g)
    return cost, carbon


def fuel_for_heat(model: ThermalModel, heat_kw_total: np.ndarray, outdoor: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if model.heat_source == "heat-pump":
        return np.zeros(SLOTS), heat_kw_total / cop(outdoor)
    return heat_kw_total / BOILER_EFFICIENCY, np.zeros(SLOTS)


def steady_initial(model: ThermalModel, hh: Household, inp: PlanInputs) -> tuple[np.ndarray, float]:
    sp = baseline_setpoints(hh)
    gains = hh.gains_w()
    t0 = model.uniform(17.0)
    draw = hh.hot_water_draw_kwh()
    e0 = tank_params()["full"]
    for _ in range(4):
        states, _ = model.thermostat(t0, sp, inp.outdoor_c, gains)
        t0 = states[-1]
        e, _ = simulate_tank_timer(hh, e0, draw)
        e0 = e[-1]
    return t0, e0


def run_baseline(model: ThermalModel, hh: Household, inp: PlanInputs, t0: np.ndarray, e0: float) -> Schedule:
    sp = baseline_setpoints(hh)
    gains = hh.gains_w()
    states, heat_w = model.thermostat(t0, sp, inp.outdoor_c, gains)
    temps = model.air(states)
    heat_kw = heat_w / 1000.0
    draw = hh.hot_water_draw_kwh()
    tank, dhw = simulate_tank_timer(hh, e0, draw)
    starts = {t.id: t.baseline_start for t in hh.tasks}
    flex, _ = task_kw(hh, starts)
    gas, hp_el = fuel_for_heat(model, heat_kw.sum(axis=1) + dhw, inp.outdoor_c)
    grid = inp.base_kw + flex + hp_el
    cost, carbon = cost_carbon(inp, grid, gas)
    return Schedule(
        starts,
        heat_kw,
        temps,
        dhw,
        tank,
        np.zeros(SLOTS),
        grid,
        gas,
        flex,
        cost,
        carbon,
        comfort_metrics(temps, hh),
        states,
    )


class _Vars:
    def __init__(self) -> None:
        self.n = 0
        self.lb: list[float] = []
        self.ub: list[float] = []
        self.integ: list[int] = []

    def add(self, count: int, lb: float | np.ndarray, ub: float | np.ndarray, integer: bool = False) -> np.ndarray:
        idx = np.arange(self.n, self.n + count)
        self.n += count
        self.lb.extend(np.broadcast_to(lb, (count,)).tolist())
        self.ub.extend(np.broadcast_to(ub, (count,)).tolist())
        self.integ.extend([1 if integer else 0] * count)
        return idx


class _Rows:
    def __init__(self) -> None:
        self.r: list[int] = []
        self.c: list[int] = []
        self.v: list[float] = []
        self.lo: list[float] = []
        self.hi: list[float] = []
        self.m = 0

    def block(self, local_rows: np.ndarray, cols: np.ndarray, vals: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> None:
        keep = vals != 0
        self.r.extend((np.asarray(local_rows)[keep] + self.m).tolist())
        self.c.extend(np.asarray(cols)[keep].astype(int).tolist())
        self.v.extend(np.asarray(vals, dtype=float)[keep].tolist())
        self.lo.extend(np.asarray(lo, dtype=float).tolist())
        self.hi.extend(np.asarray(hi, dtype=float).tolist())
        self.m += len(lo)

    def add(self, cols, vals, lo: float, hi: float) -> None:
        for c, v in zip(cols, vals, strict=True):
            if v != 0:
                self.r.append(self.m)
                self.c.append(int(c))
                self.v.append(float(v))
        self.lo.append(lo)
        self.hi.append(hi)
        self.m += 1


@dataclass
class PlanResult:
    eco: float
    baseline: Schedule
    planned: Schedule
    status: str
    time_ms: float
    variables: int
    constraints: int
    binaries: int
    objective: float
    model: ThermalModel
    household: Household
    inputs: PlanInputs


def prepare(model: ThermalModel, hh: Household, inp: PlanInputs) -> tuple[np.ndarray, float, Schedule]:
    t0, e0 = steady_initial(model, hh, inp)
    return t0, e0, run_baseline(model, hh, inp, t0, e0)


def optimize(
    hh: Household,
    inp: PlanInputs,
    eco: float,
    model: ThermalModel | None = None,
    time_limit_s: float = 8.0,
    prepared: tuple[np.ndarray, float, Schedule] | None = None,
) -> PlanResult:
    eco = float(np.clip(eco, 0.0, 1.0))
    model = model or build_thermal_model(hh.rooms, hh.edges, hh.heat_source)
    t_start = time.perf_counter()
    t0, e0, base = prepared or prepare(model, hh, inp)
    n = model.n
    ad, bq, bo = model.discrete()
    gains = hh.gains_w()
    lo_b, _, _ = comfort_bands_at_boundaries(hh)
    tp = tank_params()
    draw = hh.hot_water_draw_kwh()
    hp = model.heat_source == "heat-pump"
    copv = cop(inp.outdoor_c)
    qmax = np.array([r.radiator_w for r in model.rooms]) / 1000.0

    wc = (1 - eco) / max(base.cost_p, 1e-6)
    wk = eco / max(base.carbon_g, 1e-6)
    elec_w = H * (wc * inp.price_p + wk * inp.carbon_g)
    gas_w = H / BOILER_EFFICIENCY * (wc * inp.gas_p + wk * inp.gas_carbon_g)

    v = _Vars()
    x = {t.id: v.add(len(t.starts()), 0, 1, integer=True) for t in hh.tasks}
    q = v.add(SLOTS * n, 0, np.tile(qmax, SLOTS)).reshape(SLOTS, n)
    ns = 2 * n
    temp = v.add(SLOTS * ns, -50, 80).reshape(SLOTS, ns)
    sl = v.add(SLOTS * n, 0, np.inf).reshape(SLOTS, n)
    dhw = v.add(SLOTS, 0, tp["kw"])
    tank = v.add(SLOTS, tp["min"], tp["full"])
    grid = v.add(SLOTS, 0, hh.fuse_kw)
    if hh.battery_kwh > 0:
        ch = v.add(SLOTS, 0, hh.battery_kw)
        dis = v.add(SLOTS, 0, hh.battery_kw)
        soc = v.add(SLOTS, 0, hh.battery_kwh)

    c = np.zeros(v.n)
    c[grid] = elec_w
    if not hp:
        c[q.ravel()] = np.repeat(gas_w, n * SLOTS)
        c[dhw] = gas_w
    c[sl.ravel()] = COMFORT_WEIGHT * H

    rows = _Rows()
    for t in hh.tasks:
        rows.add(x[t.id], np.ones(len(x[t.id])), 1, 1)
    by_id = {t.id: t for t in hh.tasks}
    for t in hh.tasks:
        if t.after and t.after in by_id:
            a = by_id[t.after]
            cols = list(x[t.id]) + list(x[a.id])
            vals = list(t.starts()) + [-(s + a.length) for s in a.starts()]
            rows.add(cols, vals, 0, np.inf)

    ad_s = np.where(np.abs(ad) < AD_EPS, 0.0, ad)
    bq_s = np.where(np.abs(bq) * 1000.0 < AD_EPS, 0.0, bq)
    rr = np.arange(ns)
    for k in range(SLOTS):
        rhs = bo * inp.outdoor_c[k] + bq @ gains[k] + (ad @ t0 if k == 0 else 0.0)
        lr = [rr]
        cc = [temp[k]]
        vv = [np.ones(ns)]
        if k > 0:
            lr.append(np.repeat(rr, ns))
            cc.append(np.tile(temp[k - 1], ns))
            vv.append(-ad_s.ravel())
        lr.append(np.repeat(rr, n))
        cc.append(np.tile(q[k], ns))
        vv.append(-bq_s.ravel() * 1000.0)
        rows.block(np.concatenate(lr), np.concatenate(cc), np.concatenate(vv), rhs, rhs)
        ri = np.arange(n)
        rows.block(
            np.concatenate([ri, ri]),
            np.concatenate([temp[k, :n], sl[k]]),
            np.ones(2 * n),
            lo_b[k + 1],
            np.full(n, np.inf),
        )
    cap = model.capacities
    rows.add(temp[SLOTS - 1], cap / 1e6, float(cap @ base.states[-1]) / 1e6, np.inf)

    for k in range(SLOTS):
        cols = [tank[k], dhw[k]]
        vals = [1.0, -H]
        rhs = -draw[k]
        if k == 0:
            rhs += e0 * (1 - tp["loss"])
        else:
            cols.append(tank[k - 1])
            vals.append(-(1 - tp["loss"]))
        rows.add(cols, vals, rhs, rhs)
    rows.add([tank[SLOTS - 1]], [1], min(base.tank_kwh[-1], tp["full"]), np.inf)

    heat_cap = HEAT_PUMP_KW if hp else BOILER_KW
    for k in range(SLOTS):
        rows.add(list(q[k]) + [dhw[k]], [1.0] * (n + 1), -np.inf, heat_cap)

    for k in range(SLOTS):
        cols = [grid[k]]
        vals = [1.0]
        for t in hh.tasks:
            for col, s in zip(x[t.id], t.starts(), strict=True):
                j = k - s
                if 0 <= j < t.length:
                    cols.append(col)
                    vals.append(-t.profile_kwh[j] / H)
        if hp:
            cols += list(q[k]) + [dhw[k]]
            vals += [-1.0 / copv[k]] * (n + 1)
        if hh.battery_kwh > 0:
            cols += [ch[k], dis[k]]
            vals += [-1.0, 1.0]
        rows.add(cols, vals, inp.base_kw[k], inp.base_kw[k])

    if hh.battery_kwh > 0:
        eta = 0.95
        for k in range(SLOTS):
            cols = [soc[k], ch[k], dis[k]]
            vals = [1.0, -H * eta, H / eta]
            rhs = hh.battery_kwh * 0.5 if k == 0 else 0.0
            if k > 0:
                cols.append(soc[k - 1])
                vals.append(-1.0)
            rows.add(cols, vals, rhs, rhs)
        rows.add([soc[SLOTS - 1]], [1], hh.battery_kwh * 0.5, np.inf)

    a = sparse.csr_array((rows.v, (rows.r, rows.c)), shape=(rows.m, v.n))
    res = milp(
        c,
        constraints=LinearConstraint(a, rows.lo, rows.hi),
        integrality=np.array(v.integ),
        bounds=Bounds(v.lb, v.ub),
        options={"time_limit": time_limit_s, "mip_rel_gap": MIP_GAP, "presolve": True, "disp": DISP},
    )
    ms = (time.perf_counter() - t_start) * 1000
    if res.x is None:
        return PlanResult(
            eco, base, base, f"failed: {res.message}", ms, v.n, rows.m, int(sum(v.integ)), float("nan"), model, hh, inp
        )
    sol = res.x
    starts = {}
    for t in hh.tasks:
        starts[t.id] = int(t.starts()[int(np.argmax(sol[x[t.id]]))])
    heat_kw = sol[q]
    states = np.vstack([t0, sol[temp]])
    temps = model.air(states)
    dhw_kw = sol[dhw]
    tank_kwh = np.concatenate([[e0], sol[tank]])
    flex, _ = task_kw(hh, starts)
    gas_kw, hp_el = fuel_for_heat(model, heat_kw.sum(axis=1) + dhw_kw, inp.outdoor_c)
    batt = (sol[ch] - sol[dis]) if hh.battery_kwh > 0 else np.zeros(SLOTS)
    grid_kw = inp.base_kw + flex + hp_el + batt
    cost, carbon = cost_carbon(inp, grid_kw, gas_kw)
    planned = Schedule(
        starts,
        heat_kw,
        temps,
        dhw_kw,
        tank_kwh,
        batt,
        grid_kw,
        gas_kw,
        flex,
        cost,
        carbon,
        comfort_metrics(temps, hh),
        states,
    )
    status = {0: "optimal", 1: "time limit (best found)", 2: "infeasible", 3: "unbounded", 4: "other"}.get(
        res.status, str(res.status)
    )
    return PlanResult(eco, base, planned, status, ms, v.n, rows.m, int(sum(v.integ)), float(res.fun), model, hh, inp)


def _hhmm(d: datetime) -> str:
    return d.strftime("%H:%M")


def _avg(series: np.ndarray, weights: np.ndarray) -> float:
    w = weights.sum()
    return float((series * weights).sum() / w) if w > 0 else float("nan")


def load_reason(task, base_s: int, plan_s: int, inp: PlanInputs, eco: float, cur: Currency = GBP) -> str:
    def stats(s: int) -> tuple[float, float]:
        w = np.zeros(SLOTS)
        for j, e in enumerate(task.profile_kwh):
            if s + j < SLOTS:
                w[s + j] = e
        return _avg(inp.price_p, w), _avg(inp.carbon_g, w)

    bp, bc = stats(base_s)
    pp, pc = stats(plan_s)
    when = _hhmm(inp.starts[plan_s])
    if plan_s == base_s:
        return f"kept at {when}: {cur.fmt_unit(pp)} and {pc:.0f} g/kWh is already the best trade-off in its window"
    focus = "cheapest" if eco < 0.35 else ("lowest-carbon" if eco > 0.65 else "best cost/carbon")
    return (
        f"moved to {when} ({focus} slot in its window): {cur.fmt_unit(pp)} and {pc:.0f} g/kWh "
        f"instead of {cur.fmt_unit(bp)} and {bc:.0f} g at {_hhmm(inp.starts[base_s])}"
    )


def heating_reason(room_id: str, idx: int, res: PlanResult, used: np.ndarray) -> str:
    b = res.baseline.heat_kw[:, idx].sum() * H
    p = res.planned.heat_kw[:, idx].sum() * H
    occ_h = used[:, idx].sum() * H
    versus = f"heat {p:.1f} kWh vs {b:.1f} kWh on the fixed timer"
    if occ_h == 0:
        return f"empty all day: kept above the {SETBACK_C:.0f} C setback only; {versus}"
    return f"used {occ_h:.1f} h: comfort band while used, setback when empty; {versus}"


def to_dayplan(res: PlanResult, plan_id: str, source: dict, applied: bool = False, cur: Currency = GBP) -> dict:
    inp, base, pl, hh, model = res.inputs, res.baseline, res.planned, res.household, res.model
    starts_iso = [s.strftime("%Y-%m-%dT%H:%MZ") for s in inp.starts]
    base_heat = base.heat_kw.sum(axis=1) + base.dhw_kw
    plan_heat = pl.heat_kw.sum(axis=1) + pl.dhw_kw
    slots = []
    for k in range(SLOTS):
        flex_b = base.grid_kw[k] - inp.base_kw[k]
        flex_p = pl.grid_kw[k] - inp.base_kw[k]
        slots.append(
            {
                "start": starts_iso[k],
                "priceP": round(float(inp.price_p[k]), 2),
                "price": cur.unit(float(inp.price_p[k])),
                "carbonG": round(float(inp.carbon_g[k]), 1),
                "baselineKw": round(float(base.grid_kw[k]), 3),
                "plannedKw": round(float(pl.grid_kw[k]), 3),
                "baseLoadKw": round(float(inp.base_kw[k]), 3),
                "plannedP10Kw": round(float(inp.base_p10_kw[k] + flex_p), 3),
                "plannedP90Kw": round(float(inp.base_p90_kw[k] + flex_p), 3),
                "baselineP10Kw": round(float(inp.base_p10_kw[k] + flex_b), 3),
                "baselineP90Kw": round(float(inp.base_p90_kw[k] + flex_b), 3),
                "baselineGasKw": round(float(base.gas_kw[k]), 3),
                "plannedGasKw": round(float(pl.gas_kw[k]), 3),
                "baselineHeatKw": round(float(base_heat[k]), 3),
                "plannedHeatKw": round(float(plan_heat[k]), 3),
                "outdoorC": round(float(inp.outdoor_c[k]), 1),
            }
        )
    loads = []
    for t in hh.tasks:
        bs, ps = base.task_starts[t.id], pl.task_starts[t.id]
        prof = np.array(t.profile_kwh)
        bi, pi = np.arange(bs, bs + t.length), np.arange(ps, ps + t.length)
        bc, bk = float(prof @ inp.price_p[bi]), float(prof @ inp.carbon_g[bi])
        pc, pk = float(prof @ inp.price_p[pi]), float(prof @ inp.carbon_g[pi])
        loads.append(
            {
                "appliance": t.id,
                "label": t.label,
                "baselineStart": starts_iso[bs],
                "plannedStart": starts_iso[ps],
                "durationMin": t.length * 30,
                "kwh": round(t.kwh, 2),
                "flexible": True,
                "room": t.room,
                "windowStart": starts_iso[t.window_start],
                "deadline": (inp.starts[0] + timedelta(minutes=30 * t.deadline)).strftime("%Y-%m-%dT%H:%MZ"),
                "reason": load_reason(t, bs, ps, inp, res.eco, cur),
                "baselineCostP": round(bc, 2),
                "plannedCostP": round(pc, 2),
                "baselineCost": cur.money(bc / 100, 4),
                "plannedCost": cur.money(pc / 100, 4),
                "baselineCarbonG": round(bk, 1),
                "plannedCarbonG": round(pk, 1),
            }
        )
    lo_b, hi_b, used_b = comfort_bands_at_boundaries(hh)
    _, _, used = hh.comfort_bands()
    heating = []
    for i, r in enumerate(model.rooms):
        heating.append(
            {
                "room": r.id,
                "baselineC": [round(float(v), 2) for v in base.temps[:SLOTS, i]],
                "plannedC": [round(float(v), 2) for v in pl.temps[:SLOTS, i]],
                "baselineKw": [round(float(v), 3) for v in base.heat_kw[:, i]],
                "plannedKw": [round(float(v), 3) for v in pl.heat_kw[:, i]],
                "occupied": [bool(v) for v in used[:, i]],
                "minC": [round(float(v), 1) for v in lo_b[1:, i]],
                "maxC": [round(float(v), 1) for v in hi_b[1:, i]],
                "reason": heating_reason(r.id, i, res, used),
            }
        )
    bcost, pcost = base.cost_p / 100, pl.cost_p / 100
    bco2, pco2 = base.carbon_g / 1000, pl.carbon_g / 1000
    save, co2 = bcost - pcost, bco2 - pco2
    csign = "-" if co2 >= 0 else "+"
    headline = f"today: {cur.fmt(-cur.money(save), signed=True)}, {csign}{abs(co2):.1f} kg CO2 vs the usual routine"
    return {
        "id": plan_id,
        "date": inp.date,
        "eco": round(res.eco, 3),
        "slots": slots,
        "loads": loads,
        "heating": heating,
        "savings": {
            "costGbp": round(save, 3),
            "carbonKg": round(co2, 3),
            "baselineCostGbp": round(bcost, 3),
            "plannedCostGbp": round(pcost, 3),
            "baselineCarbonKg": round(bco2, 3),
            "plannedCarbonKg": round(pco2, 3),
            "baselineComfort": base.comfort["score"],
            "plannedComfort": pl.comfort["score"],
            "baselineDegreeHoursOutside": base.comfort["degreeHoursOutside"],
            "plannedDegreeHoursOutside": pl.comfort["degreeHoursOutside"],
            "cost": cur.money(save),
            "baselineCost": cur.money(bcost),
            "plannedCost": cur.money(pcost),
        },
        "solver": {
            "name": "HiGHS (scipy.optimize.milp)",
            "status": res.status,
            "timeMs": round(res.time_ms, 1),
            "variables": res.variables,
            "constraints": res.constraints,
            "objective": round(res.objective, 6) if np.isfinite(res.objective) else 0.0,
            "binaries": res.binaries,
            "mipGap": MIP_GAP,
        },
        "headline": headline,
        "applied": applied,
        "source": source,
        "heatSource": model.heat_source,
        "hotWater": {
            "baselineKw": [round(float(v), 3) for v in base.dhw_kw],
            "plannedKw": [round(float(v), 3) for v in pl.dhw_kw],
            "baselineTankKwh": [round(float(v), 3) for v in base.tank_kwh[:SLOTS]],
            "plannedTankKwh": [round(float(v), 3) for v in pl.tank_kwh[:SLOTS]],
            "drawKwh": [round(float(v), 3) for v in hh.hot_water_draw_kwh()],
        },
        "inputs": inp.sources,
        "assumptions": [
            BASELINE_REF,
            (
                f"comfort penalty {COMFORT_WEIGHT} x baseline-normalised objective per K-hour outside the band in an "
                f"occupied room"
            ),
            "end-of-day stored heat in rooms and tank at least the baseline's, so the plan cannot borrow from tomorrow",
            "the MILP optimises in the tariff's own currency (GBP); money is converted to the display currency after "
            "solving, which cannot change the schedule because the objective is scale-invariant",
        ],
        "currency": cur.wire(),
    }
