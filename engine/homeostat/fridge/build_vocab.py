"""Precompute CLIP text embeddings for the fridge vocabulary so the engine only needs the vision tower.

uv run --project engine --with tokenizers python -m homeostat.fridge.build_vocab --model clip-b16
"""

from __future__ import annotations

import argparse

import numpy as np
import onnxruntime as ort

from .fetch_model import MODELS, fetch, model_dir
from .recognize import ARTIFACTS, text_embeddings_path
from .vocab import BACKGROUND, FOODS, TEMPLATES


def build(model: str) -> None:
    from tokenizers import Tokenizer

    fetch(model, text=True)
    d = model_dir(model)
    tok = Tokenizer.from_file(str(d / "tokenizer.json"))
    sess = ort.InferenceSession(str(d / MODELS[model]["text"].split("/")[-1]), providers=["CPUExecutionProvider"])

    def embed(text: str) -> np.ndarray:
        ids = np.array([tok.encode(text).ids[:77]], dtype=np.int64)
        v = sess.run(None, {"input_ids": ids})[0][0]
        return v / np.linalg.norm(v)

    def classed(phrases: list[str]) -> np.ndarray:
        vs = np.stack([embed(t.format(p)) for p in phrases for t in TEMPLATES])
        m = vs.mean(0)
        return m / np.linalg.norm(m)

    names, vecs = [], []
    for f in FOODS:
        names.append(f.name)
        vecs.append(classed([f.prompt, f.name]))
    for b in BACKGROUND:
        names.append("__bg__:" + b)
        vecs.append(classed([b]))
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    out = text_embeddings_path(model)
    np.savez_compressed(out, names=np.array(names), embeddings=np.stack(vecs).astype(np.float16))
    print(f"wrote {out} ({len(FOODS)} foods, {len(BACKGROUND)} background)")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", action="append", choices=sorted(MODELS))
    a = p.parse_args()
    for m in a.model or ["clip-b16"]:
        build(m)


if __name__ == "__main__":
    main()
