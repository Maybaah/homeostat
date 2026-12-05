import math
import time
from typing import Any

from ..core import PRIORITY_DECIDE, Engine, TickEvent
from ..llm import claude_cli
from ..llm.claude_cli import PARSE_MODEL
from ..models.base import Model
from ..models.comfort import (
    ComfortDecision,
    ContextShift,
    FeedbackIntent,
    FeedbackRequest,
    FeedbackResponse,
    PersonComfort,
    PreferenceSummary,
    PreferenceVector,
    PrefUpdate,
)
from ..models.core import DataSource, ModelCard, ModuleInfo
from .parser import parse
from .service import ComfortService, Occupant, RoomContext
from .thermal import CARD, WEIGHTS, ThermalModel, load_card

AREA = "comfort"
THERMAL = "comfort.thermal"
LEVELS = "comfort.levels"
CONFLICT = "comfort.conflict"
PARSER = "comfort.parser"

DIM_OUTPUTS = {"temperature": ("heating",), "light": ("light",), "volume": ("speaker", "tv")}
CHANGE = {"temperature": 0.2, "light": 2.0, "volume": 2.0}
LEDGER_EVERY_MIN = 30.0

THERMAL_SRC = DataSource(
    kind="dataset",
    name="ASHRAE Global Thermal Comfort Database II",
    note="PMV-structured MLP with a person latent, trained in ml/comfort, numpy runtime",
)
LEVELS_SRC = DataSource(
    kind="synthetic",
    name="learned from interaction",
    note="no public dataset for personal light/volume preference: documented defaults updated from chat feedback",
)
CONFLICT_SRC = DataSource(kind="synthetic", name="minimax + fairness ledger", note="algorithm, no learned parameters")
PARSER_SRC = DataSource(kind="api", name="Claude CLI, else Gemini via Worker, else deterministic parser")


class Curves(Model):
    grid: list[float]
    curves: dict[str, list[float]]


class ComfortDecisionDetail(ComfortDecision):
    measured: float | None = None
    curves: Curves | None = None
    ledger: dict[str, dict[str, float]] | None = None


class FeedbackResult(FeedbackResponse):
    changed: bool
    ideal_before: float
    ideal_after: float
    measured: float
    unit: str
    bucket: str | None = None
    parser_note: str | None = None
    decisions: list[ComfortDecisionDetail] = []


class ComfortDetailResponse(Model):
    decisions: list[ComfortDecisionDetail]


def _module(engine: Engine, mid: str, label: str, kind: str, desc: str, src: DataSource, card=None) -> None:
    engine.register(
        ModuleInfo(id=mid, area=AREA, label=label, kind=kind, description=desc, status="ready", source=src, card=card)
    )  # type: ignore[arg-type]


def outdoor_c(hour: float) -> float:
    return 6.5 + 3.5 * math.sin((hour - 9) / 24 * 2 * math.pi)


class ComfortPlugin:
    def __init__(self, engine: Engine, model: ThermalModel):
        self.e = engine
        self.svc = ComfortService(model)
        self.signature: dict[tuple[str, str], tuple] = {}
        self.episodes: dict[tuple[str, str], tuple[tuple[str, ...], float]] = {}
        self.detail: dict[tuple[str, str], ComfortDecisionDetail] = {}
        self.dirty = True
        self.initial: dict[str, tuple[PreferenceSummary, float]] = {}

    def sync_people(self) -> None:
        st = self.e.state
        for pid, person in st.people.items():
            if pid not in self.svc.people:
                s, conf = self.initial.setdefault(pid, (person.prefs.summary, person.prefs.confidence))
                z = self.svc.latent_for_ideal(s.temp_c) if conf > 0 else None
                self.svc.add_person(pid, z, light_fraction=s.light, volume_fraction=s.volume)
            mine = self.preference_vector(pid)
            if [round(v, 4) for v in person.prefs.latent] != [round(v, 4) for v in mine.latent]:
                st.set_prefs(pid, mine)

    def preference_vector(self, pid: str) -> PreferenceVector:
        v = self.svc.preference_vector(pid)
        return PreferenceVector(
            latent=v["latent"],
            summary=PreferenceSummary(
                temp_c=v["summary"]["tempC"], light=v["summary"]["light"], volume=v["summary"]["volume"]
            ),
            confidence=v["confidence"],
            updates=[PrefUpdate.model_validate(u) for u in v["updates"]],
        )

    def occupant(self, pid: str, room: str) -> Occupant:
        st = self.e.state
        person = st.people[pid]
        belief = st.beliefs.get(pid)
        truth = st.truth.get(pid)
        activity = None
        if belief is not None and belief.activity is not None:
            activity = belief.activity.label
        elif truth is not None and truth.room == room:
            activity = truth.activity
        return Occupant(pid, person.clothing.label, person.clothing.clo, activity)

    def context(self, room: str) -> RoomContext:
        st = self.e.state
        hour = self.e.clock.hour
        kind = st.rooms[room].kind if room in st.rooms else "other"
        dyn = st.dynamics.get(room)
        volume_db = None
        for out in st.outputs_in(room):
            if out.kind in DIM_OUTPUTS["volume"] and out.on and out.level is not None:
                volume_db = 30.0 + 50.0 * out.level
                break
        return RoomContext(
            room=room,
            kind=kind,
            hour=hour,
            ta=dyn.temp_c if dyn else None,
            lux=dyn.lux if dyn else None,
            volume_db=volume_db,
            rh=dyn.humidity if dyn and dyn.humidity else 45.0,
            t_out=outdoor_c(hour),
            season="winter" if self.e.clock.day.month in (11, 12, 1, 2, 3) else "summer",
        )

    def dims_for(self, room: str) -> list[str]:
        kinds = {o.kind for o in self.e.state.outputs_in(room)}
        return [d for d, outs in DIM_OUTPUTS.items() if kinds.intersection(outs)]

    def record_ledger(self, key: tuple[str, str], people: tuple[str, ...]) -> bool:
        now = self.e.clock.minute_of_day
        prev = self.episodes.get(key)
        if len(people) < 2:
            self.episodes.pop(key, None)
            return False
        if prev is None or prev[0] != people or (now - prev[1]) % 1440 >= LEDGER_EVERY_MIN:
            self.episodes[key] = (people, now)
            return True
        return False

    def to_model(self, d: dict, tid: str) -> ComfortDecisionDetail:
        src = THERMAL_SRC if d["dimension"] == "temperature" else LEVELS_SRC
        return ComfortDecisionDetail(
            room=d["room"],
            dimension=d["dimension"],
            target=d["target"],
            unit=d["unit"],
            method=d["method"],
            per_person=[
                PersonComfort(
                    person=p["person"],
                    ideal=p["ideal"],
                    tolerance=p["tolerance"],
                    weight=p["weight"],
                    dissatisfaction=p["dissatisfaction"],
                    context_shift=ContextShift(**p["contextShift"]) if p.get("contextShift") else None,
                )
                for p in d["perPerson"]
            ],
            explanation=d["explanation"],
            trace_id=tid,
            source=src,
            measured=d.get("measured"),
            curves=Curves(**d["curves"]) if d.get("curves") else None,
            ledger=d.get("ledger"),
        )

    def recompute(self, rooms: list[str] | None = None, force: bool = False, causes: list[str] | None = None):
        st = self.e.state
        self.sync_people()
        changed: list[ComfortDecisionDetail] = []
        t0 = time.perf_counter()
        for room in rooms or list(st.rooms):
            dims = self.dims_for(room)
            if not dims:
                continue
            ctx = self.context(room)
            people = st.occupants(room)
            occ = [self.occupant(p, room) for p in people if p in st.people]
            for dim in dims:
                key = (room, dim)
                record = self.record_ledger(key, tuple(o.person for o in occ))
                d = self.svc.decide_dimension(dim, ctx, occ, record=record)
                sig = (d["method"], tuple(p["person"] for p in d["perPerson"]))
                prev = self.signature.get(key)
                moved = prev is None or prev[0] != sig or abs(prev[1] - d["target"]) >= CHANGE[dim]
                if not (moved or force or record):
                    continue
                self.signature[key] = (sig, d["target"])
                presence = [st.trace_refs[f"presence:{p}"] for p in people if f"presence:{p}" in st.trace_refs]
                title = (
                    f"{room}: {dim} -> {d['target']:g}{d['unit']} ({d['method']})"
                    if d["method"] != "empty"
                    else f"{room}: {dim} setback, room empty"
                )
                tid = self.e.trace(
                    "decide",
                    THERMAL if dim == "temperature" else (CONFLICT if d["method"] == "compromise" else LEVELS),
                    title,
                    detail=d["explanation"],
                    room=room,
                    causes=[*presence, *(causes or [])],
                    data={
                        "dimension": dim,
                        "target": d["target"],
                        "method": d["method"],
                        "perPerson": d["perPerson"],
                        "measured": d.get("measured"),
                    },
                    source=THERMAL_SRC if dim == "temperature" else LEVELS_SRC,
                )
                model = self.to_model(d, tid)
                self.detail[key] = model
                changed.append(model)
        ms = (time.perf_counter() - t0) * 1000
        if changed:
            self.e.modules.record(THERMAL, ms)
            self.e.state.set_comfort(changed)
        return changed

    def resolve_person(self, body: FeedbackRequest) -> str:
        st = self.e.state
        if body.person and body.person in st.people:
            return body.person
        if body.person:
            raise KeyError(f"unknown person: {body.person}")
        low = body.text.lower()
        named = [pid for pid, p in st.people.items() if p.name.lower() in low or pid in low.split()]
        if len(named) == 1:
            return named[0]
        if body.room:
            here = st.occupants(body.room)
            if len(here) == 1:
                return here[0]
        raise ValueError("say who is speaking: pass person or mention their name")

    def feedback(self, body: FeedbackRequest) -> FeedbackResult:
        st = self.e.state
        self.sync_people()
        pid = self.resolve_person(body)
        t0 = time.perf_counter()
        intent, note = parse(body.text, pid, list(st.people))
        parse_ms = (time.perf_counter() - t0) * 1000
        self.e.modules.record(PARSER, parse_ms)
        if intent is None:
            raise ValueError(
                f"no temperature, light or volume request found in {body.text!r}" + (f" ({note})" if note else "")
            )
        pid = intent.person if intent.person in st.people else pid
        room = body.room or (st.beliefs[pid].room if pid in st.beliefs else None)
        if room is None or room not in st.rooms:
            truth = st.truth.get(pid)
            room = truth.room if truth else next(iter(st.rooms))
        ctx = self.context(room)
        occ = self.occupant(pid, room)
        before = self.preference_vector(pid)
        fb = self.svc.feedback(
            pid, ctx, occ, intent.dimension, intent.direction, intent.magnitude, body.text, t=self.e.clock.iso()
        )
        unit = "°C" if intent.dimension == "temperature" else "%"
        parse_tid = self.e.trace(
            "infer",
            PARSER,
            f"{st.people[pid].name}: {body.text!r} -> {intent.dimension} {intent.direction:+d} x{intent.magnitude:g}",
            person=pid,
            room=room,
            latency_ms=parse_ms,
            data={"parser": intent.parser, "note": note},
            source=DataSource(kind="api", name="Claude Code CLI", note=intent.model or PARSE_MODEL)
            if intent.parser == "claude-cli"
            else DataSource(kind="api", name="Gemini via Worker /api/json", note=note)
            if intent.parser == "gemini"
            else DataSource(kind="synthetic", name="deterministic parser", note=note or "rule-based English parser"),
        )
        what = "latent" if intent.dimension == "temperature" else f"bucket {fb.bucket}"
        learn_tid = self.e.trace(
            "learn",
            THERMAL if intent.dimension == "temperature" else LEVELS,
            f"{st.people[pid].name}: {intent.dimension} ideal {fb.ideal_before:.1f} -> {fb.ideal_after:.1f}{unit}"
            + ("" if fb.changed else " (already agreed, no change)"),
            detail=f"{'gradient steps on the ' if intent.dimension == 'temperature' else 'bounded update of '}{what} "
            f"at measured {fb.measured:.1f}{unit}",
            person=pid,
            room=room,
            causes=[parse_tid],
            data={
                "before": fb.before,
                "after": fb.after,
                "steps": fb.steps,
                "idealBefore": fb.ideal_before,
                "idealAfter": fb.ideal_after,
                "measured": fb.measured,
                "bucket": fb.bucket,
            },
            source=THERMAL_SRC if intent.dimension == "temperature" else LEVELS_SRC,
        )
        fb.update["traceId"] = learn_tid
        after = self.preference_vector(pid)
        st.set_prefs(pid, after)
        decisions = self.recompute([room], force=True, causes=[learn_tid])
        fi = FeedbackIntent(
            person=pid,
            dimension=intent.dimension,
            direction=intent.direction,
            magnitude=intent.magnitude,
            parser=intent.parser,
        )  # type: ignore[arg-type]
        self.e.bus.emit("feedback.applied", {"person": pid, "intent": fi, "traceId": learn_tid})
        return FeedbackResult(
            intent=fi,
            room=room,
            before=before,
            after=after,
            trace_id=learn_tid,
            changed=fb.changed,
            ideal_before=round(fb.ideal_before, 2),
            ideal_after=round(fb.ideal_after, 2),
            measured=round(fb.measured, 2),
            unit=unit,
            bucket=fb.bucket,
            parser_note=note,
            decisions=[d for d in decisions if d.dimension == intent.dimension] or decisions,
        )


def card() -> ModelCard:
    c = load_card()
    return ModelCard(
        architecture=c["architecture"],
        params=c.get("params"),
        trained_on=c["trainedOn"],
        split=c["split"],
        metrics=c["metrics"],
        artifact=c.get("artifact"),
    )


def setup(engine: Engine) -> None:
    if not WEIGHTS.exists() or not CARD.exists():
        raise FileNotFoundError(f"comfort artifacts missing: {WEIGHTS}")
    model = ThermalModel.load()
    _module(
        engine,
        THERMAL,
        "Thermal comfort model",
        "model",
        "Thermal sensation and preference from air temperature, clothing, activity, humidity, outdoor climate and a "
        "6-d person latent; inverted for each person's ideal temperature.",
        THERMAL_SRC,
        card(),
    )
    _module(
        engine,
        LEVELS,
        "Light and volume preferences",
        "algorithm",
        "Per-person preferred level x tolerance by room kind, time of day and activity; documented defaults "
        "updated by bounded feedback steps.",
        LEVELS_SRC,
    )
    _module(
        engine,
        CONFLICT,
        "Fair compromise",
        "algorithm",
        "Minimax of weighted dissatisfaction |x - ideal| / tolerance with a long-run fairness ledger.",
        CONFLICT_SRC,
    )
    _module(
        engine,
        PARSER,
        "Chat feedback parser",
        "io",
        "Claude through the headless Claude Code CLI first, then Gemini structured output through the Worker, "
        "else a deterministic English parser (order set by HOMEOSTAT_LLM).",
        PARSER_SRC,
    )
    claude_cli.register(engine, AREA)
    plugin = ComfortPlugin(engine, model)
    engine.provide("comfort", plugin)

    def on_tick(ev: TickEvent) -> None:
        if ev.n % 2 == 0 or plugin.dirty:
            plugin.dirty = False
            plugin.recompute()

    def mark(_: Any = None) -> None:
        plugin.dirty = True

    engine.bus.on("tick", on_tick, priority=PRIORITY_DECIDE)
    for topic in ("presence.updated", "person.clothing", "home.changed"):
        engine.bus.on(topic, mark)

    r = engine.router("")

    @r.get("/comfort", response_model=ComfortDetailResponse)
    def get_comfort(room: str | None = None) -> ComfortDetailResponse:
        if not plugin.detail:
            plugin.recompute(force=True)
        items = [d for (rm, _), d in plugin.detail.items() if room is None or rm == room]
        return ComfortDetailResponse(decisions=items)

    @r.post("/feedback", response_model=FeedbackResult)
    def post_feedback(body: FeedbackRequest) -> FeedbackResult:
        return plugin.feedback(body)

    c = engine.router("comfort")

    @c.get("/preferences")
    def preferences() -> dict:
        plugin.sync_people()
        return {
            "people": {
                pid: {
                    "latent": [round(float(v), 5) for v in p.z],
                    "summary": plugin.svc.summary(pid),
                    "confidence": plugin.svc.confidence(pid),
                    "light": p.light.dump(),
                    "volume": p.volume.dump(),
                    "updates": p.updates[-20:],
                }
                for pid, p in plugin.svc.people.items()
            },
            "ledger": plugin.svc.ledger.snapshot(),
            "units": {"light": "% (100% ~ 350 lx)", "volume": "% (0-100% ~ 30-80 dB)", "temperature": "°C"},
        }

    @c.post("/reset")
    def reset() -> dict:
        plugin.svc.people.clear()
        plugin.svc.ledger.balance.clear()
        plugin.episodes.clear()
        plugin.sync_people()
        plugin.recompute(force=True)
        return {"ok": True}
