from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Literal

import numpy as np

from ..core import PRIORITY_FUSE, Engine, TickEvent
from ..models.base import Model
from ..models.core import DataSource, ModelCard, ModuleInfo
from ..models.presence import (
    SENSING_METHODS,
    ActivityBelief,
    BeliefsResponse,
    HeadingTo,
    MethodPosterior,
    MethodsResponse,
    PresenceBelief,
)
from .fusion import FusionBank, RoomCommitter
from .graph import AWAY, RoomGraph, graph_from_state
from .heading import HabitModel, predict_heading
from .hints import CsiHint, appliance_implies_person, sound_implies_person
from .pipeline import CSI_STALE_S, EvidenceBuilder, Observation
from .sim import SYNTHETIC_NOTE, Device, PresenceSim, Readings, TruthPerson
from .tables import EvidenceTables

AREA = "presence"
MODULE = "presence.fusion"
SIM_MODULE = "presence.sensors"
ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "presence"
INPUT_METHOD = {
    "ble": "ble",
    "thermal": "thermal",
    "motion": "motion",
    "csi": "csi",
    "power": "nilm",
    "microphone": "audio",
}
MAX_SUBSTEPS = 12
DISAGREE_COOLDOWN_S = 900.0
HEADING_COOLDOWN_S = 30.0

SIM_SOURCE = DataSource(kind="synthetic", name="presence sensor simulator", note=SYNTHETIC_NOTE)
TWIN_FUSION_SOURCE = DataSource(
    kind="synthetic",
    name="HMM presence fusion on simulated readings",
    note="The fusion algorithm is real and identical in hardware mode; in twin mode its BLE, thermal, PIR and "
    "(where no CSI model output is available) CSI inputs are simulated from twin truth.",
)
LIVE_FUSION_SOURCE = DataSource(kind="live-hardware", name="HMM presence fusion on device ingest")


class PatchPresenceMethods(Model):
    methods: dict[str, bool]
    room: str | None = None


class CalibrateRequest(Model):
    action: Literal["start", "stop", "status"]
    room: str | None = None


def _load_card() -> dict[str, Any] | None:
    path = ARTIFACTS / "card.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


class PresenceService:
    def __init__(self, engine: Engine):
        self.e = engine
        self.tables = EvidenceTables.load(ARTIFACTS / "tables.json")
        self.card = _load_card()
        self.room_off: dict[str, set[str]] = {m: set() for m in SENSING_METHODS}
        self.graph: RoomGraph | None = None
        self.habits: HabitModel | None = None
        self.builder: EvidenceBuilder | None = None
        self.sim: PresenceSim | None = None
        self.bank: FusionBank | None = None
        self.configs: list[tuple[str, dict[str, float]]] = []
        self.people: list[str] = []
        self.devices: list[Device] = []
        self.installed: dict[str, set[str]] = {}
        self.active: dict[str, set[str]] = {}
        self.committer = RoomCommitter()
        self.prev_room: dict[str, str | None] = {}
        self.t: float | None = None
        self.pending_events: list[dict] = []
        self.pending_hw = Readings(t=0.0)
        self.real_csi: dict[str, CsiHint] = {}
        self.hint_traces: dict[str, list[tuple[float, str]]] = {}
        self.last_disagree: dict[str, tuple[str, float]] = {}
        self.last_heading: dict[str, tuple[str, float]] = {}
        self.obs = Observation()
        self.signature: tuple | None = None
        self.calibration: dict[str, Any] = {"active": False, "room": None, "samples": 0, "fitted": False}
        self.nilm_real = False

    @property
    def mode(self) -> str:
        return self.e.clock.mode

    def now_s(self) -> float:
        return self.t if self.t is not None else self.e.clock.now().timestamp()

    def _installed(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for i in self.e.state.inputs.values():
            out.setdefault(i.kind, set()).add(i.room)
        return out

    def _method_rooms(self, installed: dict[str, set[str]]) -> dict[str, set[str]]:
        out = {m: set() for m in SENSING_METHODS}
        for i in self.e.state.inputs.values():
            m = i.method or INPUT_METHOD.get(i.kind)
            if m in out:
                out[m].add(i.room)
        return out

    def rebuild(self, force: bool = False) -> None:
        st = self.e.state
        rooms = sorted(st.rooms.values(), key=lambda r: r.id)
        edges = sorted(st.edges.values(), key=lambda e: e.id)
        installed = self._installed()
        method_rooms = self._method_rooms(installed)
        active = {m: {r for r in rs if r not in self.room_off.get(m, set())} for m, rs in method_rooms.items()}
        people = sorted(st.people)
        devices = [
            Device(f"{p.id}-{k}", p.id, k) for p in sorted(st.people.values(), key=lambda p: p.id) for k in p.carries
        ]
        enabled = {m: bool(st.methods.get(m, True)) for m in SENSING_METHODS}
        sig = (
            tuple((r.id, r.kind, r.floor, r.plan.x, r.plan.y, r.plan.w, r.plan.h) for r in rooms),
            tuple((e.a, e.b, e.via) for e in edges),
            tuple((m, tuple(sorted(active[m]))) for m in SENSING_METHODS),
            tuple(people),
            tuple((d.id) for d in devices),
            tuple(sorted(enabled.items())),
            self.mode,
        )
        if sig == self.signature and not force:
            return
        old_graph, old_bank, old_configs = self.graph, self.bank, self.configs
        self.signature = sig
        self.people, self.devices, self.installed, self.active = people, devices, installed, active
        if not rooms:
            self.graph = None
            self.bank = None
            return
        self.graph = graph_from_state([r.model_dump() for r in rooms], [e.model_dump() for e in edges])
        if self.habits is None:
            self.habits = HabitModel(self.graph)
            if self.mode == "twin" and (ARTIFACTS / "habits.json").exists():
                try:
                    self.habits.load_json(json.loads((ARTIFACTS / "habits.json").read_text()))
                except (OSError, json.JSONDecodeError, KeyError, ValueError):
                    pass
        self.habits.set_graph(self.graph)
        if self.builder is None or old_graph is None or old_graph.states != self.graph.states:
            self.builder = EvidenceBuilder(self.graph, people, devices, active, self.tables)
        else:
            self.builder.people, self.builder.devices = people, devices
            self.builder.set_active(active)
        if self.mode == "twin":
            sim_install = {k: set(v) for k, v in installed.items()}
            self.sim = PresenceSim(self.graph, devices, sim_install, seed=self.e.clock.seed)
        else:
            self.sim = None
        has = {m: bool(active[m]) for m in SENSING_METHODS}
        hybrid = {m: self.tables.weights.get(m, 0.5) for m in SENSING_METHODS if has[m] and enabled[m]}
        configs = [("hybrid", hybrid)] + [
            (m, {m: self.tables.single_weights.get(m, 0.5)}) for m in SENSING_METHODS if has[m]
        ]
        self.configs = configs
        self.bank = FusionBank(self.graph, people, [c for _, c in configs])
        if old_bank is not None and old_graph is not None:
            old_names = [n for n, _ in old_configs]
            for ci, (name, _) in enumerate(configs):
                oi = old_names.index(name) if name in old_names else 0
                for pi, p in enumerate(people):
                    if p not in old_bank.people:
                        continue
                    opi = old_bank.people.index(p)
                    for si, s in enumerate(self.graph.states):
                        if s in old_graph.index:
                            self.bank.B[ci, pi, si] = old_bank.B[oi, opi, old_graph.index[s]] + 1e-4
            self.bank.B /= self.bank.B.sum(axis=-1, keepdims=True)

    def any_active(self) -> bool:
        return any(self.active.get(m) for m in SENSING_METHODS)

    # bus handlers ----------------------------------------------------------------------------------------
    def on_twin_appliance(self, ev: dict) -> None:
        self.pending_events.append(
            {"kind": "appliance", "appliance": ev.get("appliance"), "room": ev.get("room"), "on": ev.get("on", True)}
        )
        if not self.nilm_real and ev.get("on") and appliance_implies_person(str(ev.get("appliance", ""))):
            self._hint("nilm", ev.get("room"), str(ev.get("appliance")), ev.get("trace_id"))

    def on_nilm(self, ev: dict) -> None:
        self.nilm_real = True
        if ev.get("on") and appliance_implies_person(str(ev.get("appliance", ""))):
            self._hint("nilm", ev.get("room"), str(ev.get("appliance")), ev.get("trace_id"))

    def on_audio(self, ev: Any) -> None:
        room = getattr(ev, "room", None) if not isinstance(ev, dict) else ev.get("room")
        label = getattr(ev, "label", "") if not isinstance(ev, dict) else ev.get("label", "")
        he = getattr(ev, "home_event", None) if not isinstance(ev, dict) else ev.get("homeEvent")
        kind = (he.kind if hasattr(he, "kind") else (he or {}).get("kind")) if he else None
        if room and sound_implies_person(str(label), kind):
            self._hint("audio", room, str(label), self.e.state.trace_refs.get(f"twin.sound:{room}"))

    def _hint(self, method: str, room: str | None, label: str, trace_id: str | None) -> None:
        if not room or self.builder is None or self.t is None:
            return
        if method == "nilm" and not self.active.get("nilm"):
            return
        if method == "audio" and room not in self.active.get("audio", set()):
            return
        t = self.now_s()
        self.builder.hints.add(method, room, t, label)
        if trace_id:
            lst = self.hint_traces.setdefault(room, [])
            lst.append((t, trace_id))
            del lst[:-4]

    def on_csi_window(self, w: Any) -> None:
        room = getattr(w, "room", None) if not isinstance(w, dict) else w.get("room")
        if room is None:
            return
        inf = w.inference if not isinstance(w, dict) else None
        if inf is not None:
            h = CsiHint(
                room=room,
                presence_prob=float(inf.presence.prob),
                activity=inf.activity.label,
                confidence=float(inf.activity.confidence),
                t=self.now_s(),
                synthetic=False,
            )
        else:
            infd = w.get("inference", {})
            h = CsiHint(
                room=room,
                presence_prob=float(infd.get("presence", {}).get("prob", 0.5)),
                activity=infd.get("activity", {}).get("label"),
                confidence=float(infd.get("activity", {}).get("confidence", 0.5)),
                t=self.now_s(),
                synthetic=False,
            )
        self.real_csi[room] = h

    def on_csi_hint(self, ev: dict) -> None:
        room = ev.get("room")
        if room:
            self.real_csi[room] = CsiHint(
                room=room,
                presence_prob=float(ev.get("presenceProb", 0.5)),
                activity=ev.get("activity"),
                confidence=float(ev.get("confidence", 0.5)),
                t=self.now_s(),
                synthetic=False,
            )

    def on_hardware(self, ev: dict) -> None:
        if self.mode != "hardware":
            return
        kind, room, reading = ev.get("kind"), ev.get("room"), ev.get("reading") or {}
        if not room:
            return
        if kind in ("ble", "ble-scanner"):
            rx = f"ble-{room}"
            for r in reading.get("readings", []):
                beacon = str(r.get("beacon", ""))
                dev = self._device_for_beacon(beacon)
                if dev is not None and r.get("rssi") is not None:
                    self.pending_hw.ble.append((dev, rx, float(r["rssi"])))
        elif kind == "thermal":
            w, h, px = reading.get("w"), reading.get("h"), reading.get("pixels")
            if w and h and px and len(px) == w * h:
                self.pending_hw.thermal[room] = np.asarray(px, dtype=float).reshape(h, w)
        elif kind == "motion":
            self.pending_hw.motion[room] = bool(reading.get("motion")) or self.pending_hw.motion.get(room, False)

    def _device_for_beacon(self, beacon: str) -> str | None:
        b = beacon.lower()
        for d in self.devices:
            if b == d.id or b == d.person:
                return d.id
        for d in self.devices:
            if b.startswith(d.person):
                return d.id
        return None

    def discontinuity(self, person: str | None = None) -> None:
        """The twin jumped (seek, scenario, reset, mode switch) or teleported a person: the motion model cannot
        explain that, so the filter restarts from a flat prior and only new evidence decides the room."""
        if person is None:
            self.builder = None
            self.signature = None
            self.pending_events = []
            self.real_csi.clear()
            self.t = None
            self.rebuild(force=True)
        if self.bank is not None:
            self.bank.reset(person)
        self.committer.forget(person)

    # tick -----------------------------------------------------------------------------------------------
    def on_tick(self, ev: TickEvent) -> None:
        self.rebuild()
        wall = ev.t.timestamp()
        if self.t is None:
            self.t = wall
        t_now = self.t + max(0.0, float(ev.sim_dt))
        if wall - t_now > 5.0 or t_now - wall > 600.0:
            t_now = wall
        if self.graph is None or self.bank is None or not self.people:
            self.t = t_now
            return
        if not self.any_active():
            self._publish_unknown()
            self.t = t_now
            return
        dt_total = t_now - self.t
        if dt_total < 0 or dt_total > 3600:
            self.bank.reset()
            dt_total = 1.0
        if dt_total == 0:
            return
        with self.e.modules.timed(MODULE):
            n = max(1, min(MAX_SUBSTEPS, math.ceil(dt_total)))
            dt = dt_total / n
            events, self.pending_events = self.pending_events, []
            truth = {
                p: TruthPerson(room=tr.room, activity=tr.activity, posture=tr.posture)
                for p, tr in self.e.state.truth.items()
                if p in self.people
            }
            assert self.builder is not None
            for k in range(n):
                t = self.t + dt * (k + 1)
                if self.mode == "twin" and self.sim is not None:
                    readings = self.sim.step(t, dt, truth, events if k == 0 else None, hints=False)
                    fresh_real = {r for r, h in self.real_csi.items() if t - h.t <= CSI_STALE_S}
                    readings.csi = [h for h in readings.csi if h.room not in fresh_real]
                    readings.csi += [h for h in self.real_csi.values() if h.room in fresh_real]
                else:
                    readings = self.pending_hw if k == n - 1 else Readings(t=t)
                    readings.t = t
                    readings.csi = [h for h in self.real_csi.values() if t - h.t <= CSI_STALE_S]
                self.builder.ingest(readings)
                last = k == n - 1
                obs = Observation() if last else None
                evd = self.builder.evidence(t, obs)
                self.bank.step(dt, evd)
                if last and obs is not None:
                    self.obs = obs
            self.pending_hw = Readings(t=t_now)
            self.t = t_now
            beliefs = self._beliefs(ev)
        self.e.state.set_beliefs(beliefs)
        if self.calibration["active"] and self.builder is not None:
            self.calibration["samples"] = sum(len(v) for v in self.builder.fingerprint_samples.values())

    def _publish_unknown(self) -> None:
        beliefs = []
        for p in self.people:
            tr = self.e.state.truth.get(p)
            beliefs.append(
                PresenceBelief(person=p, room="unknown", probs={}, per_method={}, truth_room=tr.room if tr else None)
            )
        self.e.state.set_beliefs(beliefs)

    def _beliefs(self, ev: TickEvent) -> list[PresenceBelief]:
        g = self.graph
        assert g is not None and self.bank is not None and self.habits is not None
        B = self.bank.B
        t = self.t if self.t is not None else ev.t.timestamp()
        hour = int(ev.hour) % 24
        minute = ev.t.hour * 60 + ev.t.minute + ev.t.second / 60
        enabled = {m: bool(self.e.state.methods.get(m, True)) for m in SENSING_METHODS}
        hybrid_on = bool(self.configs and self.configs[0][1])
        out = []
        for pi, p in enumerate(self.people):
            post = B[0, pi] if hybrid_on else np.full(g.n_states, 1.0 / g.n_states)
            per: dict[str, MethodPosterior] = {}
            for ci, (name, _cfg) in enumerate(self.configs[1:], start=1):
                per[name] = MethodPosterior(
                    probs=self._probs(B[ci, pi]),
                    weight=round(self.tables.weights.get(name, 0.0), 3),
                    enabled=enabled[name],
                )
            tr = self.e.state.truth.get(p)
            if not hybrid_on:
                out.append(
                    PresenceBelief(
                        person=p, room="unknown", probs={}, per_method=per, truth_room=tr.room if tr else None
                    )
                )
                continue
            old_since = self.committer.since.get(p, t)
            cur, old = self.committer.update(p, post, t)
            cur_s = g.states[cur]
            if old is not None:
                old_s = g.states[old]
                self.habits.observe_dwell(p, old_s, hour, t - old_since, depart_min=minute)
                self.prev_room[p] = self.habits.observe_path(p, hour, self.prev_room.get(p), g.path(old_s, cur_s))
                self._trace_change(p, old_s, cur_s, post, per)
            heading = predict_heading(
                g, self.habits, p, hour, self.prev_room.get(p), cur_s, post, t - self.committer.since[p], minute=minute
            )
            head = None
            if heading is not None:
                head = HeadingTo(room=heading.room, prob=round(heading.prob, 3), eta_s=round(heading.eta_s, 1))
                self._trace_heading(p, cur_s, heading, t)
            self._trace_disagreement(p, cur_s, post, per, t)
            activity = self._activity(p, cur_s)
            out.append(
                PresenceBelief(
                    person=p,
                    room=cur_s,
                    probs=self._probs(post),
                    heading_to=head,
                    per_method=per,
                    activity=activity,
                    truth_room=tr.room if tr else None,
                )
            )
        return out

    def _probs(self, b: np.ndarray) -> dict[str, float]:
        assert self.graph is not None
        return {s: round(float(v), 4) for s, v in zip(self.graph.states, b, strict=False)}

    def _activity(self, person: str, room: str) -> ActivityBelief | None:
        h = self.obs.csi.get(room)
        if (
            h is None
            or h.synthetic
            or not h.activity
            or h.activity == "empty"
            or not self.e.state.methods.get("csi", True)
        ):
            return None
        others = [b for p, b in self.e.state.beliefs.items() if p != person and b.room == room]
        if others:
            return None
        return ActivityBelief(label=h.activity, confidence=round(float(h.confidence), 3), via="csi")

    def _trace_change(self, person: str, old: str, new: str, post: np.ndarray, per: dict[str, MethodPosterior]) -> None:
        assert self.graph is not None
        t = self.now_s()
        causes = [tid for (ts, tid) in self.hint_traces.get(new, []) if t - ts < 90]
        prev = self.e.state.trace_refs.get(f"presence:{person}")
        if prev:
            causes.append(prev)
        support = {m: round(mp.probs.get(new, 0.0), 3) for m, mp in per.items()}
        tid = self.e.trace(
            "fuse",
            MODULE,
            f"{person}: room change {old} -> {new} ({post[self.graph.index[new]]:.2f})",
            detail="committed once the hybrid posterior held a clear margin; per-method support in data",
            person=person,
            room=new if new != AWAY else None,
            causes=causes or None,
            data={"from": old, "to": new, "prob": round(float(post[self.graph.index[new]]), 3), "perMethod": support},
        )
        self.e.state.trace_refs[f"presence:{person}"] = tid

    def _trace_heading(self, person: str, cur: str, h: Any, t: float) -> None:
        if h.prob < 0.6 or h.eta_s > 60 or len(h.dist) < 2:
            return
        last = self.last_heading.get(person)
        if last is not None and last[0] == f"{cur}->{h.room}" and t - last[1] < HEADING_COOLDOWN_S * 10:
            return
        self.last_heading[person] = (f"{cur}->{h.room}", t)
        self.e.trace(
            "fuse",
            MODULE,
            f"{person} heading to {h.room} ({h.prob:.2f}, ~{h.eta_s:.0f} s)",
            detail="learned per-person hourly habits x room-graph look-ahead of the filter",
            person=person,
            room=h.room if h.room != AWAY else None,
            causes=[c for c in [self.e.state.trace_refs.get(f"presence:{person}")] if c],
            data={"from": cur, "dist": {k: round(v, 3) for k, v in h.dist.items()}, "etaS": round(h.eta_s, 1)},
        )

    def _trace_disagreement(
        self, person: str, fused: str, post: np.ndarray, per: dict[str, MethodPosterior], t: float
    ) -> None:
        assert self.graph is not None
        ble = per.get("ble")
        if ble is None or not ble.enabled or not ble.probs:
            return
        ble_room = max(ble.probs, key=lambda r: ble.probs[r])
        if ble_room == fused or ble.probs[ble_room] < 0.8 or post[self.graph.index[fused]] < 0.8:
            return
        key = f"{ble_room}|{fused}"
        last = self.last_disagree.get(person)
        if last is not None and (last[0] == key or t - last[1] < DISAGREE_COOLDOWN_S):
            return
        self.last_disagree[person] = (key, t)
        support = {m: round(mp.probs.get(fused, 0.0), 3) for m, mp in per.items() if m != "ble" and mp.enabled}
        self.e.trace(
            "fuse",
            MODULE,
            f"{person}: BLE says {ble_room}, fused belief says {fused}",
            detail="BLE alone is confident about another room (e.g. phone left behind or RSSI through a wall); "
            "the anonymous methods outvote it",
            person=person,
            room=fused if fused != AWAY else None,
            causes=[c for c in [self.e.state.trace_refs.get(f"presence:{person}")] if c],
            data={
                "ble": {ble_room: ble.probs[ble_room]},
                "fused": {fused: round(float(post[self.graph.index[fused]]), 3)},
                "support": support,
            },
        )

    # api helpers ----------------------------------------------------------------------------------------
    def room_methods(self) -> dict[str, dict[str, bool]]:
        rooms = self._method_rooms(self.installed)
        return {m: {r: r not in self.room_off.get(m, set()) for r in sorted(rs)} for m, rs in rooms.items() if rs}

    def observations(self) -> dict[str, Any]:
        o = self.obs
        return {
            "thermal": {r: {"count": v["count"], "blobs": v["blobs"]} for r, v in o.thermal.items()},
            "motionSinceS": {r: (round(v, 1) if v is not None else None) for r, v in o.motion.items()},
            "csi": {
                r: {"presenceProb": round(h.presence_prob, 3), "activity": h.activity, "synthetic": h.synthetic}
                for r, h in o.csi.items()
            },
            "hintsAgeS": {m: {r: round(a, 1) for r, a in v.items()} for m, v in o.hints.items()},
            "bleRssi": {d: {rx: round(v, 1) for rx, v in vals.items()} for d, vals in o.ble.items()},
        }

    def module_info(self) -> ModuleInfo:
        card = None
        if self.card:
            metrics = {k: float(v) for k, v in self.card.get("metrics", {}).items() if isinstance(v, int | float)}
            card = ModelCard(
                architecture=self.card.get("architecture", ""),
                params=self.card.get("params"),
                trained_on=self.card.get("trainedOn", ""),
                split=self.card.get("split", ""),
                metrics=metrics,
                artifact=self.card.get("artifact"),
            )
        live = self.mode == "hardware"
        return ModuleInfo(
            id=MODULE,
            area=AREA,
            label="Presence fusion (HMM over the room graph)",
            kind="algorithm",
            description="Per-person Bayesian filter over rooms + away fusing BLE identity with anonymous thermal, PIR, "
            "CSI, "
            "NILM and audio evidence by soft data association; heading-to from learned hourly habits.",
            status="ready",
            source=LIVE_FUSION_SOURCE if live else TWIN_FUSION_SOURCE,
            card=card,
        )


def setup(engine: Engine) -> None:
    svc = PresenceService(engine)
    engine.provide("presence", svc)
    engine.register(svc.module_info())
    engine.register(
        ModuleInfo(
            id=SIM_MODULE,
            area=AREA,
            label="Presence sensor simulator",
            kind="simulator",
            description="Twin mode only: BLE RSSI (log-distance path loss, walls, body shadowing, phones left "
            "behind), 8x8 "
            "thermal frames, PIR triggers and CSI presence stand-ins generated from twin truth.",
            status="ready",
            source=SIM_SOURCE,
        )
    )

    def on_startup() -> None:
        svc.nilm_real = any(p.area == "nilm" and p.kind == "real" for p in engine.plugins)

    engine.on_startup(on_startup)
    engine.bus.on("tick", svc.on_tick, priority=PRIORITY_FUSE)
    engine.bus.on("twin.appliance", svc.on_twin_appliance)
    engine.bus.on("nilm.appliance", svc.on_nilm)
    engine.bus.on("audio.event", svc.on_audio)
    engine.bus.on("csi.window", svc.on_csi_window)
    engine.bus.on("csi.hint", svc.on_csi_hint)
    engine.bus.on("hardware.reading", svc.on_hardware)
    engine.bus.on(
        "mode.changed", lambda _: (svc.discontinuity(), svc.rebuild(force=True), engine.register(svc.module_info()))
    )
    engine.bus.on("twin.jump", lambda _: svc.discontinuity())
    engine.bus.on("twin.reset", lambda _: svc.discontinuity())
    engine.bus.on("twin.moved", lambda ev: svc.discontinuity(ev.get("person")))

    r = engine.router("presence")

    @r.get("")
    def get_presence() -> dict[str, Any]:
        return {
            "beliefs": [b.wire() for b in engine.state.beliefs.values()],
            "methods": dict(engine.state.methods),
            "roomMethods": svc.room_methods(),
            "weights": {m: round(w, 3) for m, w in svc.tables.weights.items()},
            "observations": svc.observations(),
            "calibration": svc.calibration,
            "mode": svc.mode,
            "source": (LIVE_FUSION_SOURCE if svc.mode == "hardware" else TWIN_FUSION_SOURCE).wire(),
        }

    @r.get("/beliefs", response_model=BeliefsResponse)
    def beliefs() -> BeliefsResponse:
        return BeliefsResponse(beliefs=list(engine.state.beliefs.values()))

    @r.get("/methods", response_model=MethodsResponse)
    def methods() -> MethodsResponse:
        return MethodsResponse(methods=dict(engine.state.methods))  # type: ignore[arg-type]

    @r.patch("/methods")
    def patch_methods(body: PatchPresenceMethods) -> dict[str, Any]:
        valid = {m: v for m, v in body.methods.items() if m in SENSING_METHODS}
        if body.room:
            for m, on in valid.items():
                (svc.room_off[m].discard if on else svc.room_off[m].add)(body.room)
            svc.rebuild(force=True)
            methods_now = dict(engine.state.methods)
        else:
            methods_now = engine.state.set_methods(valid)
        engine.trace(
            "fuse",
            MODULE,
            "sensing methods changed" + (f" in {body.room}" if body.room else ""),
            room=body.room,
            data={"methods": valid},
        )
        return {"methods": methods_now, "roomMethods": svc.room_methods()}

    @r.get("/card")
    def card() -> dict[str, Any]:
        return svc.card or {}

    @r.post("/calibrate")
    def calibrate(body: CalibrateRequest) -> dict[str, Any]:
        b = svc.builder
        if b is None:
            return {**svc.calibration, "error": "no rooms"}
        if body.action == "start":
            room = body.room
            if room is None or svc.graph is None or room not in svc.graph.spec:
                return {**svc.calibration, "error": "room required"}
            b.start_calibration(room)
            svc.calibration.update(active=True, room=room)
        elif body.action == "stop":
            samples = b.stop_calibration()
            svc.calibration.update(active=False, room=None, samples=samples, fitted=b.ble.fingerprint is not None)
        return svc.calibration
