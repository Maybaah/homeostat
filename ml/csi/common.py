import hashlib
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import scipy.io as sio

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / "data" / "raw"
WORK = RAW / "_csi_work"
ARTIFACTS = REPO / "engine" / "artifacts" / "csi"
REPORTS = Path(__file__).resolve().parent / "reports"

NTU_CLASSES = ["box", "circle", "clean", "fall", "run", "walk"]
UT_CLASSES = ["lie_down", "fall", "walk", "pickup", "run", "sit_down", "stand_up"]

for p in (WORK, ARTIFACTS, REPORTS):
    p.mkdir(parents=True, exist_ok=True)


def load_mat_bytes(data: bytes) -> dict[str, np.ndarray]:
    if data[:8] == b"\x89HDF\r\n\x1a\n" or b"MATLAB 7.3" in data[:128]:
        raise ValueError("MATLAB v7.3 files are not supported")
    m = sio.loadmat(io.BytesIO(data), mat_dtype=False, squeeze_me=False, struct_as_record=True)
    return {k: v for k, v in m.items() if not k.startswith("__") and isinstance(v, np.ndarray) and v.dtype != object}


def read_zip_member(zip_path: Path, name: str) -> bytes:
    with zipfile.ZipFile(zip_path) as z:
        return z.read(name)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
