import math

import numpy as np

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
    (0, 1), (0, 2), (1, 3), (2, 4), (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
]

STANDING = np.array([
    (0.50, 0.10), (0.48, 0.08), (0.52, 0.08), (0.46, 0.09), (0.54, 0.09),
    (0.42, 0.22), (0.58, 0.22), (0.38, 0.38), (0.62, 0.38), (0.37, 0.52), (0.63, 0.52),
    (0.45, 0.55), (0.55, 0.55), (0.45, 0.75), (0.55, 0.75), (0.45, 0.95), (0.55, 0.95),
])
SITTING = STANDING.copy()
SITTING[:11, 1] += 0.18
SITTING[7:11, 0] += np.array([0.02, -0.02, 0.06, -0.06])
SITTING[11:13, 1] = 0.73
SITTING[13:15] = [(0.33, 0.74), (0.43, 0.74)]
SITTING[15:17] = [(0.33, 0.95), (0.43, 0.95)]
LYING = np.stack([0.1 + STANDING[:, 1] * 0.8, 0.86 + (STANDING[:, 0] - 0.5) * 0.25], axis=1)
BENT = STANDING.copy()
BENT[:7, 1] += 0.22
BENT[:7, 0] += 0.12
BENT[7:11] = [(0.55, 0.50), (0.66, 0.50), (0.58, 0.72), (0.66, 0.72)]
BENT[13:15, 0] += 0.04

FRAMES = 12
FPS = 4.0


def _ease(a: np.ndarray, b: np.ndarray, u: float) -> np.ndarray:
    u = 0.5 - 0.5 * math.cos(math.pi * min(max(u, 0.0), 1.0))
    return a + (b - a) * u


def _swing(base: np.ndarray, phase: float, amp: float, lean: float = 0.0) -> np.ndarray:
    p = base.copy()
    s = amp * math.sin(phase)
    p[[9, 13, 15], 0] += s
    p[[10, 14, 16], 0] -= s
    p[[7], 0] += s * 0.5
    p[[8], 0] -= s * 0.5
    p[[15, 16], 1] -= np.array([max(0.0, s), max(0.0, -s)]) * 0.6
    p[:11, 0] += lean
    return p


def _frame(label: str, u: float) -> np.ndarray:
    ph = 2 * math.pi * u
    if label in ("walk", "walking", "walking_waving"):
        p = _swing(STANDING, ph, 0.06)
        if label == "walking_waving":
            p[10] = (0.70 + 0.05 * math.sin(2 * ph), 0.10)
            p[8] = (0.66, 0.16)
        return p
    if label == "run":
        return _swing(STANDING, ph, 0.11, lean=0.04)
    if label == "box":
        p = STANDING.copy()
        p[7:9] = [(0.40, 0.30), (0.60, 0.30)]
        left = max(0.0, math.sin(ph))
        right = max(0.0, -math.sin(ph))
        p[9] = (0.36 - 0.14 * left, 0.24)
        p[10] = (0.64 + 0.14 * right, 0.24)
        return p
    if label == "circle":
        p = STANDING.copy()
        p[8] = (0.64 + 0.06 * math.cos(ph), 0.24 + 0.06 * math.sin(ph))
        p[10] = (0.64 + 0.14 * math.cos(ph), 0.22 + 0.14 * math.sin(ph))
        return p
    if label == "clean":
        p = _ease(STANDING, BENT, 0.35)
        p[10] = (0.70 + 0.08 * math.sin(ph), 0.50)
        p[8] = (0.64 + 0.03 * math.sin(ph), 0.40)
        return p
    if label == "fall":
        return _ease(STANDING, LYING, u * 1.4)
    if label == "lie_down":
        return _ease(STANDING, SITTING, u * 2) if u < 0.5 else _ease(SITTING, LYING, (u - 0.5) * 2)
    if label == "sit_down":
        return _ease(STANDING, SITTING, u * 1.3)
    if label == "stand_up":
        return _ease(SITTING, STANDING, u * 1.3)
    if label == "pickup":
        return _ease(STANDING, BENT, math.sin(math.pi * u))
    if label in ("lying", "still_lying"):
        p = LYING.copy()
        p[5:7, 1] -= 0.004 * math.sin(ph)
        return p
    p = SITTING.copy() if label in ("still", "sitting", "still_sitting") else STANDING.copy()
    p[5:7, 1] -= 0.004 * math.sin(ph)
    return p


def prior_frames(label: str, frames: int = FRAMES) -> list[list[tuple[float, float]]]:
    out = []
    for i in range(frames):
        pts = _frame(label, i / frames)
        out.append([(round(float(x), 3), round(float(y), 3)) for x, y in pts])
    return out


H36M_TO_COCO = [9, 10, 10, 10, 10, 11, 14, 12, 15, 13, 16, 4, 1, 5, 2, 6, 3]
FACE_OFFSET = np.array([(0.0, 0.0), (-0.012, -0.012), (0.012, -0.012), (-0.03, 0.0), (0.03, 0.0)])


def from_h36m(kp3: np.ndarray, scale_m: float = 1.7, pelvis_y: float = 0.55) -> np.ndarray:
    """kp3: [frames, 17, 3] root-relative Human3.6M keypoints in metres (y down) -> [frames, 17, 2] in 0..1."""
    xy = kp3[:, H36M_TO_COCO, :2] / scale_m
    xy[:, :5] += FACE_OFFSET
    xy[..., 0] += 0.5
    xy[..., 1] += pelvis_y
    return np.clip(np.round(xy, 4), 0.0, 1.0)
