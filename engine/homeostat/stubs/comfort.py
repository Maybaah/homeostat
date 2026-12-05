import re

import numpy as np

from ..core import PRIORITY_DECIDE, Engine, TickEvent
from ..models.comfort import (
    ComfortDecision,
    ComfortResponse,
    ContextShift,
    FeedbackIntent,
    FeedbackRequest,
    FeedbackResponse,
    PersonComfort,
    PreferenceSummary,
    PreferenceVector,
    PrefUpdate,
)
from ._common import register_stub, room_of

AREA = "comfort"
MODULE = "comfort.stub"
DIMS = {
    "temperature": ("°C", 1.5),
    "light": ("%", 0.15),
    "volume": ("%", 0.15),
}
OUTPUT_FOR = {"temperature": ("heating",), "light": ("light",), "volume": ("speaker", "tv")}
PATTERNS = [
    (r"cold|chilly|freezing|cool", "temperature", 1),
    (r"hot|warm|stuffy|boiling", "temperature", -1),
    (r"too bright|bright|glare|blinding", "light", -1),
    (r"dark|dim|gloomy", "light", 1),
    (r"loud|noisy", "volume", -1),
    (r"quiet|can't hear|cannot hear", "volume", 1),
]


def ideal_for(engine: Engine, pid: str, dim: str, hour: float) -> tuple[float, ContextShift | None]:
    p = engine.state.people[pid]
    s = p.prefs.summary
    if dim == "temperature":
        delta = round(-(p.clothing.clo - 0.6) * 4.0, 2)
        shift = (
            ContextShift(reason=f"wearing {p.clothing.label} ({p.clothing.clo} clo), stub linear rule", delta=delta)
            if abs(delta) >= 0.05
            else None
        )
        return s.temp_c + delta, shift
    if dim == "light":
        base = s.light * 100
        if hour >= 21 or hour < 6:
            return base * 0.6, ContextShift(reason="late evening", delta=round(-base * 0.4, 1))
        return base, None
    return s.volume * 100, None


def minimax(ideals: list[float], tols: list[float], weights: list[float]) -> tuple[float, list[float]]:
    lo, hi = min(ideals), max(ideals)
    grid = np.linspace(lo, hi, 201) if hi > lo else np.array([lo])
    cost = np.max([w * np.abs(grid - i) / t for i, t, w in zip(ideals, tols, weights, strict=True)], axis=0)
    x = float(grid[int(np.argmin(cost))])
    return x, [w * abs(x - i) / t for i, t, w in zip(ideals, tols, weights, strict=True)]


def parse_feedback(text: str, person: str) -> FeedbackIntent | None:
    low = text.lower()
    for pattern, dim, direction in PATTERNS:
        if re.search(pattern, low):
            strong = re.search(r"\b(very|too|really|so|freezing|boiling)\b", low) is not None
            return FeedbackIntent(
                person=person,
                dimension=dim,
                direction=direction,  # type: ignore[arg-type]
                magnitude=1.0 if strong else 0.5,
                parser="deterministic",
            )
    return None


def setup(engine: Engine) -> None:
    source = register_stub(
        engine,
        AREA,
        MODULE,
        "Comfort and conflict resolution",
        "Per-person ideals from preference summaries, minimax compromise across occupants.",
        "preference summaries plus a linear clothing rule; the trained comfort model replaces it",
    )

    def decide(ev: TickEvent | None = None) -> None:
        if ev is not None and ev.n % 2:
            return
        hour = engine.clock.hour
        decisions: list[ComfortDecision] = []
        with engine.modules.timed(MODULE):
            for room in engine.state.rooms:
                occupants = [
                    p
                    for p in engine.state.people
                    if room_of(engine, p) == room and engine.state.beliefs.get(p) is not None
                ]
                kinds = {o.kind for o in engine.state.outputs_in(room)}
                for dim, (unit, tol) in DIMS.items():
                    if not kinds.intersection(OUTPUT_FOR[dim]):
                        continue
                    prev = engine.state.comfort.get((room, dim))
                    if not occupants:
                        if prev and prev.method == "empty":
                            decisions.append(prev)
                            continue
                        target = {"temperature": 16.0, "light": 0.0, "volume": 0.0}[dim]
                        tid = engine.trace(
                            "decide",
                            MODULE,
                            f"{room}: {dim} setback, room empty",
                            room=room,
                            data={"dimension": dim, "target": target},
                        )
                        decisions.append(
                            ComfortDecision(
                                room=room,
                                dimension=dim,
                                target=target,
                                unit=unit,  # type: ignore[arg-type]
                                method="empty",
                                per_person=[],
                                explanation="Nobody here.",
                                trace_id=tid,
                                source=source,
                            )
                        )
                        continue
                    rows = []
                    ideals, tols, weights = [], [], []
                    for pid in occupants:
                        ideal, shift = ideal_for(engine, pid, dim, hour)
                        ideals.append(ideal)
                        tols.append(tol if dim == "temperature" else tol * 100)
                        weights.append(1.0)
                        rows.append((pid, ideal, shift))
                    target, dis = minimax(ideals, tols, weights)
                    target = round(target, 1)
                    method = "single" if len(occupants) == 1 else "compromise"
                    if (
                        prev
                        and prev.method == method
                        and abs(prev.target - target) < (0.3 if dim == "temperature" else 3)
                    ):
                        decisions.append(prev)
                        continue
                    per = [
                        PersonComfort(
                            person=pid,
                            ideal=round(i, 2),
                            tolerance=t,
                            weight=w,
                            dissatisfaction=round(d, 3),
                            context_shift=s,
                        )
                        for (pid, i, s), t, w, d in zip(rows, tols, weights, dis, strict=True)
                    ]
                    expl = (
                        f"{dim} {target}{unit} for {occupants[0]}"
                        if method == "single"
                        else f"{dim} {target}{unit}: minimises the worst weighted dissatisfaction "
                        f"({max(dis):.2f}) among {', '.join(occupants)}"
                    )
                    causes = [
                        engine.state.trace_refs[f"presence:{p}"]
                        for p in occupants
                        if f"presence:{p}" in engine.state.trace_refs
                    ]
                    tid = engine.trace(
                        "decide",
                        MODULE,
                        f"{room}: {dim} -> {target}{unit} ({method})",
                        room=room,
                        causes=causes,
                        data={"dimension": dim, "target": target, "method": method},
                    )
                    decisions.append(
                        ComfortDecision(
                            room=room,
                            dimension=dim,
                            target=target,
                            unit=unit,  # type: ignore[arg-type]
                            method=method,
                            per_person=per,
                            explanation=expl,
                            trace_id=tid,  # type: ignore[arg-type]
                            source=source,
                        )
                    )
        engine.state.set_comfort(decisions)

    engine.bus.on("tick", decide, priority=PRIORITY_DECIDE)

    r = engine.router("")

    @r.get("/comfort", response_model=ComfortResponse)
    def comfort() -> ComfortResponse:
        return ComfortResponse(decisions=list(engine.state.comfort.values()))

    @r.post("/feedback", response_model=FeedbackResponse)
    def feedback(body: FeedbackRequest) -> FeedbackResponse:
        person = engine.state.people.get(body.person)
        if person is None:
            raise KeyError(f"unknown person: {body.person}")
        intent = parse_feedback(body.text, body.person)
        if intent is None:
            raise ValueError("could not find a temperature, light or volume complaint in the text")
        room = body.room or room_of(engine, body.person) or next(iter(engine.state.rooms), "unknown")
        before = person.prefs.model_copy(deep=True)
        s = before.summary
        step = intent.direction * intent.magnitude
        summary = PreferenceSummary(
            temp_c=round(s.temp_c + (step if intent.dimension == "temperature" else 0), 2),
            light=round(min(1, max(0, s.light + (0.1 * step if intent.dimension == "light" else 0))), 3),
            volume=round(min(1, max(0, s.volume + (0.1 * step if intent.dimension == "volume" else 0))), 3),
        )
        idx = {"temperature": 0, "light": 1, "volume": 2}[intent.dimension]
        latent = list(before.latent)
        if latent:
            latent[idx % len(latent)] = round(latent[idx % len(latent)] + 0.2 * step, 4)
        tid = engine.trace(
            "learn",
            MODULE,
            f"{person.name}: {body.text!r} -> {intent.dimension} "
            f"{'+' if intent.direction > 0 else '-'}{intent.magnitude}",
            person=body.person,
            room=room,
            data={"intent": intent.wire()},
        )
        update = PrefUpdate(
            t=engine.clock.iso(),
            room=room,
            dimension=intent.dimension,
            direction=intent.direction,
            magnitude=intent.magnitude,
            text=body.text,
            before=before.latent,
            after=latent,
            summary_before=s,
            summary_after=summary,
            trace_id=tid,
        )
        after = PreferenceVector(
            latent=latent,
            summary=summary,
            confidence=min(1.0, before.confidence + 0.05),
            updates=[*before.updates[-19:], update],
        )
        engine.state.set_prefs(body.person, after)
        engine.bus.emit("feedback.applied", {"person": body.person, "intent": intent, "traceId": tid})
        decide()
        return FeedbackResponse(intent=intent, room=room, before=before, after=after, trace_id=tid)
