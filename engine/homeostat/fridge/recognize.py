from __future__ import annotations

import io
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "fridge"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
LOGIT_SCALE = 100.0


def text_embeddings_path(model: str) -> Path:
    return ARTIFACTS / f"text_{model}.npz"


class ImageError(ValueError):
    pass


def sniff(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ImageError("not a JPEG, PNG or WebP image")


def load_image(data: bytes):
    from PIL import Image, ImageOps

    if len(data) > MAX_IMAGE_BYTES:
        raise ImageError(f"image larger than {MAX_IMAGE_BYTES // 1024 // 1024} MB")
    sniff(data)
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > MAX_PIXELS:
            raise ImageError("image has too many pixels")
        im = ImageOps.exif_transpose(im).convert("RGB")
    except ImageError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ImageError(f"cannot decode image: {e}") from e
    if max(im.size) > 1600:
        im.thumbnail((1600, 1600))
    return im


@dataclass
class Crop:
    x: float
    y: float
    w: float
    h: float


def crops_for(width: int, height: int, scales: tuple[float, ...]) -> list[tuple[int, int, int]]:
    """Square crops (left, top, side): one centred full-view crop plus overlapping grids at each scale."""
    side0 = min(width, height)
    out = [((width - side0) // 2, (height - side0) // 2, side0)]
    for s in scales:
        side = max(32, int(side0 * s))
        stride = max(1, side // 2)
        xs = list(range(0, max(1, width - side + 1), stride))
        ys = list(range(0, max(1, height - side + 1), stride))
        if xs[-1] != width - side:
            xs.append(max(0, width - side))
        if ys[-1] != height - side:
            ys.append(max(0, height - side))
        out += [(x, y, side) for y in ys for x in xs]
    return out


def to_tensor(im, box: tuple[int, int, int], size: int = 224) -> np.ndarray:
    from PIL import Image

    x, y, s = box
    tile = im.crop((x, y, x + s, y + s)).resize((size, size), Image.Resampling.BICUBIC)
    a = (np.asarray(tile, dtype=np.float32) / 255.0 - MEAN) / STD
    return a.transpose(2, 0, 1)


@dataclass
class Detection:
    name: str
    confidence: float
    box: dict
    votes: int


class LocalRecognizer:
    def __init__(
        self,
        model: str = "clip-b16",
        threshold: float = 0.2,
        scales: tuple[float, ...] = (0.5, 0.33),
        max_items: int = 15,
        min_votes: int = 1,
    ):
        from .fetch_model import MODELS, model_dir

        self.model = model
        self.threshold = threshold
        self.scales = scales
        self.max_items = max_items
        self.min_votes = min_votes
        self.vision_path = model_dir(model) / MODELS[model]["vision"].split("/")[-1]
        self.text_path = text_embeddings_path(model)
        self._session = None
        self._lock = threading.Lock()
        self.names: list[str] = []
        self.text: np.ndarray | None = None

    @classmethod
    def from_card(cls) -> LocalRecognizer:
        import json
        import os

        deployed: dict = {}
        card = ARTIFACTS / "card.json"
        if card.exists():
            deployed = json.loads(card.read_text(encoding="utf-8")).get("deployed", {})
        return cls(
            model=os.environ.get("HOMEOSTAT_FRIDGE_MODEL") or deployed.get("model", "clip-b32"),
            threshold=float(deployed.get("threshold", 0.4)),
            scales=tuple(deployed.get("scales", (0.4, 0.25))),
            min_votes=int(deployed.get("minVotes", 1)),
        )

    @property
    def available(self) -> bool:
        return self.vision_path.exists() and self.text_path.exists()

    def missing(self) -> list[str]:
        return [str(p) for p in (self.vision_path, self.text_path) if not p.exists()]

    def load(self) -> None:
        if self._session is not None:
            return
        import onnxruntime as ort

        z = np.load(self.text_path)
        self.names = [str(n) for n in z["names"]]
        self.text = z["embeddings"].astype(np.float32)
        so = ort.SessionOptions()
        so.log_severity_level = 3
        self._session = ort.InferenceSession(str(self.vision_path), so, providers=["CPUExecutionProvider"])

    def embed(self, batch: np.ndarray) -> np.ndarray:
        assert self._session is not None
        outs = []
        for i in range(0, len(batch), 16):
            v = self._session.run(None, {"pixel_values": batch[i : i + 16]})[0]
            outs.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        return np.concatenate(outs)

    def crop_probs(self, im) -> tuple[np.ndarray, list[tuple[int, int, int]]]:
        """Softmax over foods + background for every crop: (crops, classes)."""
        with self._lock:
            self.load()
            boxes = crops_for(im.width, im.height, self.scales)
            batch = np.stack([to_tensor(im, b) for b in boxes])
            emb = self.embed(batch)
        assert self.text is not None
        logits = LOGIT_SCALE * emb @ self.text.T
        logits -= logits.max(1, keepdims=True)
        p = np.exp(logits)
        return p / p.sum(1, keepdims=True), boxes

    def detect_from_probs(
        self,
        probs: np.ndarray,
        boxes: list[tuple[int, int, int]],
        width: int,
        height: int,
        threshold: float | None = None,
    ) -> list[Detection]:
        threshold = self.threshold if threshold is None else threshold
        food_idx = [i for i, n in enumerate(self.names) if not n.startswith("__bg__")]
        top1 = probs.argmax(1)
        dets = []
        for i in food_idx:
            col = probs[:, i]
            j = int(col.argmax())
            votes = int((top1 == i).sum())
            if col[j] < threshold or votes < self.min_votes:
                continue
            x, y, s = boxes[j]
            box = {"x": x / width, "y": y / height, "w": s / width, "h": s / height}
            dets.append(Detection(self.names[i], float(col[j]), box, votes))
        dets.sort(key=lambda d: d.confidence, reverse=True)
        return dets[: self.max_items]

    def detect(self, data: bytes) -> tuple[list[Detection], dict]:
        t0 = time.perf_counter()
        im = load_image(data)
        probs, boxes = self.crop_probs(im)
        dets = self.detect_from_probs(probs, boxes, im.width, im.height)
        return dets, {
            "crops": len(boxes),
            "width": im.width,
            "height": im.height,
            "ms": (time.perf_counter() - t0) * 1000,
        }
