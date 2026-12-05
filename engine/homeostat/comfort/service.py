from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np

from .conflict import FairnessLedger, Stake, curves, resolve
from .levels import LIGHT_ROOM_LUX, VOLUME_ROOM_DB, LevelPrefs, bucket_key
from .thermal import ThermalContext, ThermalModel

TEMP_RANGE = (16.0, 26.0)
PCT_RANGE = (0.0, 100.0)
EMPTY_TARGET = {"temperature": 16.0, "light": 0.0, "volume": 0.0}
UNITS = {"temperature": "°C", "light": "%", "volume": "%"}
REFERENCE_CLO = 0.5
REFERENCE_MET = 1.1
LUX_AT_FULL = 350.0
DB_AT_ZERO, DB_SPAN = 30.0, 50.0
REFERENCE_BUCKET = ("living", 12.0, None)

ACTIVITY_MET = [
    (("sleep", "nap", "bed"), 0.7, "sleeping"),
    (("lie", "lying", "recline"), 0.8, "reclining"),
    (
        ("tv", "watch", "read", "relax", "sofa", "film", "rest", "sit", "eat", "breakfast", "dinner", "lunch", "game"),
        1.0,
        "seated, quiet",
    ),
    (("work", "study", "computer", "desk", "laptop", "typing", "call", "homework"), 1.1, "seated, typing"),
    (("stand", "dress", "shower", "bath", "kettle", "tea", "coffee"), 1.2, "standing, relaxed"),
    (("cook",), 1.8, "cooking"),
    (("clean", "hoover", "vacuum", "tidy", "laundry", "dish", "wash", "chore"), 2.0, "house cleaning"),
    (("walk", "stairs"), 2.0, "walking"),
    (("exercise", "workout", "yoga", "dance", "gym"), 3.0, "exercise"),
]


def activity_met(activity: str | None) -> tuple[float, str]:
    a = (activity or "").lower()
    for words, met, label in ACTIVITY_MET:
        if any(w in a for w in words):
            return met, label
    return REFERENCE_MET, "seated, light activity"


def to_pct(dim: str, native: float) -> float:
    if dim == "light":
        return float(np.clip(native / LUX_AT_FULL * 100.0, 0.0, 100.0))
    return float(np.clip((native - DB_AT_ZERO) / DB_SPAN * 100.0, 0.0, 100.0))


def tol_pct(dim: str, native_tol: float) -> float:
    return native_tol / LUX_AT_FULL * 100.0 if dim == "light" else native_tol / DB_SPAN * 100.0


def from_fraction(dim: str, fraction: float) -> float:
    return fraction * LUX_AT_FULL if dim == "light" else DB_AT_ZERO + fraction * DB_SPAN


@dataclass
class Occupant:
    person: str
    clothing: str = "T-shirt"
    clo: float = REFERENCE_CLO
    activity: str | None = None


@dataclass
class RoomContext:
    room: str
    kind: str = "living"
    hour: float = 19.0
    ta: float | None = None
    lux: float | None = None
    volume_db: float | None = None
    rh: float = 45.0
    t_out: float | None = 8.0
    season: str = "winter"

    def thermal(self, occ: Occupant, ta: float | None = None) -> ThermalContext:
        met, _ = activity_met(occ.activity)
        t = ta if ta is not None else (self.ta if self.ta is not None else 21.0)
        return ThermalContext(ta=t, clo=occ.clo, met=met, rh=self.rh, t_out=self.t_out, season=self.season)


@dataclass
class PersonPrefs:
    id: str
    z: np.ndarray
    light: LevelPrefs
    volume: LevelPrefs
    updates: list[dict] = field(default_factory=list)
    feedback: int = 0


@dataclass
class Feedback:
    person: str
    room: str
    dimension: str
    direction: int
    magnitude: float
    changed: bool
    before: list[float]
    after: list[float]
    summary_before: dict
    summary_after: dict
    ideal_before: float
    ideal_after: float
    measured: float
    bucket: str | None
    steps: int
    update: dict


class ComfortService:
    """Pure comfort logic, independent of the engine: per-person ideals, minimax compromise, fairness ledger and
    feedback updates. Light and volume are published as % of the output range (100% light ~ 350 lx, volume
    0-100% ~ 30-80 dB) so the home automation can drive outputs directly."""

    def __init__(self, model: ThermalModel, ledger: FairnessLedger | None = None):
        self.model = model
        self.people: dict[str, PersonPrefs] = {}
        self.ledger = ledger or FairnessLedger()
        self.max_latent_norm = 4.0 * float(np.linalg.norm(model.latent_std))

    def reference_context(self) -> ThermalContext:
        return ThermalContext(ta=21.0, clo=REFERENCE_CLO, met=REFERENCE_MET)

    def latent_for_ideal(self, target: float, ctx: ThermalContext | None = None) -> np.ndarray:
        """Smallest move along the latent direction the model is most sensitive to that puts the neutral
        temperature at `target` (used to seed the twin housemates from their stated preferences)."""
        ctx = ctx or self.reference_context()
        u = self.model.sensitivity_direction(ctx)
        lo, hi = -self.max_latent_norm, self.max_latent_norm

        def f(a: float) -> float:
            return self.model.ideal(ctx, a * u)[0] - target

        flo, fhi = f(lo), f(hi)
        if flo * fhi > 0:
            return (lo if abs(flo) < abs(fhi) else hi) * u
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            fm = f(mid)
            if flo * fm <= 0:
                hi = mid
            else:
                lo, flo = mid, fm
        return 0.5 * (lo + hi) * u

    def add_person(
        self,
        pid: str,
        z=None,
        light_fraction: float | None = None,
        volume_fraction: float | None = None,
        light_tol: float = 0.35,
        volume_tol: float = 4.0,
    ) -> PersonPrefs:
        kind, hour, act = REFERENCE_BUCKET
        light = LevelPrefs("light", 1.0, light_tol)
        if light_fraction is not None:
            light.person_bias = max(from_fraction("light", light_fraction), 1.0) / light.ideal(kind, hour, act)
        volume = LevelPrefs("volume", 0.0, volume_tol)
        if volume_fraction is not None:
            volume.person_bias = from_fraction("volume", volume_fraction) - volume.ideal(kind, hour, act)
        p = PersonPrefs(
            id=pid,
            z=np.zeros(self.model.latent_dim) if z is None else np.asarray(z, dtype=np.float64),
            light=light,
            volume=volume,
        )
        self.people[pid] = p
        return p

    def ensure(self, pid: str) -> PersonPrefs:
        return self.people.get(pid) or self.add_person(pid)

    def summary(self, pid: str) -> dict:
        p = self.ensure(pid)
        kind, hour, act = REFERENCE_BUCKET
        return {
            "tempC": round(self.model.ideal(self.reference_context(), p.z)[0], 2),
            "light": round(to_pct("light", p.light.ideal(kind, hour, act)) / 100, 3),
            "volume": round(to_pct("volume", p.volume.ideal(kind, hour, act)) / 100, 3),
        }

    def confidence(self, pid: str) -> float:
        n = self.ensure(pid).feedback
        return round(0.3 + 0.7 * n / (n + 5), 3)

    def preference_vector(self, pid: str) -> dict:
        p = self.ensure(pid)
        return {
            "latent": [round(float(v), 5) for v in p.z],
            "summary": self.summary(pid),
            "confidence": self.confidence(pid),
            "updates": p.updates[-20:],
        }

    def thermal_stake(self, ctx: RoomContext, occ: Occupant) -> tuple[float, float, dict]:
        p = self.ensure(occ.person)
        tctx = ctx.thermal(occ)
        ideal, tol = self.model.ideal(tctx, p.z)
        ref = ThermalContext(
            ta=tctx.ta, clo=REFERENCE_CLO, met=REFERENCE_MET, rh=tctx.rh, t_out=tctx.t_out, season=tctx.season
        )
        ideal_ref, _ = self.model.ideal(ref, p.z)
        met, met_label = activity_met(occ.activity)
        reason = (
            f"{occ.clothing} ({occ.clo:.2f} clo), {met_label} ({met:.1f} met) vs T-shirt 0.50 clo seated "
            f"1.1 met, through the comfort model"
        )
        return ideal, tol, {"reason": reason, "delta": round(ideal - ideal_ref, 2)}

    def level_stake(self, dim: str, ctx: RoomContext, occ: Occupant) -> tuple[float, float, dict]:
        prefs: LevelPrefs = getattr(self.ensure(occ.person), dim)
        ideal = prefs.ideal(ctx.kind, ctx.hour, occ.activity)
        reason, delta = prefs.context_shift(ctx.kind, ctx.hour, occ.activity)
        return (
            to_pct(dim, ideal),
            tol_pct(dim, prefs.tolerance(ideal)),
            {"reason": reason, "delta": round(tol_pct(dim, delta), 2)},
        )

    def measured(self, dim: str, ctx: RoomContext) -> float | None:
        if dim == "temperature":
            return ctx.ta
        native = ctx.lux if dim == "light" else ctx.volume_db
        return None if native is None else round(to_pct(dim, native), 2)

    def decide_dimension(self, dim: str, ctx: RoomContext, occupants: list[Occupant], record: bool = True) -> dict:
        lo, hi = TEMP_RANGE if dim == "temperature" else PCT_RANGE
        measured = self.measured(dim, ctx)
        if not occupants:
            return {
                "room": ctx.room,
                "dimension": dim,
                "target": EMPTY_TARGET[dim],
                "unit": UNITS[dim],
                "method": "empty",
                "perPerson": [],
                "explanation": f"Nobody believed in {ctx.room}: {dim} goes to its setback ({EMPTY_TARGET[dim]:g}"
                f"{UNITS[dim]}).",
                "measured": measured,
            }
        stakes, shifts = [], {}
        weights = self.ledger.weights(dim, [o.person for o in occupants])
        for occ in occupants:
            ideal, tol, shift = (
                self.thermal_stake(ctx, occ) if dim == "temperature" else self.level_stake(dim, ctx, occ)
            )
            stakes.append(Stake(occ.person, ideal, tol, weights[occ.person] if len(occupants) > 1 else 1.0))
            shifts[occ.person] = shift
        res = resolve(stakes, lo, hi)
        if record and len(stakes) > 1:
            self.ledger.record(dim, res.dissatisfaction)
        grid_lo = max(lo, min(s.ideal - 2.5 * s.tolerance for s in stakes))
        grid_hi = min(hi, max(s.ideal + 2.5 * s.tolerance for s in stakes))
        per = [
            {
                "person": s.person,
                "ideal": round(s.ideal, 2),
                "tolerance": round(s.tolerance, 2),
                "weight": round(s.weight, 3),
                "dissatisfaction": round(res.dissatisfaction[s.person], 3),
                "contextShift": shifts[s.person],
            }
            for s in stakes
        ]
        return {
            "room": ctx.room,
            "dimension": dim,
            "target": round(res.target, 2),
            "unit": UNITS[dim],
            "method": res.method,
            "perPerson": per,
            "explanation": self._explain(dim, res, stakes),
            "measured": measured,
            "curves": curves(stakes, grid_lo, grid_hi if grid_hi > grid_lo else grid_lo + 1.0),
            "ledger": self.ledger.snapshot().get(dim, {}),
        }

    def decide(
        self, ctx: RoomContext, occupants: list[Occupant], dims=("temperature", "light", "volume"), record: bool = True
    ) -> list[dict]:
        return [self.decide_dimension(d, ctx, occupants, record) for d in dims]

    @staticmethod
    def _explain(dim: str, res, stakes: list[Stake]) -> str:
        u = UNITS[dim]
        if len(stakes) == 1:
            s = stakes[0]
            return f"Only {s.person} is here: {dim} target = their ideal {s.ideal:.1f}{u}."
        parts = ", ".join(f"{s.person} {s.ideal:.1f}±{s.tolerance:.1f} (w {s.weight:.2f})" for s in stakes)
        return (
            f"Minimax compromise over {parts}: {res.target:.1f}{u} keeps the worst weighted dissatisfaction at "
            f"{res.worst:.2f} tolerances; weights come from the fairness ledger."
        )

    def _thermal_update(self, p: PersonPrefs, tctx: ThermalContext, direction: int, magnitude: float):
        """One-sided update of the latent: make the model agree that at the measured temperature this person feels
        at least `magnitude` sensation units cold (direction +1) or hot (direction -1). Gradient steps on
        hinge^2 + trust region, then a norm cap per message."""
        pm, c = self.model.encode(tctx)
        z0 = p.z.copy()
        z = z0.copy()
        steps = 0
        lr, trust = 0.5, 0.5
        for steps in range(1, 26):  # noqa: B007
            s, g = self.model.sensation_and_grad(pm, c, z)
            v = max(0.0, direction * float(s[0]) + magnitude)
            if v < 1e-3:
                break
            z = z - lr * (2 * v * direction * g[0] + 2 * trust * (z - z0))
        dz = z - z0
        step_cap = 0.75 * float(np.linalg.norm(self.model.latent_std)) * magnitude
        if np.linalg.norm(dz) > step_cap:
            dz *= step_cap / np.linalg.norm(dz)
        z_new = z0 + dz
        if np.linalg.norm(z_new) > self.max_latent_norm:
            z_new *= self.max_latent_norm / np.linalg.norm(z_new)
        return z_new, steps

    def feedback(
        self,
        pid: str,
        ctx: RoomContext,
        occ: Occupant,
        dimension: str,
        direction: int,
        magnitude: float,
        text: str | None = None,
        t: str | None = None,
    ) -> Feedback:
        p = self.ensure(pid)
        summary_before = self.summary(pid)
        bucket = None
        if dimension == "temperature":
            measured = ctx.ta if ctx.ta is not None else self.model.ideal(ctx.thermal(occ), p.z)[0]
            tctx = ctx.thermal(occ, measured)
            ideal_before = self.model.ideal(tctx, p.z)[0]
            before = [float(v) for v in p.z]
            z_new, steps = self._thermal_update(p, tctx, direction, magnitude)
            ideal_after = self.model.ideal(tctx, z_new)[0]
            cap = 1.0 * magnitude
            for _ in range(10):
                if abs(ideal_after - ideal_before) <= cap + 1e-6:
                    break
                z_new = p.z + 0.5 * (z_new - p.z)
                ideal_after = self.model.ideal(tctx, z_new)[0]
            changed = bool(np.linalg.norm(z_new - p.z) > 1e-9)
            p.z = z_new
            after = [float(v) for v in p.z]
            measured_pub = measured
        else:
            prefs: LevelPrefs = getattr(p, dimension)
            native = ctx.lux if dimension == "light" else ctx.volume_db
            if native is None:
                native = prefs.ideal(ctx.kind, ctx.hour, occ.activity)
            bucket = bucket_key(ctx.kind, ctx.hour, occ.activity)
            ideal_before = to_pct(dimension, prefs.ideal(ctx.kind, ctx.hour, occ.activity))
            before = prefs.vector(ctx.kind, ctx.hour, occ.activity)
            changed = prefs.update(ctx.kind, ctx.hour, occ.activity, native, direction, magnitude)
            ideal_after = to_pct(dimension, prefs.ideal(ctx.kind, ctx.hour, occ.activity))
            after = prefs.vector(ctx.kind, ctx.hour, occ.activity)
            steps = 1
            measured_pub = to_pct(dimension, native)
        if changed:
            p.feedback += 1
        summary_after = self.summary(pid)
        update = {
            "t": t or datetime.now(UTC).isoformat(),
            "room": ctx.room,
            "dimension": dimension,
            "direction": direction,
            "magnitude": magnitude,
            "text": text,
            "before": [round(v, 5) for v in before],
            "after": [round(v, 5) for v in after],
            "summaryBefore": summary_before,
            "summaryAfter": summary_after,
        }
        update = {k: v for k, v in update.items() if v is not None}
        p.updates.append(update)
        return Feedback(
            pid,
            ctx.room,
            dimension,
            direction,
            magnitude,
            changed,
            before,
            after,
            summary_before,
            summary_after,
            ideal_before,
            ideal_after,
            float(measured_pub),
            bucket,
            steps,
            update,
        )


__all__ = ["ComfortService", "Occupant", "RoomContext", "activity_met", "to_pct", "LIGHT_ROOM_LUX", "VOLUME_ROOM_DB"]
