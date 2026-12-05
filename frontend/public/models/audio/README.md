# Audio models (served to the browser)

| File | What | Licence / origin |
| --- | --- | --- |
| `yamnet.onnx` | YAMNet (MobileNetV1, AudioSet 521 classes, 1024-d embedding), input log-mel patches `[n, 96, 64]`, outputs `scores`, `embeddings` | Google weights `yamnet.h5` (tensorflow/models, Apache 2.0), ported by `ml/audio/yamnet_port.py` |
| `yamnet_classes.json` | AudioSet display names in output order | `yamnet_class_map.csv`, Apache 2.0 |
| `home_head.onnx` | Home-event head, `embeddings [n,1024]` -> `probs [n,12]` | trained by `ml/audio/train.py` on ESC-50 + FSD50K subset |
| `home_temporal.onnx` | Streaming GRU smoother, `embedding [1,1024]`, `state [1,1,64]` -> `probs`, `state_out` | same |
| `thresholds.json` | Class ids, labels, home-event kinds, per-class hysteresis, speech gate, few-shot threshold, fridge baseline | same |
| `ort/` | ONNX Runtime Web 1.31.1 wasm binary and loader | MIT, copied from the npm package so no CDN is needed |

The model card with held-out metrics is `engine/artifacts/audio/card.json`.
