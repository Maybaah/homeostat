import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort

from ..models.core import DataSource, ModelCard
from ..models.csi import (
    CsiActivity,
    CsiBreathing,
    CsiInference,
    CsiPose,
    CsiPresence,
    CsiSample,
    CsiTruth,
    CsiWindow,
    Keypoint,
)
from . import breathing as br
from .pose import FPS, KP_NAMES, SKELETON, from_h36m, prior_frames

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "csi"
DISPLAY_SUBCARRIERS = 64
DISPLAY_SAMPLES = 120
BREATH_WINDOW_S = 32.0
UTHAR_NOMINAL_HZ = 50.0
MODELS = ("activity_ntufi", "activity_uthar", "presence_wallhack")
MMFI_FPS = 10.0

POSE_SOURCE = DataSource(
    kind="synthetic",
    name="CSI pose prior",
    note="pose prior, not regressed from CSI: keyframes animated from the predicted class",
)


def softmax(z: np.ndarray) -> np.ndarray:
    e = np.exp(z - z.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def downsample(a: np.ndarray, rows: int, cols: int) -> np.ndarray:
    r = np.stack([g.mean(axis=0) for g in np.array_split(a, min(rows, a.shape[0]), axis=0)])
    return np.stack([g.mean(axis=1) for g in np.array_split(r, min(cols, a.shape[1]), axis=1)], axis=1)


@dataclass
class SampleEntry:
    id: str
    family: str
    activity: str
    model: str
    split: str
    recording: str
    file: str
    subcarriers: int
    samples: int
    sample_rate_hz: float | None
    duration_s: float | None
    expected: dict[str, Any]
    reference_bpm: float | None = None


class CsiRuntime:
    def __init__(self, root: Path = ARTIFACTS) -> None:
        self.root = root
        lib = json.loads((root / "library.json").read_text(encoding="utf-8"))
        self.classes: dict[str, list[str]] = lib["classes"]
        self.sources_meta: dict[str, dict[str, str]] = lib["sources"]
        self.samples: dict[str, SampleEntry] = {
            s["id"]: SampleEntry(
                id=s["id"],
                family=s["family"],
                activity=s["activity"],
                model=s["model"],
                split=s["split"],
                recording=s["recording"],
                file=s["file"],
                subcarriers=s["subcarriers"],
                samples=s["samples"],
                sample_rate_hz=s.get("sampleRateHz"),
                duration_s=s.get("durationS"),
                expected=s["expected"],
                reference_bpm=s.get("referenceBpm"),
            )
            for s in lib["samples"]
        }
        self._arrays: dict[str, dict[str, np.ndarray]] = {}
        self._sessions: dict[str, ort.InferenceSession] = {}

    @cached_property
    def cards(self) -> dict[str, dict[str, Any]]:
        out = {}
        for name in (*MODELS, "breathing", "pose"):
            p = self.root / f"{name}.card.json"
            if p.exists():
                out[name] = json.loads(p.read_text(encoding="utf-8"))
        return out

    def model_card(self, name: str) -> ModelCard | None:
        c = self.cards.get(name)
        if not c:
            return None
        return ModelCard(
            architecture=c["architecture"],
            params=c.get("params"),
            trained_on=c["trainedOn"],
            split=c["split"],
            metrics={k: float(v) for k, v in c["metrics"].items() if isinstance(v, int | float)},
            artifact=c.get("artifact") or "ml/csi/validate_breathing.py",
        )

    def source(self, family: str, recording: str | None = None) -> DataSource:
        m = self.sources_meta[family]
        note = f"{m['hardware']}; {m['licence']}"
        if recording:
            note = f"recording {recording}; {note}"
        return DataSource(kind="dataset", name=m["dataset"], note=note)

    def pose_beats_baseline(self) -> bool:
        m = self.cards.get("pose", {}).get("metrics", {})
        return bool(m) and m["mpjpeMm"] < m["meanPoseBaselineMpjpeMm"]

    def breathing_ready(self) -> bool:
        m = self.cards.get("breathing", {}).get("metrics", {})
        mae, cov = m.get("realCoveredMaeBpm"), m.get("realCoveragePct")
        return mae is not None and cov is not None and mae <= 2.0 and cov >= 60.0

    def model_source(self, name: str) -> DataSource:
        if name == "pose_mmfi":
            m = self.cards.get("pose", {}).get("metrics", {})
            verdict = "" if self.pose_beats_baseline() else ", so on an unseen person it is no better than a fixed pose"
            return DataSource(
                kind="dataset",
                name="MM-Fi pose model (CSI -> 17 keypoints)",
                note=(
                    f"regressed from this CSI clip; held-out subject MPJPE {m.get('mpjpeMm')} mm vs "
                    f"{m.get('meanPoseBaselineMpjpeMm')} mm for the mean training pose{verdict}"
                ),
            )
        family = {"activity_ntufi": "ntufi", "activity_uthar": "uthar", "presence_wallhack": "wallhack"}.get(name)
        if family is None:
            m = self.cards.get("breathing", {}).get("metrics", {})
            note = "band-pass + spectral peak"
            if "realMaeBpm" in m:
                note = (
                    f"{note}; MAE {m['realMaeBpm']} bpm, {m['realWithin2BpmPct']}% within 2 bpm on held-out NIST "
                    "BreatheSmart manikin CSI with reference rate"
                )
            if "realCoveredMaeBpm" in m:
                note = (
                    f"{note}; {m['realCoveragePct']}% of windows reach confidence {m['confidenceThreshold']}, "
                    f"MAE {m['realCoveredMaeBpm']} bpm on those; unverified on a person in a normal room"
                )
            return DataSource(kind="dataset", name="Intel Wi-Fi CSI Respiratory Sensing Dataset", note=note)
        c = self.cards.get(name, {})
        return DataSource(
            kind="dataset",
            name=f"{self.sources_meta[family]['dataset']} model",
            note=(
                f"held-out accuracy {c.get('metrics', {}).get('accuracy')}, macro-F1 "
                f"{c.get('metrics', {}).get('macroF1')}"
            ),
        )

    def session(self, name: str) -> ort.InferenceSession:
        if name not in self._sessions:
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            self._sessions[name] = ort.InferenceSession(
                str(self.root / f"{name}.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
            )
        return self._sessions[name]

    def arrays(self, sid: str) -> dict[str, np.ndarray]:
        if sid not in self._arrays:
            with np.load(self.root / self.samples[sid].file, allow_pickle=False) as z:
                self._arrays[sid] = {k: z[k].astype(np.float32) for k in z.files}
        return self._arrays[sid]

    def run(self, name: str, x: np.ndarray) -> np.ndarray:
        sess = self.session(name)
        return softmax(sess.run(None, {sess.get_inputs()[0].name: x[None].astype(np.float32)})[0])[0]

    def regress_pose(self, frames: np.ndarray) -> np.ndarray:
        sess = self.session("pose_mmfi")
        return sess.run(None, {sess.get_inputs()[0].name: frames.astype(np.float32)})[0]

    def ids(self, family: str, activity: str) -> list[str]:
        return [s.id for s in self.samples.values() if s.family == family and s.activity == activity]

    def activities(self) -> list[str]:
        return sorted({f"{s.family}:{s.activity}" for s in self.samples.values()})

    def describe(self, sid: str) -> CsiSample:
        s = self.samples[sid]
        return CsiSample(
            id=s.id,
            activity=s.activity,
            dataset=self.sources_meta[s.family]["dataset"],
            duration_s=float(s.duration_s or 0.0),
            subcarriers=s.subcarriers,
            source=self.source(s.family, s.recording),
            family=s.family,
            model=s.model,
            split=s.split,
            recording=s.recording,
        )

    def presence_for(self, sid: str, step: int = 0) -> tuple[float, DataSource]:
        s = self.samples[sid]
        a = self.arrays(sid)
        x = a["amp100"] if s.family == "intel" else a["amp"]
        p = float(self.run("presence_wallhack", x)[1])
        return p, self.source(s.family, s.recording)

    def infer(
        self,
        sample_id: str,
        *,
        room: str = "lab",
        link: str | None = None,
        presence_sample: str | None = None,
        step: int = 0,
        t: str | None = None,
        truth: CsiTruth | None = None,
        window_id: str | None = None,
    ) -> CsiWindow:
        s = self.samples[sample_id]
        a = self.arrays(sample_id)
        if s.family == "mmfi":
            f = a["frames"]
            amp = f.reshape(f.shape[0], -1, f.shape[-1]).transpose(1, 0, 2).reshape(-1, f.shape[0] * f.shape[-1])
        else:
            amp = a["amp"]
        t0 = time.perf_counter()
        sources: dict[str, DataSource] = {"amplitude": self.source(s.family, s.recording)}
        breathing = None
        rate = s.sample_rate_hz or UTHAR_NOMINAL_HZ
        shown = amp
        pose = None
        if s.family == "mmfi":
            kp3 = self.regress_pose(a["frames"])
            frames = from_h36m(kp3)
            head_up = (kp3[:, 0, 1] - kp3[:, 10, 1]) > 0.45
            votes = float(head_up.mean())
            label = "standing" if votes >= 0.5 else "bending"
            activity = CsiActivity(
                label=label,
                confidence=round(max(votes, 1 - votes), 4),
                probs={"standing": round(votes, 4), "bending": round(1 - votes, 4)},
            )
            psrc_model = self.model_source("pose_mmfi")
            sources["activity"] = DataSource(
                kind="dataset",
                name=psrc_model.name,
                note="posture read off the regressed keypoints (head above pelvis)",
            )
            psid = presence_sample or self.ids("wallhack", "walking")[0]
            p_occ, psrc = self.presence_for(psid, step)
            sources["presence"] = DataSource(
                kind="dataset",
                name="Wallhack1.8k presence model",
                note=(
                    f"run on {psrc.name} {self.samples[psid].recording} (ESP32 link recording of the same state; "
                    "different hardware from the pose link)"
                ),
            )
            pose = CsiPose(
                kind="regressed",
                label=f"pose regressed from CSI by the MM-Fi model ({s.activity})",
                keypoints=[
                    Keypoint(name=n, x=x, y=y) for n, (x, y) in zip(KP_NAMES, frames[step % len(frames)], strict=True)
                ],
                edges=SKELETON,
                source=psrc_model,
                frames=[[Keypoint(name=n, x=x, y=y) for n, (x, y) in zip(KP_NAMES, fr, strict=True)] for fr in frames],
                fps=MMFI_FPS,
            )
            sources["pose"] = psrc_model
            model = "pose_mmfi"
        elif s.family in ("ntufi", "uthar"):
            name = s.model
            probs = self.run(name, amp)
            classes = self.classes[name]
            k = int(probs.argmax())
            activity = CsiActivity(
                label=classes[k],
                confidence=round(float(probs[k]), 4),
                probs={c: round(float(v), 4) for c, v in zip(classes, probs, strict=True)},
            )
            sources["activity"] = self.model_source(name)
            psid = presence_sample or self.ids("wallhack", "walking")[0]
            p_occ, psrc = self.presence_for(psid, step)
            sources["presence"] = DataSource(
                kind="dataset",
                name="Wallhack1.8k presence model",
                note=(
                    f"run on {psrc.name} {self.samples[psid].recording} (ESP32 link recording of the same state; "
                    "different hardware from the activity link)"
                ),
            )
            model = name
            if s.family == "uthar":
                sources[
                    "amplitude"
                ].note = (
                    f"{sources['amplitude'].note}; time base not documented, shown at a nominal {UTHAR_NOMINAL_HZ:g} Hz"
                )
        elif s.family == "wallhack":
            probs = self.run("presence_wallhack", amp)
            p_occ = float(probs[1])
            label = "empty" if p_occ < 0.5 else "moving"
            activity = CsiActivity(
                label=label,
                confidence=round(max(p_occ, 1 - p_occ), 4),
                probs={"empty": round(1 - p_occ, 4), "moving": round(p_occ, 4)},
            )
            sources["presence"] = self.model_source("presence_wallhack")
            sources["activity"] = sources["presence"]
            model = "presence_wallhack"
        else:
            fs = s.sample_rate_hz or br.FS_HZ
            win = int(BREATH_WINDOW_S * fs)
            span = max(1, amp.shape[1] - win)
            off = int((step * fs) % span)
            est = br.estimate(amp[:, off : off + win], fs=fs)
            p_motion = float(self.run("presence_wallhack", a["amp100"])[1]) if "amp100" in a else 0.0
            p_occ = max(p_motion, est.confidence)
            label = "still" if p_occ >= 0.5 else "empty"
            activity = CsiActivity(
                label=label,
                confidence=round(max(p_occ, 1 - p_occ), 4),
                probs={"still": round(p_occ, 4), "empty": round(1 - p_occ, 4)},
            )
            bsrc = self.model_source("breathing")
            breathing = CsiBreathing(
                bpm=round(est.bpm, 2),
                confidence=round(est.confidence, 4),
                trace=[round(float(v), 4) for v in est.trace],
                sample_rate_hz=fs,
                reference_bpm=s.reference_bpm,
                source=DataSource(
                    kind="dataset",
                    name=self.sources_meta[s.family]["dataset"],
                    note=f"recording {s.recording}; {self.sources_meta[s.family].get('subject', '')}{bsrc.note}",
                ),
            )
            sources["breathing"] = breathing.source
            sources["presence"] = DataSource(
                kind="dataset",
                name="Wallhack1.8k presence model + breathing confidence",
                note=(
                    "max(motion presence model, breathing confidence); the motion model was trained on ESP32 "
                    "data and does not transfer to this Intel link"
                ),
            )
            sources["activity"] = sources["presence"]
            model = "breathing"
            shown = amp[:, max(0, off + win - DISPLAY_SAMPLES) : off + win]
            rate = fs
        if pose is None and activity.label != "empty":
            frames = prior_frames(activity.label)
            pose = CsiPose(
                kind="prior",
                label=f"{activity.label} pose prior, not regressed from CSI",
                keypoints=[
                    Keypoint(name=n, x=x, y=y) for n, (x, y) in zip(KP_NAMES, frames[step % len(frames)], strict=True)
                ],
                edges=SKELETON,
                source=POSE_SOURCE,
                frames=[[Keypoint(name=n, x=x, y=y) for n, (x, y) in zip(KP_NAMES, f, strict=True)] for f in frames],
                fps=FPS,
            )
            sources["pose"] = POSE_SOURCE
        latency = (time.perf_counter() - t0) * 1000
        disp = downsample(shown, DISPLAY_SUBCARRIERS, DISPLAY_SAMPLES)
        duration = shown.shape[1] / rate
        return CsiWindow(
            id=window_id or f"csi-{sample_id}-{step}",
            t=t or datetime.now(UTC).isoformat(timespec="seconds"),
            room=room,
            link=link or f"{room}-ap",
            subcarriers=int(disp.shape[0]),
            samples=int(disp.shape[1]),
            sample_rate_hz=round(disp.shape[1] / duration, 3),
            amplitude=[[round(float(v), 2) for v in row] for row in disp],
            inference=CsiInference(
                presence=CsiPresence(occupied=p_occ >= 0.5, prob=round(p_occ, 4)),
                activity=activity,
                pose=pose,
                breathing=breathing,
                model=f"csi.{model}",
                latency_ms=round(latency, 2),
                sources=sources,
            ),
            truth=truth or CsiTruth(activity=s.activity, sample_id=sample_id),
            source=sources["amplitude"],
        )


_default: CsiRuntime | None = None


def default_runtime() -> CsiRuntime:
    global _default
    if _default is None:
        _default = CsiRuntime()
    return _default


def infer(sample_id: str, **kwargs: Any) -> CsiWindow:
    return default_runtime().infer(sample_id, **kwargs)
