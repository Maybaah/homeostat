import time
from dataclasses import dataclass, field
from typing import Any

from ..models.core import DataSource
from ..models.csi import CsiTruth, CsiWindow
from .mapping import Splice, steady, transition
from .runtime import CsiRuntime

TRANSIENT_S = 6.0
CLIP_S = 4.0
INTEL_PLAY_S = 28
SPLICER = "csi.splicer"


@dataclass
class Link:
    room: str
    transient: Splice | None = None
    until: float = 0.0
    started: float = field(default_factory=time.monotonic)
    key: tuple | None = None
    splice_trace: str | None = None
    last: CsiWindow | None = None
    last_label: tuple[str, bool] | None = None


class CsiService:
    def __init__(self, engine: Any, runtime: CsiRuntime, clock=time.monotonic) -> None:
        self.e = engine
        self.rt = runtime
        self.clock = clock
        self.links: dict[str, Link] = {}
        self.prev: dict[str, tuple[str, str]] = {}
        self.counter = 0

    def link(self, room: str) -> Link:
        if room not in self.links:
            self.links[room] = Link(room=room, started=self.clock())
        return self.links[room]

    def csi_rooms(self) -> list[str]:
        return sorted(
            {i.room for i in self.e.state.inputs.values() if i.kind == "csi" and i.room in self.e.state.rooms}
        )

    def occupant(self, room: str):
        people = sorted((t for t in self.e.state.truth.values() if t.room == room), key=lambda t: t.person)
        return people[0] if people else None

    def on_activity(self, ev: dict) -> None:
        pid, room, posture = ev.get("person"), ev.get("room"), ev.get("posture")
        if not pid or not room:
            return
        old = self.prev.get(pid)
        self.prev[pid] = (room, posture)
        now = self.clock()
        if old is None:
            return
        if old[0] != room:
            lk = self.link(room)
            lk.transient, lk.until, lk.started = steady("walking", "standing"), now + TRANSIENT_S, now
            self.link(old[0]).transient = None
            return
        tr = transition(old[1], posture)
        if tr is not None:
            lk = self.link(room)
            lk.transient, lk.until, lk.started = tr, now + TRANSIENT_S, now

    def current_splice(self, room: str) -> tuple[Splice, Any]:
        lk = self.link(room)
        occ = self.occupant(room)
        if lk.transient is not None and self.clock() < lk.until and occ is not None:
            return lk.transient, occ
        lk.transient = None
        return steady(occ.activity if occ else None, occ.posture if occ else None), occ

    def pick(self, family: str, activity: str, room: str, step: int) -> str:
        ids = self.rt.ids(family, activity)
        if not ids:
            raise KeyError(f"no {family}:{activity} recording in the library")
        if family == "intel":
            return ids[(step // INTEL_PLAY_S + sum(map(ord, room))) % len(ids)]
        return ids[(step // int(CLIP_S)) % len(ids)]

    def window(self, room: str, *, live: bool) -> CsiWindow:
        lk = self.link(room)
        sp, occ = self.current_splice(room)
        step = int(self.clock() - lk.started)
        sid = self.pick(sp.family, sp.activity, room, step)
        psid = self.pick(*sp.presence, room, step) if sp.presence else None
        key = (sid, psid)
        person = occ.person if occ else None
        truth = CsiTruth(activity=occ.activity if occ else "empty", person=person, sample_id=sid)
        if key != lk.key:
            lk.key = key
            s = self.rt.samples[sid]
            src = self.rt.source(s.family, s.recording)
            causes = [c for c in (self.e.state.trace_refs.get(f"twin:{person}") if person else None,) if c]
            lk.splice_trace = self.e.trace(
                "sense",
                SPLICER,
                f"{room}: spliced {src.name} '{s.activity}' recording",
                detail=sp.reason,
                room=room,
                person=person,
                causes=causes,
                data={"sampleId": sid, "recording": s.recording, "presenceSample": psid, "reason": sp.reason},
                source=src,
            )
            lk.last = None
        if live or lk.last is None or self.rt.samples[sid].family == "intel":
            self.counter += 1
            w = self.rt.infer(
                sid,
                room=room,
                link=f"{room}-ap",
                presence_sample=psid,
                step=step,
                t=self.e.clock.iso(),
                truth=truth,
                window_id=f"csi-{self.counter}",
            )
            self.e.modules.record(w.inference.model, w.inference.latency_ms)
            lk.last = w
        else:
            w = lk.last.model_copy(update={"t": self.e.clock.iso(), "truth": truth})
        label = (w.inference.activity.label, w.inference.presence.occupied)
        if label != lk.last_label:
            lk.last_label = label
            inf = w.inference
            tid = self.e.trace(
                "infer",
                inf.model,
                f"{room}: CSI {inf.activity.label} {inf.activity.confidence:.0%}, presence {inf.presence.prob:.0%}",
                room=room,
                person=person,
                causes=[lk.splice_trace] if lk.splice_trace else None,
                latency_ms=inf.latency_ms,
                data={
                    "activity": inf.activity.label,
                    "confidence": inf.activity.confidence,
                    "presenceProb": inf.presence.prob,
                    "bpm": inf.breathing.bpm if inf.breathing else None,
                    "truth": truth.activity,
                    "sampleId": sid,
                },
                source=inf.sources.get("activity") if inf.sources else None,
            )
            self.e.state.trace_refs[f"csi:{room}"] = tid
        return w

    def hint(self, w: CsiWindow) -> dict:
        inf = w.inference
        return {
            "room": w.room,
            "presenceProb": inf.presence.prob,
            "activity": inf.activity.label,
            "confidence": inf.activity.confidence,
            "person": w.truth.person if w.truth else None,
            "windowId": w.id,
            "model": inf.model,
            "t": w.t,
        }

    def focus(self, rooms: list[str]) -> str | None:
        if self.e.focus_room in rooms:
            return self.e.focus_room
        occupied = [r for r in rooms if self.occupant(r) is not None]
        return (occupied or rooms or [None])[0]

    def step(self) -> CsiWindow | None:
        rooms = self.csi_rooms()
        focus = self.focus(rooms)
        published = None
        for room in rooms:
            w = self.window(room, live=room == focus)
            self.e.bus.emit("csi.hint", self.hint(w))
            if room == focus:
                published = w
        return published

    def resolve(self, activity: str) -> tuple[str, str]:
        if ":" in activity:
            fam, act = activity.split(":", 1)
            if self.rt.ids(fam, act):
                return fam, act
        for fam in ("ntufi", "uthar", "wallhack", "intel", "mmfi"):
            if self.rt.ids(fam, activity):
                return fam, activity
        raise KeyError(f"unknown activity {activity}; known: {self.rt.activities()}")

    def infer_request(self, sample_id: str | None, room: str | None, activity: str | None) -> CsiWindow:
        room = room or self.focus(self.csi_rooms()) or "lab"
        self.counter += 1
        if sample_id is None and activity is None:
            return self.window(room, live=True)
        if sample_id is None:
            fam, act = self.resolve(activity)
            sample_id = self.pick(fam, act, room, self.counter * int(CLIP_S))
        if sample_id not in self.rt.samples:
            raise KeyError(f"unknown sample {sample_id}")
        fam = self.rt.samples[sample_id].family
        psid = self.rt.ids("wallhack", "walking")[0] if fam in ("ntufi", "uthar") else None
        w = self.rt.infer(
            sample_id, room=room, presence_sample=psid, t=self.e.clock.iso(), window_id=f"csi-req-{self.counter}"
        )
        self.e.modules.record(w.inference.model, w.inference.latency_ms)
        return w

    @staticmethod
    def splicer_source() -> DataSource:
        return DataSource(
            kind="dataset",
            name="CSI sample library",
            note=(
                "real held-out recordings from NTU-Fi HAR, UT-HAR, Wallhack1.8k and the Intel respiratory "
                "dataset, chosen by the twin's activity"
            ),
        )
