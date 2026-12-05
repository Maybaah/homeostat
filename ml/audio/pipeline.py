"""Python mirror of the browser pipeline (frontend/src/lib/audio/engine.ts): YAMNet -> head + GRU -> speech gate -> hysteresis."""

import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

import features as F

REPO = Path(__file__).resolve().parents[2]
PUB = REPO / "frontend" / "public" / "models" / "audio"


class Detector:
    def __init__(self):
        self.s = {}

    def step(self, t_ms, scores, config):
        started, ended = [], []
        for cid, h in config.items():
            v = scores.get(cid, 0.0)
            s = self.s.setdefault(cid, {"on": False, "run": 0, "start": 0.0, "last_end": -1e18, "peak": 0.0})
            if not s["on"]:
                s["run"] = s["run"] + 1 if v >= h["on"] else 0
                if s["run"] >= h["minOnFrames"] and t_ms - s["last_end"] >= h["cooldownMs"]:
                    s.update(on=True, start=t_ms, peak=v)
                    started.append((cid, v))
            elif v < h["off"] and t_ms - s["start"] >= h["holdMs"]:
                s.update(on=False, run=0, last_end=t_ms)
                ended.append((cid, s["peak"]))
            else:
                s["peak"] = max(s["peak"], v)
        return started, ended


class Pipeline:
    def __init__(self, base: Path = PUB):
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        self.yamnet = ort.InferenceSession(str(base / "yamnet.onnx"), opts, providers=["CPUExecutionProvider"])
        self.head = ort.InferenceSession(str(base / "home_head.onnx"), opts, providers=["CPUExecutionProvider"])
        self.temporal = ort.InferenceSession(str(base / "home_temporal.onnx"), opts, providers=["CPUExecutionProvider"])
        self.th = json.loads((base / "thresholds.json").read_text())
        self.names = json.loads((base / "yamnet_classes.json").read_text())

    def run(self, x, top_k=5):
        th = self.th
        classes = th["classes"]
        xp = F.pad_waveform(x)
        p = F.patches(F.log_mel(xp))
        if not len(p):
            return {"frames": [], "detections": []}
        sc, em = self.yamnet.run(None, {"patches": p})
        hp = self.head.run(None, {"embeddings": em})[0]
        state = np.zeros((1, 1, th.get("temporalState", 64)), np.float32)
        use_temporal = th.get("useTemporal", True)
        ema = None
        det = Detector()
        frames, dets = [], []
        si = classes.index("speech")
        for i in range(len(p)):
            if use_temporal:
                probs, state = self.temporal.run(None, {"embedding": em[i:i + 1], "state": state})
                probs = probs[0]
            else:
                ema = hp[i] if ema is None else 0.5 * hp[i] + 0.5 * ema
                probs = ema
            start = i * F.HOP_SAMPLES
            seg = xp[start:start + F.MIN_SAMPLES].astype(np.float64)
            rms = 10 * np.log10(np.mean(seg ** 2) + 1e-12)
            t = (start + F.MIN_SAMPLES) / F.SAMPLE_RATE
            speech = sc[i, th["speech"]["audiosetIndex"]] >= th["speech"]["threshold"] or hp[i, si] >= th["speech"]["headThreshold"]
            top = [{"label": self.names[j], "confidence": round(float(sc[i, j]), 4)} for j in np.argsort(-sc[i])[:top_k]]
            if speech:
                frames.append({"t": t, "speech": True})
                continue
            best = int(np.argmax(probs))
            frames.append({"t": t, "speech": False, "classId": classes[best], "confidence": round(float(probs[best]), 4),
                           "rmsDb": round(float(rms), 2)})
            started, _ = det.step(t * 1000, {c: float(probs[k]) for k, c in enumerate(classes)}, th["hysteresis"])
            for cid, v in started:
                dets.append({"classId": cid, "label": th["labels"][cid], "homeEvent": th["homeEvent"][cid],
                             "confidence": round(float(v), 4), "t": round(t, 3), "topK": top})
        return {"frames": frames, "detections": dets}
