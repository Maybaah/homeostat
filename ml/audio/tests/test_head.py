import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import features as F  # noqa: E402
from dataset import CLASSES  # noqa: E402
from pipeline import PUB, Pipeline  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
ART = REPO / "engine" / "artifacts" / "audio"
SAMPLES = REPO / "frontend" / "public" / "audio-samples"


def test_frontend_shapes_and_padding():
    assert len(F.waveform_to_patches(np.zeros(15600, np.float32))) == 1
    assert len(F.waveform_to_patches(np.zeros(16000, np.float32))) == 2
    assert len(F.waveform_to_patches(np.zeros(16000 * 5, np.float32))) == 10
    lm = F.log_mel(np.zeros(16000, np.float32))
    assert lm.shape == (98, 64) and np.allclose(lm, np.log(0.001))
    assert F.MEL[0].sum() == 0 and F.MEL.shape == (257, 64)


def test_exported_head_and_temporal():
    head = ort.InferenceSession(str(PUB / "home_head.onnx"))
    p = head.run(None, {"embeddings": np.random.default_rng(0).random((3, 1024), dtype=np.float32)})[0]
    assert p.shape == (3, len(CLASSES)) and np.allclose(p.sum(1), 1, atol=1e-5)
    t = ort.InferenceSession(str(PUB / "home_temporal.onnx"))
    n = json.loads((ART / "thresholds.json").read_text()).get("temporalState", 64)
    probs, state = t.run(None, {"embedding": np.zeros((1, 1024), np.float32), "state": np.zeros((1, 1, n), np.float32)})
    assert probs.shape == (1, len(CLASSES)) and state.shape == (1, 1, n)


def test_card_reports_held_out_metrics():
    card = json.loads((ART / "card.json").read_text())
    assert set(card["perClass"]) == set(CLASSES)
    assert sum(v["support"] for v in card["perClass"].values()) == card["metrics"]["testClips"]
    macro = np.mean([v["f1"] for v in card["perClass"].values()])
    assert abs(macro - card["metrics"]["clipMacroF1"]) < 2e-3
    assert card["ships"] in card["comparison"]["rows"] and "previous" in card
    for c in card["lowDataClasses"]:
        assert c in CLASSES


def test_pipeline_reproduces_demo_clip_labels():
    pipe = Pipeline()
    manifest = json.loads((SAMPLES / "manifest.json").read_text())
    assert manifest["clips"]
    for c in manifest["clips"]:
        x = sf.read(SAMPLES / c["file"], dtype="int16")[0].astype(np.float32) / 32768
        r = pipe.run(x)
        assert [d["classId"] for d in r["detections"]] == c["expected"], c["file"]
        if c["expectedSpeechOnly"]:
            assert all(f["speech"] for f in r["frames"])
        else:
            assert c["classId"] in c["expected"]
