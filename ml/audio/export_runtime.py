"""Run the exported pipeline on held-out clips: twin replay results for the engine and demo clips for the browser."""

import csv
import json
import random
from datetime import date
from pathlib import Path

import numpy as np
import soundfile as sf

import features as F
from dataset import CLASSES, FSD, all_clips
from pipeline import Pipeline

REPO = Path(__file__).resolve().parents[2]
ART = REPO / "engine" / "artifacts" / "audio"
SAMPLES = REPO / "frontend" / "public" / "audio-samples"
OPEN_LICENSES = ("publicdomain/zero", "licenses/by/")
DEMO_CLASSES = ["running_water", "dripping", "kettle", "door_slam", "impact", "glass_break", "smoke_alarm",
                "washing_machine", "washing_done", "fridge_hum", "speech"]


def trim_loudest(x, seconds):
    n = int(seconds * F.SAMPLE_RATE)
    if len(x) <= n:
        return x
    e = np.convolve(x.astype(np.float64) ** 2, np.ones(F.SAMPLE_RATE // 2), mode="valid")
    c = int(np.argmax(e)) + F.SAMPLE_RATE // 4
    start = max(0, min(c - n // 3, len(x) - n))
    return x[start:start + n]


def license_name(url):
    if "zero" in url:
        return "CC0 1.0"
    if "/by/" in url:
        return "CC BY " + url.rstrip("/").split("/")[-1]
    if "by-nc" in url:
        return "CC BY-NC " + url.rstrip("/").split("/")[-1]
    return url


def main():
    pipe = Pipeline()
    clips = [c for c in all_clips() if c.split == "test"]
    meta = {}
    with open(FSD / "subset.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            meta[f"fsd50k:{r['fname']}"] = r
    rng = random.Random(418)
    twin = {"generated": date.today().isoformat(),
            "note": "Genuine outputs of the exported browser pipeline (YAMNet ONNX -> head -> GRU -> hysteresis) on randomly drawn held-out test clips. Misses and wrong labels are kept.",
            "classes": {}}
    for cls in CLASSES:
        if cls in ("other",):
            continue
        pool = [c for c in clips if c.cls == cls]
        rng.shuffle(pool)
        out = []
        for c in pool[:8]:
            x = trim_loudest(F.load_wav_16k(c.path), 10.0)
            r = pipe.run(x)
            m = meta.get(c.id, {})
            hit = any(d["classId"] == cls for d in r["detections"])
            out.append({"clip": c.id, "source": c.source, "detail": c.detail, "license": license_name(m.get("license", c.license)),
                        "uploader": m.get("uploader"), "freesoundId": c.id.split(":")[1] if c.source == "FSD50K" else c.id.split("-")[1],
                        "seconds": round(len(x) / F.SAMPLE_RATE, 2), "truth": cls, "hit": hit,
                        "detections": r["detections"], "speechFrames": sum(f["speech"] for f in r["frames"]), "frames": len(r["frames"])})
        twin["classes"][cls] = out
        print(cls, "twin clips", len(out), "hits", sum(o["hit"] for o in out), flush=True)
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "twin_clips.json").write_text(json.dumps(twin, indent=1))

    SAMPLES.mkdir(parents=True, exist_ok=True)
    manifest = {"note": "Demo clips: held-out FSD50K eval clips under CC0 / CC BY, trimmed to <= 6 s, resampled to 16 kHz mono. Chosen among clips the pipeline labels correctly, so they show the happy path; real metrics are in engine/artifacts/audio/card.json.",
                "clips": []}
    for cls in DEMO_CLASSES:
        pool = [c for c in clips if c.cls == cls and c.source == "FSD50K" and any(k in meta.get(c.id, {}).get("license", "") for k in OPEN_LICENSES)]
        rng.shuffle(pool)
        n = 0
        tried = 0
        for c in pool:
            if n >= (2 if cls in ("speech", "fridge_hum", "washing_done") else 3) or tried > 40:
                break
            tried += 1
            x = trim_loudest(F.load_wav_16k(c.path), 6.0)
            pk = np.max(np.abs(x)) + 1e-9
            x = (x / pk * 0.7).astype(np.float32) if pk > 0.7 else x
            pcm = np.clip(np.round(x * 32767), -32768, 32767).astype(np.int16)
            xq = pcm.astype(np.float32) / 32768
            r = pipe.run(xq)
            ok = (all(f["speech"] for f in r["frames"]) and not r["detections"]) if cls == "speech" else any(d["classId"] == cls for d in r["detections"])
            if not ok:
                continue
            n += 1
            name = f"{cls}_{n}.wav"
            sf.write(SAMPLES / name, pcm, F.SAMPLE_RATE, subtype="PCM_16")
            m = meta[c.id]
            manifest["clips"].append({"file": name, "classId": cls, "expected": [d["classId"] for d in r["detections"]],
                                      "expectedSpeechOnly": cls == "speech", "freesoundId": m["fname"], "title": m["title"],
                                      "uploader": m["uploader"], "license": license_name(m["license"]), "licenseUrl": m["license"],
                                      "url": f"https://freesound.org/s/{m['fname']}/", "dataset": "FSD50K eval (held out)"})
        print(cls, "demo clips", n, "of", tried, "tried", flush=True)
    (SAMPLES / "manifest.json").write_text(json.dumps(manifest, indent=1))
    lines = ["# Demo audio clips", "", "All clips come from the FSD50K evaluation split (held out from training) and were originally uploaded to Freesound.",
             "They were trimmed to at most 6 seconds, peak-limited and resampled to 16 kHz mono 16-bit WAV. FSD50K: Fonseca et al., \"FSD50K: an Open Dataset of Human-Labeled Sound Events\", IEEE/ACM TASLP 2022, CC BY 4.0 (dataset), https://zenodo.org/records/4060432.", "",
             "| File | Sound | Freesound | Title | Author | Licence |", "| --- | --- | --- | --- | --- | --- |"]
    for c in manifest["clips"]:
        title = c["title"].replace("|", "/")
        lines.append(f"| {c['file']} | {c['classId']} | [{c['freesoundId']}]({c['url']}) | {title} | {c['uploader']} | [{c['license']}]({c['licenseUrl']}) |")
    (SAMPLES / "LICENSES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    fixtures = REPO / "frontend" / "src" / "lib" / "audio" / "test" / "fixtures"
    fixtures.mkdir(parents=True, exist_ok=True)
    parity = {"note": "numpy log-mel (first 5 frames) and onnxruntime (CPU, Python) YAMNet embeddings (first 4 windows) for demo clips",
              "clips": []}
    for c in manifest["clips"][::4][:4]:
        x = sf.read(SAMPLES / c["file"], dtype="int16")[0].astype(np.float32) / 32768
        p = F.waveform_to_patches(x)[:4]
        _, em = pipe.yamnet.run(None, {"patches": p})
        parity["clips"].append({"file": c["file"], "logmel": np.round(F.log_mel(F.pad_waveform(x))[:5], 5).tolist(),
                                "embeddings": np.round(em, 6).tolist()})
    (fixtures / "parity.json").write_text(json.dumps(parity))


if __name__ == "__main__":
    main()
