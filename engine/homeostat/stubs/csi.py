import numpy as np

from ..core import Engine
from ..models.csi import (
    CsiActivity,
    CsiBreathing,
    CsiInference,
    CsiInferRequest,
    CsiInferResponse,
    CsiPose,
    CsiPresence,
    CsiSample,
    CsiSamplesResponse,
    CsiTruth,
    CsiWindow,
    Keypoint,
)
from ..models.messages import CsiWindowMessage
from ._common import register_stub, rng_for

AREA = "csi"
MODULE = "csi.stub"
ACTIVITIES = ["empty", "sitting", "standing", "walking", "lying", "falling"]
POSTURE_ACTIVITY = {"standing": "standing", "sitting": "sitting", "lying": "lying", "fallen": "falling"}
MOTION = {"empty": 0.0, "sitting": 0.15, "standing": 0.25, "walking": 0.9, "lying": 0.08, "falling": 1.4}
KP_NAMES = [
    "nose",
    "l_eye",
    "r_eye",
    "l_ear",
    "r_ear",
    "l_shoulder",
    "r_shoulder",
    "l_elbow",
    "r_elbow",
    "l_wrist",
    "r_wrist",
    "l_hip",
    "r_hip",
    "l_knee",
    "r_knee",
    "l_ankle",
    "r_ankle",
]
SKELETON = [
    (0, 1),
    (0, 2),
    (1, 3),
    (2, 4),
    (5, 6),
    (5, 7),
    (7, 9),
    (6, 8),
    (8, 10),
    (5, 11),
    (6, 12),
    (11, 12),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
]
STANDING = [
    (0.5, 0.1),
    (0.48, 0.08),
    (0.52, 0.08),
    (0.46, 0.09),
    (0.54, 0.09),
    (0.42, 0.22),
    (0.58, 0.22),
    (0.38, 0.38),
    (0.62, 0.38),
    (0.37, 0.52),
    (0.63, 0.52),
    (0.45, 0.55),
    (0.55, 0.55),
    (0.45, 0.75),
    (0.55, 0.75),
    (0.45, 0.95),
    (0.55, 0.95),
]
SUBCARRIERS = 30
SAMPLES = 50


def pose_for(activity: str, phase: float) -> list[tuple[float, float]]:
    pts = list(STANDING)
    if activity == "sitting":
        pts = [
            (x, y + 0.15) if i < 13 else (x + (0.12 if i in (13, 15) else 0.12), 0.72 if i in (13, 14) else 0.95)
            for i, (x, y) in enumerate(pts)
        ]
    elif activity in ("lying", "falling"):
        pts = [(0.1 + y * 0.8, 0.85 + (x - 0.5) * 0.2) for x, y in pts]
    elif activity == "walking":
        swing = 0.06 * np.sin(phase)
        pts = [
            (x + (swing if i in (9, 13, 15) else -swing if i in (10, 14, 16) else 0), y) for i, (x, y) in enumerate(pts)
        ]
    return pts


def setup(engine: Engine) -> None:
    source = register_stub(
        engine,
        AREA,
        MODULE,
        "Wi-Fi CSI activity, pose and breathing",
        "Synthetic CSI amplitude shaped by twin activity; inference copies the truth with noise.",
        "no CSI recording or trained model is used",
        kind="model",
    )
    pose_source = register_stub(
        engine,
        AREA,
        "csi.pose.stub",
        "CSI pose",
        "Pose prior animated from the activity.",
        "pose prior, not regressed from CSI",
    )
    breath_source = register_stub(
        engine,
        AREA,
        "csi.breathing.stub",
        "CSI breathing",
        "Sinusoidal chest-motion model.",
        "synthetic breathing trace",
        kind="algorithm",
    )
    rng = rng_for(engine, AREA)
    base = rng.uniform(8, 20, size=SUBCARRIERS)
    counter = {"n": 0}

    def make_window(room: str, activity: str, person: str | None) -> CsiWindow:
        counter["n"] += 1
        with engine.modules.timed(MODULE) as timer:
            m = MOTION.get(activity, 0.2)
            t = np.arange(SAMPLES) / 10.0
            sub = np.arange(SUBCARRIERS)[:, None]
            amp = (
                base[:, None]
                + m * 3 * np.sin(2 * np.pi * (0.5 + m) * t + sub * 0.3)
                + 0.4 * np.sin(2 * np.pi * 0.25 * t)
                + rng.normal(0, 0.3 + m * 0.5, (SUBCARRIERS, SAMPLES))
            )
            conf = float(np.clip(0.8 + rng.normal(0, 0.08), 0.4, 0.99))
            probs = {a: (conf if a == activity else (1 - conf) / (len(ACTIVITIES) - 1)) for a in ACTIVITIES}
            pose = None
            breathing = None
            if activity != "empty":
                pose = CsiPose(
                    kind="prior",
                    label=f"{activity} prior",
                    source=pose_source,
                    edges=SKELETON,
                    keypoints=[
                        Keypoint(name=n, x=round(x, 3), y=round(y, 3))
                        for n, (x, y) in zip(KP_NAMES, pose_for(activity, counter["n"]), strict=True)
                    ],
                )
                bpm = 14 + 2 * np.sin(counter["n"] / 20)
                bt = np.arange(64) / 4.0
                trace = np.sin(2 * np.pi * bpm / 60 * bt) + rng.normal(0, 0.15, 64)
                breathing = CsiBreathing(
                    bpm=round(float(bpm), 1),
                    confidence=0.6 if m < 0.3 else 0.2,
                    trace=[round(float(v), 3) for v in trace],
                    sample_rate_hz=4.0,
                    source=breath_source,
                )
        inference = CsiInference(
            presence=CsiPresence(
                occupied=activity != "empty", prob=round(conf if activity != "empty" else 1 - conf, 3)
            ),
            activity=CsiActivity(
                label=activity, confidence=round(conf, 3), probs={k: round(v, 3) for k, v in probs.items()}
            ),
            pose=pose,
            breathing=breathing,
            model=MODULE,
            latency_ms=round(timer["latency_ms"], 2),
        )
        return CsiWindow(
            id=f"csi-{counter['n']}",
            t=engine.clock.iso(),
            room=room,
            link=f"{room}-ap",
            subcarriers=SUBCARRIERS,
            samples=SAMPLES,
            sample_rate_hz=10.0,
            amplitude=[[round(float(v), 2) for v in row] for row in amp],
            inference=inference,
            truth=CsiTruth(activity=activity, person=person),
            source=source,
        )

    def room_activity(room: str) -> tuple[str, str | None]:
        people = [t for t in engine.state.truth.values() if t.room == room]
        if not people:
            return "empty", None
        t = people[0]
        act = "walking" if t.activity in ("walking", "moving") else POSTURE_ACTIVITY.get(t.posture, "standing")
        return act, t.person

    def pick_room() -> str | None:
        if engine.focus_room in engine.state.rooms:
            return engine.focus_room
        csi_rooms = sorted({i.room for i in engine.state.inputs.values() if i.kind == "csi"})
        occupied = [r for r in csi_rooms if room_activity(r)[0] != "empty"]
        return (occupied or csi_rooms or sorted(engine.state.rooms) or [None])[0]

    def publish() -> None:
        room = pick_room()
        if room is None:
            return
        act, person = room_activity(room)
        window = make_window(room, act, person)
        engine.hub.publish(CsiWindowMessage(window=window))
        engine.bus.emit("csi.window", window)

    engine.every(1.0, publish)

    r = engine.router("csi")
    samples = [
        CsiSample(
            id=f"stub-{a}", activity=a, dataset="synthetic", duration_s=5.0, subcarriers=SUBCARRIERS, source=source
        )
        for a in ACTIVITIES
    ]

    @r.get("/samples", response_model=CsiSamplesResponse)
    def list_samples() -> CsiSamplesResponse:
        return CsiSamplesResponse(samples=samples, activities=ACTIVITIES)

    @r.post("/infer", response_model=CsiInferResponse)
    def infer(body: CsiInferRequest) -> CsiInferResponse:
        room = body.room or pick_room() or "unknown"
        activity = body.activity or (body.sample_id or "").removeprefix("stub-") or room_activity(room)[0]
        if activity not in ACTIVITIES:
            raise ValueError(f"unknown activity {activity}; known: {ACTIVITIES}")
        window = make_window(room, activity, None)
        engine.hub.publish(CsiWindowMessage(window=window))
        return CsiInferResponse(window=window)
