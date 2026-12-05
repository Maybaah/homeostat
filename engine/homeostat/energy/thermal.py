from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.linalg import expm
from scipy.optimize import brentq

from .market import ARTIFACTS

SLOT_S = 1800.0
IDEAL_RC = ARTIFACTS / "ideal_rc.json"

HLP_W_PER_M2K = 2.6
TMP_J_PER_M2K = 250e3
AIR_SHARE_OF_UA = 0.33
H_MS_W_PER_M2K = 9.1
AM_PER_AF = 2.5
C_AIR_J_PER_M2K = 30e3
DESIGN_DT_K = 24.0
RADIATOR_OVERSIZE = 1.3
BOILER_EFFICIENCY = 0.85
BOILER_KW = 24.0
HEAT_PUMP_KW = 7.0
OCCUPANT_GAIN_W = 80.0
COUPLING_W_PER_K = {"door": 15.0, "open": 40.0, "stairs": 30.0}

THERMAL_REFERENCES = [
    "Two nodes per room (air + structure). Structure slow time constant from IDEAL free-cooling fits when available",
    (
        "Heat loss parameter 2.6 W/m2K: typical of an older partly insulated UK terrace in SAP-based stock models "
        "(BRE, SAP 10.2 methodology); assumption, not measured for this home"
    ),
    (
        "One third of the room's heat loss through the air node (ventilation + windows), the rest through the "
        "structure; assumption"
    ),
    "Air-to-structure coupling 9.1 W/m2K x 2.5 A_floor: ISO 13790:2008 simple hourly method, medium class",
    "Air node capacity 30 kJ/m2K (air, furniture, light surfaces); assumption",
    "Structure capacity from SAP 10.2 Table 1e medium 250 kJ/m2K only when IDEAL fits are missing",
    (
        "Radiators sized for -3 C outside (24 K design difference) with 30 % oversize, a common UK installer rule of "
        "thumb; assumption"
    ),
    (
        "Gas boiler seasonal efficiency 0.85: typical condensing boiler in UK practice (SAP 10.2 PCDB range "
        "0.80-0.90); assumption"
    ),
    (
        "Heat pump COP = 2.2 + 0.08 * Tout clipped to 1.8-4.5, anchored on the 2.8 median seasonal performance of "
        "the UK Electrification of Heat demonstration (2023); assumption"
    ),
    "Inter-room air conductances (door 15, open plan 40, stairs 30 W/K) are engineering assumptions",
]

ROOM_TYPE_MAP = {
    "living": "livingroom",
    "bedroom": "bedroom",
    "kitchen": "kitchen",
    "study": "study",
    "hall": "hall",
    "bathroom": "bathroom",
    "landing": "hall",
}


@dataclass
class RoomSpec:
    id: str
    name: str
    kind: str
    floor: int
    area_m2: float
    ua_w_per_k: float
    ua_air: float
    ua_mass: float
    h_am: float
    c_air: float
    c_mass: float
    radiator_w: float
    tau_h: float
    tau_source: str


def slow_tau_h(ua_air: float, ua_mass: float, h_am: float, c_air: float, c_mass: float) -> float:
    lap = np.array([[ua_air + h_am, -h_am], [-h_am, ua_mass + h_am]])
    ev = np.linalg.eigvals(-lap / np.array([c_air, c_mass])[:, None]).real
    return float(-1.0 / ev.max() / 3600)


@dataclass
class ThermalModel:
    rooms: list[RoomSpec]
    couplings: list[tuple[int, int, float]]
    heat_source: str = "gas-boiler"
    dt_s: float = SLOT_S
    params_source: str = "typical UK terrace values (assumption)"
    _cache: dict = field(default_factory=dict, repr=False)

    @property
    def n(self) -> int:
        return len(self.rooms)

    @property
    def capacities(self) -> np.ndarray:
        return np.array([r.c_air for r in self.rooms] + [r.c_mass for r in self.rooms])

    def index(self, room_id: str) -> int:
        for i, r in enumerate(self.rooms):
            if r.id == room_id:
                return i
        raise KeyError(room_id)

    def continuous(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        n = self.n
        lap = np.zeros((2 * n, 2 * n))
        to_out = np.zeros(2 * n)
        for i, r in enumerate(self.rooms):
            a, m = i, n + i
            to_out[a], to_out[m] = r.ua_air, r.ua_mass
            lap[a, a] += r.ua_air + r.h_am
            lap[m, m] += r.ua_mass + r.h_am
            lap[a, m] -= r.h_am
            lap[m, a] -= r.h_am
        for i, j, k in self.couplings:
            lap[i, i] += k
            lap[j, j] += k
            lap[i, j] -= k
            lap[j, i] -= k
        c = self.capacities
        ac = -lap / c[:, None]
        bq = np.zeros((2 * n, n))
        bq[:n, :n] = np.diag(1.0 / c[:n])
        return ac, bq, to_out / c

    def discrete(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if "d" not in self._cache:
            ac, bq, bo = self.continuous()
            s, m = ac.shape[0], bq.shape[1] + 1
            big = np.zeros((s + m, s + m))
            big[:s, :s] = ac
            big[:s, s : s + m - 1] = bq
            big[:s, s + m - 1] = bo
            e = expm(big * self.dt_s)
            self._cache["d"] = (e[:s, :s], e[:s, s : s + m - 1], e[:s, s + m - 1])
        return self._cache["d"]

    def uniform(self, temp_c: float) -> np.ndarray:
        return np.full(2 * self.n, float(temp_c))

    def air(self, x: np.ndarray) -> np.ndarray:
        return x[..., : self.n]

    def step(self, x: np.ndarray, q_w: np.ndarray, t_out: float) -> np.ndarray:
        ad, bq, bo = self.discrete()
        return ad @ x + bq @ q_w + bo * t_out

    def simulate(self, x0: np.ndarray, q_w: np.ndarray, t_out: np.ndarray) -> np.ndarray:
        out = np.zeros((len(t_out) + 1, 2 * self.n))
        out[0] = x0
        for k in range(len(t_out)):
            out[k + 1] = self.step(out[k], q_w[k], t_out[k])
        return out

    def thermostat(
        self, x0: np.ndarray, setpoint: np.ndarray, t_out: np.ndarray, gains_w: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        ad, bq, bo = self.discrete()
        n = self.n
        qmax = np.array([r.radiator_w for r in self.rooms])
        steps = len(t_out)
        states = np.zeros((steps + 1, 2 * n))
        heat = np.zeros((steps, n))
        states[0] = x0
        for k in range(steps):
            free = ad @ states[k] + bq @ gains_w[k] + bo * t_out[k]
            on = ~np.isnan(setpoint[k])
            q = np.zeros(n)
            target = np.where(on, setpoint[k], -np.inf)
            active = on & (free[:n] < target)
            fixed = np.zeros(n, dtype=bool)
            for _ in range(n + 1):
                idx = np.where(active & ~fixed)[0]
                if idx.size == 0:
                    break
                rhs = target[idx] - free[idx] - bq[np.ix_(idx, np.arange(n))] @ np.where(fixed, q, 0.0)
                sol = np.linalg.solve(bq[np.ix_(idx, idx)], rhs)
                over = sol > qmax[idx]
                neg = sol < 0
                q[idx] = np.clip(sol, 0.0, qmax[idx])
                if not over.any() and not neg.any():
                    break
                fixed[idx[over]] = True
                active[idx[neg]] = False
                q[idx[neg]] = 0.0
            heat[k] = q
            states[k + 1] = free + bq @ q
        return states, heat

    def describe(self) -> dict:
        return {
            "heatSource": self.heat_source,
            "paramsSource": self.params_source,
            "rooms": [
                {
                    "id": r.id,
                    "areaM2": r.area_m2,
                    "uaWPerK": round(r.ua_w_per_k, 1),
                    "airCKJPerK": round(r.c_air / 1e3),
                    "massCMJPerK": round(r.c_mass / 1e6, 2),
                    "hAmWPerK": round(r.h_am, 1),
                    "radiatorW": round(r.radiator_w),
                    "slowTauH": round(r.tau_h, 1),
                    "tauSource": r.tau_source,
                }
                for r in self.rooms
            ],
            "couplings": [{"a": self.rooms[i].id, "b": self.rooms[j].id, "wPerK": k} for i, j, k in self.couplings],
            "references": THERMAL_REFERENCES,
        }


def cop(t_out: np.ndarray | float) -> np.ndarray:
    return np.clip(2.2 + 0.08 * np.asarray(t_out, dtype=float), 1.8, 4.5)


def load_ideal_taus(path: Path = IDEAL_RC) -> tuple[dict[str, float], float | None, str | None]:
    if not path.exists():
        return {}, None, None
    d = json.loads(path.read_text())
    by_type = {k: v["medianTauH"] for k, v in d.get("byRoomType", {}).items() if v.get("n", 0) >= 3}
    overall = (d.get("overall") or {}).get("medianTauH")
    return (
        by_type,
        overall,
        f"IDEAL free-cooling fit, {len(d.get('rooms') or [])} rooms in {len(d.get('homes') or [])} homes",
    )


def room_spec(r: dict, tau_h: float | None, tau_source: str) -> RoomSpec:
    area = float(r.get("areaM2") or _default_area(r))
    ua = HLP_W_PER_M2K * area
    ua_air = AIR_SHARE_OF_UA * ua
    h_am = H_MS_W_PER_M2K * AM_PER_AF * area
    ua_mass_eff = ua - ua_air
    ua_mass = ua_mass_eff * h_am / (h_am - ua_mass_eff)
    c_air = C_AIR_J_PER_M2K * area
    if tau_h is None:
        c_mass = TMP_J_PER_M2K * area
        tau_h = slow_tau_h(ua_air, ua_mass, h_am, c_air, c_mass)
    else:
        c_mass = brentq(lambda cm: slow_tau_h(ua_air, ua_mass, h_am, c_air, cm) - tau_h, 1e4, 1e10)
    return RoomSpec(
        r["id"],
        r.get("name", r["id"]),
        r.get("kind", "other"),
        int(r.get("floor", 0)),
        area,
        ua,
        ua_air,
        ua_mass,
        h_am,
        c_air,
        c_mass,
        RADIATOR_OVERSIZE * ua * DESIGN_DT_K,
        tau_h,
        tau_source,
    )


def build_thermal_model(
    rooms: list[dict], edges: list[dict], heat_source: str = "gas-boiler", ideal_path: Path = IDEAL_RC
) -> ThermalModel:
    by_type, overall, ideal_note = load_ideal_taus(ideal_path)
    specs: list[RoomSpec] = []
    for r in rooms:
        ideal_type = ROOM_TYPE_MAP.get(r.get("kind", "other"), "other")
        if ideal_type in by_type:
            specs.append(room_spec(r, by_type[ideal_type], f"{ideal_note} ({ideal_type} median)"))
        elif overall:
            specs.append(room_spec(r, overall, f"{ideal_note} (all-room median)"))
        else:
            specs.append(room_spec(r, None, "SAP 10.2 medium thermal mass (assumption)"))
    ids = {s.id: i for i, s in enumerate(specs)}
    couplings = []
    for e in edges:
        if e["a"] in ids and e["b"] in ids:
            couplings.append((ids[e["a"]], ids[e["b"]], COUPLING_W_PER_K.get(e.get("via", "door"), 15.0)))
    source = (
        "IDEAL-grounded structure time constants + typical UK terrace heat loss (labelled)"
        if ideal_note
        else "typical UK terrace values (assumption, labelled)"
    )
    return ThermalModel(specs, couplings, heat_source=heat_source, params_source=source)


DEFAULT_AREAS = {
    "hall": 6.0,
    "living": 16.0,
    "kitchen": 12.0,
    "landing": 5.0,
    "bedroom": 14.0,
    "study": 9.0,
    "bathroom": 5.0,
}


def _default_area(r: dict) -> float:
    plan = r.get("plan")
    if plan and plan.get("w") and plan.get("h") and 3 <= plan["w"] * plan["h"] <= 60:
        return float(plan["w"] * plan["h"])
    return DEFAULT_AREAS.get(r.get("kind", "other"), 10.0)
