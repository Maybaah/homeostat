from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..core import TickEvent
from ..models.comfort import Clothing
from ..models.core import DataSource
from ..models.twin import PersonTruth, TwinAppliance
from .house import APPLIANCE_SOUND_END, APPLIANCES, AWAY, FIXTURES
from .people import default_clothing, make_people
from .schedule import DayPlan, Interval, Segment, SoundAt, build_day

if TYPE_CHECKING:
    from ..core import Engine

MODULE = "twin.sim"
SOURCE = DataSource(
    kind="synthetic",
    name="Homeostat activity-chain simulator",
    note="LoadProfileGenerator-style seeded weekday; LPG itself was not run (see docs/decisions/foundation.md)",
)
WINDOW = {"living": 1.0, "kitchen": 0.8, "bedroom": 0.9, "study": 0.7, "hall": 0.3, "landing": 0.3, "bathroom": 0.5}
NOISE = {
    "kettle": 22,
    "washing_machine": 15,
    "dishwasher": 12,
    "hairdryer": 25,
    "tv": 20,
    "console": 8,
    "hob": 6,
    "microwave": 10,
    "shower": 18,
    "toaster": 5,
}
DEFAULT_DURATION = {"kettle": 3, "toaster": 3, "microwave": 3, "shower": 10, "hairdryer": 5}


@dataclass
class Override:
    room: str
    activity: str
    posture: str
    until: float


class Twin:
    """Ground truth of the house: who is where doing what, which appliances and taps run, room physics."""

    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.seed = engine.clock.seed
        self.plan: DayPlan = build_day(self.seed)
        self.overrides: dict[str, Override] = {}
        self.manual: list[Interval] = []
        self.manual_sounds: list[SoundAt] = []
        self.suppressed: list[Interval] = []
        self.prev_minute: float | None = None
        self.prev_active: dict[tuple[str, str, str], Interval] = {}
        self.prev_truth: dict[str, tuple[str, str, str]] = {}
        self.scenario: str | None = None
        self.temps: dict[str, float] = {}
        self.humidity: dict[str, float] = {}

    def minute(self) -> float:
        return self.e.clock.minute_of_day

    def people(self) -> list[str]:
        return sorted(self.e.state.people)

    def reset(self, seed: int | None = None) -> None:
        if seed is not None and seed != self.seed:
            self.seed = seed
            self.e.clock.seed = seed
            self.plan = build_day(seed)
        self.overrides.clear()
        self.manual.clear()
        self.manual_sounds.clear()
        self.suppressed.clear()
        for pid in self.people():
            clothing = default_clothing(pid)
            if self.e.state.people[pid].clothing != clothing:
                self.e.state.set_clothing(pid, clothing)
        self.scenario = None
        self.e.clock.scenario = None
        self.e.bus.emit("twin.reset", {"seed": self.seed})

    def default_people(self):
        return make_people(self.seed)

    def segment(self, person: str, minute: float) -> tuple[str, str, str, float]:
        o = self.overrides.get(person)
        if o is not None:
            return o.room, o.activity, o.posture, minute
        seg: Segment | None = self.plan.segment_at(person, minute)
        if seg is None:
            sleeps = self.e.state.people[person].sleeps_in if person in self.e.state.people else None
            return sleeps or next(iter(self.e.state.rooms), AWAY), "idle", "standing", minute
        room = seg.room if seg.room == AWAY or seg.room in self.e.state.rooms else self._fallback_room(person)
        return room, seg.activity, seg.posture, seg.start

    def _fallback_room(self, person: str) -> str:
        p = self.e.state.people.get(person)
        if p and p.sleeps_in in self.e.state.rooms:
            return p.sleeps_in
        return next(iter(sorted(self.e.state.rooms)), AWAY)

    def next_room(self, person: str) -> tuple[str, float] | None:
        if person in self.overrides:
            return None
        now = self.minute()
        seg = self.plan.next_room_change(person, now)
        if seg is None or seg.start - now > 30:
            return None
        return seg.room, (seg.start - now) * 60

    def active_intervals(self, minute: float) -> list[Interval]:
        out = [i for i in self.plan.active(minute) if not self._is_suppressed(i, minute)]
        out += [i for i in self.manual if i.start <= minute < i.end]
        return out

    def _is_suppressed(self, interval: Interval, minute: float) -> bool:
        return any(
            s.id == interval.id and s.kind == interval.kind and s.start <= minute < s.end for s in self.suppressed
        )

    def appliances(self) -> list[TwinAppliance]:
        on = {i.id for i in self.prev_active.values() if i.kind == "appliance"}
        return [
            TwinAppliance(id=a.id, label=a.label, room=a.room, nominal_w=a.nominal_w, on=a.id in on)
            for a in APPLIANCES.values()
        ]

    def truth(self) -> list[PersonTruth]:
        return [self.e.state.truth[p] for p in self.people() if p in self.e.state.truth]

    # ---------------------------------------------------------------------------------------------------
    def on_tick(self, ev: TickEvent) -> None:
        if self.e.clock.mode != "twin":
            return
        with self.e.modules.timed(MODULE):
            now = self.minute()
            prev = self.prev_minute
            jumped = prev is None or abs((now - prev) - ev.sim_dt / 60) > 0.05
            self.overrides = {k: v for k, v in self.overrides.items() if v.until > now}
            self.manual = [i for i in self.manual if i.start <= now < i.end or (not jumped and i.end > now)]
            self.suppressed = [s for s in self.suppressed if s.end > now]
            self.sync_people()
            if not jumped and prev is not None and now > prev:
                for s in [*self.plan.sounds, *self.manual_sounds]:
                    if prev < s.minute <= now and (s.room == AWAY or s.room in self.e.state.rooms):
                        self.emit_sound(s.sound, s.room, s.person)
                for i in self.plan.intervals:
                    if prev < i.start and i.end <= now and not self._is_suppressed(i, i.start):
                        self.emit_interval(i, True)
                        self.emit_interval(i, False)
            self.manual_sounds = [s for s in self.manual_sounds if s.minute > now] if not jumped else []
            self.sync_intervals(now)
            self.physics(now, ev.sim_dt)
            self.prev_minute = now

    def resync(self) -> None:
        now = self.minute()
        self.sync_people()
        self.sync_intervals(now)
        self.physics(now, 0.0)
        self.prev_minute = now

    def sync_people(self, emit: bool = True) -> None:
        now = self.minute()
        for pid in self.people():
            room, activity, posture, since = self.segment(pid, now)
            key = (room, activity, posture)
            old = self.prev_truth.get(pid)
            if old == key and pid in self.e.state.truth:
                continue
            person = self.e.state.people[pid]
            since_iso = self._iso(since)
            self.e.state.set_truth(
                PersonTruth(
                    person=pid,
                    room=room,
                    activity=activity,
                    posture=posture,  # type: ignore[arg-type]
                    clothing=person.clothing,
                    since=since_iso,
                )
            )
            self.prev_truth[pid] = key
            if not emit:
                continue
            if old is None or old[0] != room:
                tid = self.e.trace(
                    "sense",
                    MODULE,
                    f"{person.name} -> {room} ({activity})",
                    person=pid,
                    room=room,
                    source=SOURCE,
                    data={"from": old[0] if old else None, "to": room, "truth": True},
                )
                self.e.state.trace_refs[f"twin:{pid}"] = tid
                self.e.bus.emit(
                    "twin.person_moved",
                    {
                        "person": pid,
                        "from": old[0] if old else None,
                        "to": room,
                        "activity": activity,
                        "t": self.e.clock.iso(),
                        "trace_id": tid,
                    },
                )
            self.e.bus.emit(
                "twin.activity",
                {"person": pid, "room": room, "activity": activity, "posture": posture, "t": self.e.clock.iso()},
            )

    def sync_intervals(self, now: float) -> None:
        active = {(i.kind, i.id, i.room): i for i in self.active_intervals(now)}
        for key, i in list(self.prev_active.items()):
            if key not in active:
                self.emit_interval(i, False)
        for key, i in active.items():
            if key not in self.prev_active:
                self.emit_interval(i, True)
        self.prev_active = active

    def emit_interval(self, i: Interval, on: bool) -> str:
        t = self.e.clock.iso()
        if i.kind == "appliance":
            spec = APPLIANCES.get(i.id)
            label = spec.label if spec else i.id
            nominal = spec.nominal_w if spec else 500.0
            tid = self.e.trace(
                "sense",
                MODULE,
                f"{label} {'on' if on else 'off'} in {i.room}",
                room=i.room,
                person=i.person,
                source=SOURCE,
                data={"appliance": i.id, "on": on, "nominalW": nominal},
            )
            self.e.state.trace_refs[f"twin.appliance:{i.id}"] = tid
            self.e.bus.emit(
                "twin.appliance",
                {
                    "appliance": i.id,
                    "label": label,
                    "room": i.room,
                    "on": on,
                    "nominal_w": nominal,
                    "person": i.person,
                    "t": t,
                    "trace_id": tid,
                },
            )
            return tid
        spec_f = FIXTURES.get(i.id)
        lpm = spec_f.lpm if spec_f else 6.0
        if i.id == "leak":
            lpm = 2.5
        tid = self.e.trace(
            "sense",
            MODULE,
            f"water {i.id} {'on' if on else 'off'} in {i.room}",
            room=i.room,
            person=i.person,
            source=SOURCE,
            data={"fixture": i.id, "on": on, "lpm": lpm},
        )
        self.e.bus.emit(
            "twin.water",
            {"room": i.room, "fixture": i.id, "on": on, "lpm": lpm, "person": i.person, "t": t, "trace_id": tid},
        )
        return tid

    def emit_sound(self, sound: str, room: str, person: str | None = None) -> str:
        tid = self.e.trace(
            "sense", MODULE, f"sound: {sound} in {room}", room=room, person=person, source=SOURCE, data={"sound": sound}
        )
        self.e.state.trace_refs[f"twin.sound:{room}"] = tid
        self.e.bus.emit(
            "twin.sound", {"sound": sound, "room": room, "person": person, "t": self.e.clock.iso(), "trace_id": tid}
        )
        return tid

    def physics(self, now: float, sim_dt: float) -> None:
        h = now / 60
        dt_h = max(0.0, sim_dt) / 3600
        outdoor = 6.5 + 3.5 * math.sin((h - 9) / 24 * 2 * math.pi)
        daylight = max(0.0, math.sin(math.pi * (h - 7.5) / (16.25 - 7.5))) if 7.5 < h < 16.25 else 0.0
        occupants: dict[str, int] = {}
        for t in self.e.state.truth.values():
            occupants[t.room] = occupants.get(t.room, 0) + 1
        power: dict[str, float] = {}
        noise: dict[str, float] = {}
        water: dict[str, float] = {}
        for i in self.prev_active.values():
            if i.kind == "appliance":
                spec = APPLIANCES.get(i.id)
                power[i.room] = power.get(i.room, 0.0) + (spec.nominal_w if spec else 500.0)
                noise[i.room] = max(noise.get(i.room, 0.0), NOISE.get(i.id, 0))
            else:
                spec_f = FIXTURES.get(i.id)
                water[i.room] = water.get(i.room, 0.0) + (spec_f.lpm if spec_f else 2.5)
        for room in self.e.state.rooms:
            lights = [o for o in self.e.state.outputs_in(room) if o.kind == "light" and o.on]
            heaters = [o for o in self.e.state.outputs_in(room) if o.kind == "heating" and o.on]
            light_lux = sum(350 * (o.level if o.level is not None else 1.0) for o in lights)
            power[room] = power.get(room, 0.0) + sum(9 * (o.level if o.level is not None else 1.0) for o in lights)
            temp = self.temps.get(room, 17.5)
            occ = occupants.get(room, 0)
            if dt_h > 0:
                temp += (outdoor - temp) * (1 - math.exp(-dt_h / 9.0))
                if heaters:
                    target = max((o.target or 21.0) for o in heaters)
                    temp += (target + 0.3 - temp) * (1 - math.exp(-dt_h / 0.6))
                temp += dt_h * (0.25 * occ + power.get(room, 0) / 4000)
            self.temps[room] = temp
            hum = self.humidity.get(room, 55.0)
            hum_target = (
                55.0 + (30 if room in water and room == "bathroom" else 0) + (8 if power.get(room, 0) > 1500 else 0)
            )
            if dt_h > 0:
                hum += (hum_target - hum) * (1 - math.exp(-dt_h / 0.4))
            self.humidity[room] = hum
            self.e.state.set_dynamics(
                room,
                temp_c=round(temp, 2),
                humidity=round(hum, 1),
                lux=round(daylight * 320 * WINDOW.get(room, 0.5) + light_lux, 1),
                noise_db=round(30 + 8 * occ + noise.get(room, 0), 1),
                power_w=round(power.get(room, 0.0), 1),
                occupancy=occ,
            )
            self.update_inputs(room, occ, water.get(room, 0.0))

    def update_inputs(self, room: str, occ: int, lpm: float) -> None:
        d = self.e.state.dynamics[room]
        carriers = sum(
            1
            for t in self.e.state.truth.values()
            if t.room == room and self.e.state.people.get(t.person) and self.e.state.people[t.person].carries
        )
        moving = any(t.room == room and t.posture != "lying" for t in self.e.state.truth.values())
        values = {
            "temperature": d.temp_c,
            "humidity": d.humidity,
            "illuminance": d.lux,
            "power": d.power_w,
            "motion": moving,
            "thermal": occ,
            "water": round(lpm, 1),
            "ble": carriers,
        }
        for i in self.e.state.inputs_in(room):
            if i.kind in values and i.source.kind == "synthetic":
                self.e.state.set_input_value(i.id, values[i.kind])

    def _iso(self, minute: float) -> str:
        from datetime import timedelta

        return (self.e.clock.day_start() + timedelta(minutes=max(0.0, minute))).isoformat(timespec="seconds")

    # actions ---------------------------------------------------------------------------------------------
    def move(self, person: str, room: str, minutes: float = 45) -> PersonTruth:
        if person not in self.e.state.people:
            raise KeyError(f"unknown person: {person}")
        if room != AWAY and room not in self.e.state.rooms:
            raise KeyError(f"unknown room: {room}")
        posture = "standing"
        self.overrides[person] = Override(room, "placed by user", posture, self.minute() + minutes)
        self.sync_people()
        return self.e.state.truth[person]

    def set_activity(self, person: str, room: str, activity: str, posture: str, minutes: float) -> None:
        self.overrides[person] = Override(room, activity, posture, self.minute() + minutes)

    def trigger(
        self,
        kind: str,
        *,
        room: str | None = None,
        person: str | None = None,
        appliance: str | None = None,
        sound: str | None = None,
        on: bool | None = None,
        duration_s: float | None = None,
    ) -> str:
        now = self.minute()
        on = True if on is None else on
        if kind == "appliance":
            if not appliance:
                raise ValueError("appliance is required")
            spec = APPLIANCES.get(appliance)
            where = room or (spec.room if spec else None)
            if where is None:
                raise ValueError(f"unknown appliance {appliance}; give a room")
            if on:
                dur = (duration_s / 60) if duration_s else DEFAULT_DURATION.get(appliance, 30)
                interval = Interval("appliance", appliance, where, now, now + dur, person)
                self.manual.append(interval)
                if appliance in APPLIANCE_SOUND_END:
                    self.manual_sounds.append(SoundAt(now + dur - 0.1, APPLIANCE_SOUND_END[appliance], where, person))
            else:
                self.manual = [i for i in self.manual if i.id != appliance]
                self.suppressed += [i for i in self.plan.active(now) if i.id == appliance]
            before = set(self.prev_active)
            self.sync_intervals(now)
            key = ("appliance", appliance, where)
            if (key in self.prev_active) != (key in before):
                return self.e.state.trace_refs.get(f"twin.appliance:{appliance}", "")
            return self.e.trace(
                "sense", MODULE, f"{appliance} already {'on' if on else 'off'}", room=where, source=SOURCE
            )
        if kind == "water":
            where = room or "kitchen"
            if on:
                dur = (duration_s / 60) if duration_s else 20
                self.manual.append(
                    Interval("water", "leak" if sound != "tap" else "kitchen_tap", where, now, now + dur, person)
                )
            else:
                self.manual = [i for i in self.manual if not (i.kind == "water" and i.room == where)]
            self.sync_intervals(now)
            return (
                self.emit_sound("running_water", where, person)
                if on
                else self.e.trace("sense", MODULE, f"water off in {where}", room=where, source=SOURCE)
            )
        if kind == "sound":
            if not sound:
                raise ValueError("sound is required")
            where = room or self._room_of(person) or "kitchen"
            return self.emit_sound(sound, where, person)
        if kind == "fall":
            who = person or next(
                (p for p in self.people() if self.e.state.truth.get(p) and self.e.state.truth[p].room != AWAY), None
            )
            if who is None:
                raise ValueError("nobody is home to fall")
            where = room or self._room_of(who) or "hall"
            self.overrides[who] = Override(where, "fallen", "fallen", now + 60)
            self.sync_people()
            return self.emit_sound("impact", where, who)
        raise ValueError(f"unknown trigger kind {kind}")

    def _room_of(self, person: str | None) -> str | None:
        if person and person in self.e.state.truth:
            room = self.e.state.truth[person].room
            return None if room == AWAY else room
        return None

    def set_clothing(self, person: str, clothing: Clothing) -> None:
        self.e.state.set_clothing(person, clothing)
