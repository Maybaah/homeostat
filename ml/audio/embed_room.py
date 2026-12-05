"""YAMNet embeddings for the second data pass into .cache/embeddings_room_{base,extra}.npz (--part).

- every clip of the first pass gets one stage/room version (room.stage): train clips with train-split noise,
  val clips with val-split noise, held-out clips with held-out noise (noise pools are split-disjoint);
- every clip of the second FSD50K pull (extra.csv) gets its clean version plus the same versions as the first pass
  (train: 2 embed.augment copies + 1 room copy; val/test/fa: 1 room copy).
Version codes: 0 clean, 1-2 embed.augment, 3 room. Split codes: 0 train, 1 val, 2 test, 3 fa.
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import onnxruntime as ort

import features as F
import room
from dataset import CLASSES, all_clips, extra_clips
from embed import BG_CATEGORIES, augment, patch_rms_db

CACHE = Path(__file__).resolve().parent / ".cache"
SPLITS = ("train", "val", "test", "fa")
NOISE_SUBCLASSES = {
    "other:Dishes_and_pots_and_pans", "other:Cutlery_and_silverware", "other:Frying_(food)", "other:Microwave_oven",
    "other:Mechanical_fan", "other:Typing", "other:Music", "other:Laughter", "other:Traffic_noise_and_roadway_noise",
    "other:Rain", "other:Wind", "other:Engine", "other:Buzz", "other:Hiss", "other:Clapping", "other:Chopping_(food)",
    "speech",
}


def is_noise(c):
    if c.source == "ESC-50":
        return c.detail in BG_CATEGORIES
    return c.detail in NOISE_SUBCLASSES


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-seconds", type=float, default=12.0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--part", choices=("base", "extra"), required=True)
    args = ap.parse_args()
    rng = np.random.default_rng(4181)
    base = all_clips()
    extra = extra_clips()
    clips = base + extra
    n_base = len(base)
    print("clips", len(clips), "extra", len(extra), {s: sum(c.split == s for c in clips) for s in SPLITS}, flush=True)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 6
    sess = ort.InferenceSession(str(CACHE / "yamnet.onnx"), opts, providers=["CPUExecutionProvider"])

    def load(c):
        x = F.load_wav_16k(c.path)
        max_len = int((30.0 if c.split == "fa" else args.max_seconds) * F.SAMPLE_RATE)
        if len(x) > max_len:
            c2 = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
            start = int(np.argmax((c2[F.SAMPLE_RATE:] - c2[:-F.SAMPLE_RATE])[::160])) * 160
            start = max(0, min(start - max_len // 3, len(x) - max_len))
            x = x[start:start + max_len]
        return x

    with ThreadPoolExecutor(args.workers) as ex:
        noise = {s: list(ex.map(load, [c for c in base if c.split == s and is_noise(c)])) for s in ("train", "val", "test")}
    esc_bg = [x for x, c in zip(noise["train"], [c for c in base if c.split == "train" and is_noise(c)]) if c.source == "ESC-50"]
    print("noise pools", {s: len(v) for s, v in noise.items()}, flush=True)

    def versions(item):
        ci, c = item
        x = load(c)
        r = np.random.default_rng([4181, ci])
        pool = noise["test" if c.split in ("test", "fa") else c.split]
        out = []
        if ci >= n_base:
            out.append((0, x))
            if c.split == "train":
                out += [(1, augment(x, r, esc_bg)), (2, augment(x, r, esc_bg))]
        out.append((3, room.stage(x, r, pool)))
        return ci, c, [(v, xv, F.waveform_to_patches(xv), patch_rms_db(xv)) for v, xv in out]

    todo = list(enumerate(clips))[:n_base] if args.part == "base" else list(enumerate(clips))[n_base:]
    cols = {k: [] for k in ("emb", "scores", "rms", "label", "clip", "patch", "version", "split")}
    t0 = time.time()
    with ThreadPoolExecutor(args.workers) as ex:
        for k, (ci, c, vs) in enumerate(ex.map(versions, todo)):
            for v, xv, p, rms in vs:
                sc, em = sess.run(None, {"patches": p})
                n = len(p)
                cols["emb"].append(em.astype(np.float16))
                cols["scores"].append(sc[:, :1].astype(np.float16))
                cols["rms"].append(rms[:n])
                cols["label"].append(np.full(n, CLASSES.index(c.cls), np.int16))
                cols["clip"].append(np.full(n, ci, np.int32))
                cols["patch"].append(np.arange(n, dtype=np.int16))
                cols["version"].append(np.full(n, v, np.int8))
                cols["split"].append(np.full(n, SPLITS.index(c.split), np.int8))
            if k % 500 == 0:
                print(k, round(time.time() - t0), "s", flush=True)
    out = {k: np.concatenate(v) for k, v in cols.items()}
    np.savez(CACHE / f"embeddings_room_{args.part}.npz", clip_ids=np.array([c.id for c in clips]), n_base=n_base,
             extra_detail=np.array([c.detail for c in extra]), **out)
    print("patches", len(out["label"]), "time", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
