from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..models.audio import AudioEvent
from ..models.core import DataSource
from ..models.home import RoomOutput
from .skills import SkillsLadder, unlocked

if TYPE_CHECKING:
    from ..core import Engine, TickEvent

MODULE = "home.automation"
SOURCE = DataSource(
    kind="synthetic", name="rule engine", note="declarative skills + comfort decisions, no learned policy"
)
ALERT_MINUTES = 15
QUIET_START, QUIET_END = 22.0, 7.0


class Automation:
    """Sets outputs from presence beliefs, comfort decisions and the room's unlocked skills; traces every actuation."""

    def __init__(self, engine: Engine, ladder: SkillsLadder) -> None:
        self.e = engine
        self.ladder = ladder
        self.last_occupants: dict[str, list[str]] = {}
        self.alerts: dict[str, tuple[float, AudioEvent, str]] = {}
        self.active: dict[str, set[str]] = {}

    def on_audio(self, event: AudioEvent) -> None:
        if event.home_event and event.home_event.severity == "alert":
            tid = next(
                (
                    t.id
                    for t in reversed(self.e.traces.recent(20))
                    if t.data and t.data.get("label") == event.label and t.room == event.room
                ),
                "",
            )
            self.alerts[event.room] = (self.e.clock.minute_of_day, event, tid)

    def asleep(self, person: str, room: str, hour: float) -> bool:
        b = self.e.state.beliefs.get(person)
        if b is not None and b.activity is not None:
            return "sleep" in b.activity.label
        p = self.e.state.people.get(person)
        return p is not None and p.sleeps_in == room and (hour >= 23.25 or hour < 6.5)

    def heading_here(self, room: str) -> list[tuple[str, float]]:
        out = []
        for b in self.e.state.beliefs.values():
            if b.heading_to and b.heading_to.room == room and b.heading_to.eta_s <= 120 and b.room != room:
                out.append((b.person, b.heading_to.eta_s))
        return out

    def on_tick(self, ev: TickEvent) -> None:
        if ev.n % 2:
            return
        with self.e.modules.timed(MODULE):
            intel = []
            for room in sorted(self.e.state.rooms):
                skills = unlocked(self.e, room)
                active = self.decide_room(room, skills)
                self.active[room] = active
                if any(i.method for i in self.e.state.inputs_in(room)):
                    self.ladder.observe(room, 1 + len(self.e.state.occupants(room)))
                intel.append(self.ladder.evaluate(room, active))
            self.e.state.set_intelligence(intel)

    def decide_room(self, room: str, skills: set[str]) -> set[str]:
        st = self.e.state
        occupants = st.occupants(room)
        hour = self.e.clock.hour
        prev = self.last_occupants.get(room, [])
        presence_causes = [
            st.trace_refs[f"presence:{p}"]
            for p in sorted(set(occupants) | set(prev))
            if f"presence:{p}" in st.trace_refs
        ]
        self.last_occupants[room] = occupants
        heading = self.heading_here(room) if "pre_condition" in skills else []
        heading_causes = [st.trace_refs[f"presence:{p}"] for p, _ in heading if f"presence:{p}" in st.trace_refs]
        asleep = bool(occupants) and all(self.asleep(p, room, hour) for p in occupants)
        dyn = st.dynamics.get(room)
        active: set[str] = set()
        comfort = {d: st.comfort.get((room, d)) for d in ("temperature", "light", "volume")}

        for out in st.outputs_in(room):
            if out.mode == "manual":
                continue
            want: dict[str, Any] = {}
            causes = list(presence_causes)
            why = ""
            if out.kind == "light":
                if "lights_follow" not in skills:
                    want, why = {"on": False, "level": 0.0}, "no presence sensing for this light"
                    if not out.on:
                        continue
                elif occupants and not asleep:
                    level = 0.8
                    c = comfort["light"]
                    if "personal_prefs" in skills and c is not None and c.method != "empty":
                        level = max(0.05, min(1.0, c.target / 100))
                        causes.append(c.trace_id)
                        active.add("personal_prefs")
                        if c.method == "compromise" and "fair_compromise" in skills:
                            active.add("fair_compromise")
                    if "daylight_dimming" in skills and dyn is not None:
                        natural = max(0.0, dyn.lux - (350 * (out.level or 0) if out.on else 0))
                        if natural > 60:
                            active.add("daylight_dimming")
                        level = level * max(0.0, 1 - natural / 300)
                    on = level >= 0.05
                    want = {"on": on, "level": round(level if on else 0.0, 2)}
                    why = f"{', '.join(occupants)} here" + (", daylight" if "daylight_dimming" in active else "")
                    active.add("lights_follow")
                elif heading:
                    want = {"on": True, "level": 0.5}
                    causes = heading_causes
                    why = f"{heading[0][0]} heading here (eta {heading[0][1]:.0f}s)"
                    active.update({"pre_condition", "lights_follow"})
                else:
                    want = {"on": False, "level": 0.0}
                    why = "asleep" if asleep else "room empty"
            elif out.kind == "heating":
                c = comfort["temperature"]
                plan = self.plan_setpoint(room)
                tracked = "heat_occupied" in skills
                if plan is not None and not (tracked and occupants):
                    want = {"on": plan["on"], "target": plan["target"]}
                    causes = [plan["traceId"]]
                    why = f"applied energy plan: {'heat' if plan['on'] else 'coast'} towards {plan['target']:.1f}°C"
                    if tracked and heading:
                        pre = c.target if ("personal_prefs" in skills and c is not None and c.method != "empty") else 20
                        if pre > plan["target"]:
                            want = {"on": True, "target": round(pre, 1)}
                            causes += heading_causes
                            why = f"{heading[0][0]} heading here: pre-heat to {pre:.1f}°C over the plan"
                            active.add("pre_condition")
                    if tracked:
                        active.add("heat_occupied")
                elif tracked:
                    if occupants or heading:
                        target = 20.0
                        if "personal_prefs" in skills and c is not None and c.method != "empty":
                            target = c.target
                            causes.append(c.trace_id)
                            active.add("personal_prefs")
                            if c.method == "compromise" and "fair_compromise" in skills:
                                active.add("fair_compromise")
                        if not occupants:
                            causes = heading_causes
                            active.add("pre_condition")
                        want = {"on": True, "target": round(target, 1)}
                        why = f"{', '.join(occupants) or heading[0][0] + ' heading here'}: heat to {target:.1f}°C"
                        active.add("heat_occupied")
                    else:
                        want = {"on": False, "target": 16.0}
                        why = "room empty: set back to 16°C"
                        active.add("heat_occupied")
                else:
                    scheduled = 6.5 <= hour < 8.5 or 17 <= hour < 22.5
                    want = {"on": scheduled, "target": 20.0}
                    why = "plain timer (no presence + temperature sensor)"
                    causes = []
            elif out.kind in ("speaker", "tv"):
                if "volume_follows" not in skills:
                    continue
                c = comfort["volume"]
                level = 0.5
                if c is not None and c.method != "empty":
                    level = c.target / 100
                    causes.append(c.trace_id)
                quiet = hour >= QUIET_START or hour < QUIET_END
                if quiet:
                    level = min(level, 0.3)
                want = {"level": round(level, 2)}
                if out.kind == "speaker":
                    want["on"] = bool(occupants) and not asleep
                why = ("quiet hours cap" if quiet else "volume for listeners") if occupants else "nobody listening"
                active.add("volume_follows")
            elif out.kind == "alert":
                alert = self.alerts.get(room)
                if "leak_fall" in skills:
                    active.add("leak_fall")
                if alert and "leak_fall" in skills and 0 <= self.e.clock.minute_of_day - alert[0] < ALERT_MINUTES:
                    msg = alert[1].home_event.message if alert[1].home_event else alert[1].label
                    want = {"on": True, "label": f"ALERT: {msg}"}
                    causes = [alert[2]] if alert[2] else []
                    why = msg
                else:
                    want = {"on": False}
                    why = "all clear"
            elif out.kind == "blind":
                dark = hour < 7.5 or hour >= 16.25
                want = {"on": not (dark or asleep), "level": 0.0 if (dark or asleep) else 1.0}
                why = "dark or asleep: closed" if (dark or asleep) else "daytime: open"
                causes = []
            elif out.kind == "fan":
                humid = dyn is not None and dyn.humidity > 70
                want = {"on": humid}
                why = f"humidity {dyn.humidity:.0f}%" if dyn else "no humidity"
                causes = []
            else:
                continue
            self.apply(out, want, why, [c for c in causes if c])
        for skill in ("appliance_activity", "csi_activity"):
            if skill in skills and (occupants or (dyn is not None and dyn.power_w > 200)):
                active.add(skill)
        if "leak_fall" in skills:
            active.add("leak_fall")
        return active

    def plan_setpoint(self, room: str) -> dict | None:
        energy = self.e.service("energy")
        fn = getattr(energy, "heating_setpoint", None)
        if fn is None:
            return None
        try:
            sp = fn(room)
        except Exception:
            return None
        return sp if sp and sp.get("traceId") else None

    def apply(self, out: RoomOutput, want: dict[str, Any], why: str, causes: list[str]) -> str | None:
        changes = {k: v for k, v in want.items() if getattr(out, k) != v}
        if "level" in changes and "on" not in changes and abs((out.level or 0) - want["level"]) < 0.06:
            changes.pop("level")
        if "target" in changes and "on" not in changes and abs((out.target or 0) - want["target"]) < 0.25:
            changes.pop("target")
        if not changes:
            return None
        state = "on" if want.get("on", out.on) else "off"
        detail = ", ".join(f"{k}={v}" for k, v in changes.items())
        tid = self.e.trace(
            "act",
            MODULE,
            f"{out.label} {state}: {why}",
            room=out.room,
            causes=causes or None,
            detail=detail,
            source=SOURCE,
            data={"output": out.id, **changes},
        )
        self.e.state.set_output(out.id, reason_trace_id=tid, **changes)
        return tid
