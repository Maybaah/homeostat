"""Compute YAMNet patch embeddings for every clip (clean + augmented copies for train) into .cache/embeddings.npz."""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import onnxruntime as ort

import features as F
from dataset import CLASSES, all_clips

CACHE = Path(__file__).resolve().parent / ".cache"
BG_CATEGORIES = {"rain", "wind", "engine", "crickets", "clock_tick", "keyboard_typing", "sea_waves", "crackling_fire", "insects", "airplane", "train"}


def patch_rms_db(x):
    xp = F.pad_waveform(x)
    n = 1 + (len(xp) - F.MIN_SAMPLES) // F.HOP_SAMPLES
    out = np.empty(n, np.float32)
    for i in range(n):
        seg = xp[i * F.HOP_SAMPLES: i * F.HOP_SAMPLES + F.MIN_SAMPLES]
        out[i] = 10 * np.log10(np.mean(seg.astype(np.float64) ** 2) + 1e-12)
    return out


def augment(x, rng, bg_pool):
    x = np.pad(x, (rng.integers(0, F.HOP_SAMPLES), 0))
    if bg_pool and rng.random() < 0.6:
        bg = bg_pool[rng.integers(len(bg_pool))]
        if len(bg) < len(x):
            bg = np.tile(bg, int(np.ceil(len(x) / len(bg))))
        start = rng.integers(0, len(bg) - len(x) + 1)
        bg = bg[start:start + len(x)]
        snr = rng.uniform(3, 20)
        px = np.mean(x ** 2) + 1e-10
        pb = np.mean(bg ** 2) + 1e-10
        x = x + bg * np.sqrt(px / (pb * 10 ** (snr / 10)))
    elif rng.random() < 0.5:
        noise = np.cumsum(rng.standard_normal(len(x))).astype(np.float32)
        noise -= np.convolve(noise, np.ones(400) / 400, mode="same")
        x = x + noise / (np.std(noise) + 1e-9) * 10 ** (rng.uniform(-65, -45) / 20)
    gain = 10 ** (rng.uniform(-18, 6) / 20)
    peak = np.max(np.abs(x)) + 1e-9
    gain = min(gain, 0.99 / peak) if peak * gain > 1 else gain
    return (x * gain).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aug", type=int, default=2)
    ap.add_argument("--max-seconds", type=float, default=12.0)
    args = ap.parse_args()
    rng = np.random.default_rng(418)
    clips = all_clips()
    print("clips", len(clips), {s: sum(c.split == s for c in clips) for s in ("train", "val", "test")}, flush=True)
    sess = ort.InferenceSession(str(CACHE / "yamnet.onnx"), providers=["CPUExecutionProvider"])
    max_len = int(args.max_seconds * F.SAMPLE_RATE)

    def load(c):
        x = F.load_wav_16k(c.path)
        if len(x) > max_len:
            start = int(np.argmax(np.convolve(x ** 2, np.ones(F.SAMPLE_RATE), mode="valid")[::160])) * 160
            start = max(0, min(start - max_len // 3, len(x) - max_len))
            x = x[start:start + max_len]
        return x

    bg_pool = [load(c) for c in clips if c.source == "ESC-50" and c.split == "train" and c.detail in BG_CATEGORIES]
    print("background pool", len(bg_pool), flush=True)
    cols = {k: [] for k in ("emb", "scores", "rms", "label", "clip", "patch", "version", "split")}
    clip_ids = [c.id for c in clips]
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for ci, (c, x) in enumerate(zip(clips, ex.map(load, clips))):
            versions = [x] + ([augment(x, rng, bg_pool) for _ in range(args.aug)] if c.split == "train" else [])
            for v, xv in enumerate(versions):
                p = F.waveform_to_patches(xv)
                sc, em = sess.run(None, {"patches": p})
                rms = patch_rms_db(xv)[: len(p)]
                n = len(p)
                cols["emb"].append(em.astype(np.float16))
                cols["scores"].append(sc.astype(np.float16))
                cols["rms"].append(rms)
                cols["label"].append(np.full(n, CLASSES.index(c.cls), np.int16))
                cols["clip"].append(np.full(n, ci, np.int32))
                cols["patch"].append(np.arange(n, dtype=np.int16))
                cols["version"].append(np.full(n, v, np.int8))
                cols["split"].append(np.full(n, ("train", "val", "test").index(c.split), np.int8))
            if ci % 250 == 0:
                print(ci, round(time.time() - t0), "s", flush=True)
    out = {k: np.concatenate(v) for k, v in cols.items()}
    np.savez(CACHE / "embeddings.npz", clip_ids=np.array(clip_ids), **out)
    print("patches", len(out["label"]), "time", round(time.time() - t0), "s")


if __name__ == "__main__":
    main()
