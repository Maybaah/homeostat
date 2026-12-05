"""Download the open CLIP ONNX weights used by the local fridge path into data/models/clip/<model>/.

uv run --project engine python -m homeostat.fridge.fetch_model [--model clip-b16] [--text]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
MODELS_DIR = ROOT / "data" / "models" / "clip"
HF = "https://huggingface.co/{repo}/resolve/{rev}/{path}"

MODELS: dict[str, dict] = {
    "clip-b32": {
        "repo": "Xenova/clip-vit-base-patch32",
        "vision": "onnx/vision_model_quantized.onnx",
        "text": "onnx/text_model.onnx",
        "licence": "MIT (OpenAI CLIP weights, ONNX export by Xenova)",
    },
    "clip-b16": {
        "repo": "Xenova/clip-vit-base-patch16",
        "vision": "onnx/vision_model_quantized.onnx",
        "text": "onnx/text_model.onnx",
        "licence": "MIT (OpenAI CLIP weights, ONNX export by Xenova)",
    },
    "clip-l14": {
        "repo": "Xenova/clip-vit-large-patch14",
        "vision": "onnx/vision_model_quantized.onnx",
        "text": "onnx/text_model_quantized.onnx",
        "licence": "MIT (OpenAI CLIP weights, ONNX export by Xenova)",
    },
}
DEFAULT_MODEL = "clip-b16"
EXTRA = ["tokenizer.json", "config.json", "preprocessor_config.json"]


def model_dir(name: str) -> Path:
    return MODELS_DIR / name


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"have {dest.relative_to(ROOT)}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r{dest.name} {done / 1e6:.0f}/{total / 1e6:.0f} MB", end="", file=sys.stderr)
    print(file=sys.stderr)
    tmp.replace(dest)
    print(f"got {dest.relative_to(ROOT)}")


def fetch(name: str = DEFAULT_MODEL, text: bool = False, rev: str = "main") -> Path:
    spec = MODELS[name]
    d = model_dir(name)
    files = [spec["vision"], *EXTRA] + ([spec["text"]] if text else [])
    for path in files:
        download(HF.format(repo=spec["repo"], rev=rev, path=path), d / Path(path).name)
    return d


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default=DEFAULT_MODEL, choices=sorted(MODELS))
    p.add_argument("--text", action="store_true", help="also fetch the text tower (only needed to rebuild embeddings)")
    a = p.parse_args()
    fetch(a.model, a.text)


if __name__ == "__main__":
    main()
