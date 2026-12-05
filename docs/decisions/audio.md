# Audio decisions

- Runtime ONNX Runtime Web (wasm build, `onnxruntime-web/wasm`) instead of TF.js: one runtime for YAMNet, the head and the GRU, and the same ONNX files run in Python (onnxruntime) for training, twin replay and tests.
- YAMNet ported to PyTorch from Google's `yamnet.h5` (storage.googleapis.com/audioset) and exported to ONNX with log-mel patches `[n,96,64]` as input: the frontend (16 kHz, 25 ms Hann, 10 ms hop, 64 mel 125-7500 Hz, log(x+0.001), 0.96 s patches, 0.48 s hop) is reimplemented in numpy (`ml/audio/features.py`) and TypeScript (`frontend/src/lib/audio/features.ts`).
- Port verified against the official TF.js YAMNet (tfhub `google/yamnet/tfjs/1`, run in Node with @tensorflow/tfjs in the scratch dir): min embedding cosine 1.000000 and max score difference < 1e-5 on 3 ESC-50 clips; the TF.js model is not shipped.
- `*.onnx` is ignored at repo root, so `frontend/public/models/audio/.gitignore` re-includes `*.onnx`; all model files are < 25 MB and committed (YAMNet 15 MB).
- ORT wasm binary (`ort-wasm-simd-threaded.wasm`, 14.8 MB, MIT) and its loader are copied into `frontend/public/models/audio/ort/` so nothing is fetched from a CDN at demo time; `numThreads = 1` because the page is not cross-origin isolated.
- FSD50K audio ships as a 30 GB split zip; Zenodo supports HTTP ranges, so `ml/audio/fetch_fsd50k_subset.py` reads the central directory and pulls only selected members (about 2400 clips, about 1.8 GB, under the 6 GB / 40 min budget). Zenodo rate-limits to 133 requests/min, so the fetcher does one request per clip at 120/min.
- Classes without an FSD50K label (fridge hum, washing machine, appliance beep, smoke alarm, kettle) are filled from Freesound uploader tags in FSD50K metadata; the card says which classes are tag-labelled and which have too little data.
- `smoke_alarm` is a generic beeping-alarm class (FSD50K Alarm + ESC-50 clock_alarm) used as a smoke-alarm proxy; `washing_done` is "appliance beep" and cannot tell which appliance beeped. Both labels say so in the UI text.
- Class ids match the engine stub ids (`running_water`, `kettle`, `washing_done`, `smoke_alarm`, ...) so the UI and the twin need no mapping.
- DESED and SINS not downloaded: DESED real recordings are YouTube-only and its synthetic soundbank adds little beyond FSD50K for our classes; SINS is a 16-channel multi-GB corpus of activities, not sound events. FSD50K + ESC-50 cover every class.
- Split: ESC-50 folds 1-3 train / 4 val / 5 test, FSD50K dev-train / dev-val / eval (FSD50K eval is uploader-disjoint from dev). Held-out metrics are clip-level and window-level.
- Weak labels: for short events (door slam, impact, glass, beep, drip) only the loudest third of a clip's windows are used as positives; windows under -55 dBFS become `other`.
- Temporal part: a streaming GRU (one 0.96 s window per step, hidden state carried by the browser) trained on sequences spliced from held-out-disjoint train clips, plus per-class thresholds chosen on validation (precision >= 0.7 preferred) and hysteresis (off = 0.6 x on, 1-2 consecutive windows to turn on, hold and cooldown).
- Speech gate: a window is dropped (no embedding, no AudioSet top-k, no detection) when YAMNet's AudioSet "Speech" score >= 0.5 or the head's speech probability >= 0.5.
- Few-shot: prototype = mean of per-clip mean embeddings (L2-normalised), detection by cosine with the threshold picked on an ESC-50 fold-5 5-shot evaluation; prototypes persist in IndexedDB.
- Fridge anomaly is experimental: band-wise deviation of the mean log-mel profile from a baseline (dataset fridge clips by default, or `calibrateFridge()` on the user's own fridge). There is no failing-fridge recording, so only a proxy AUROC (fridge vs other appliance clips) is reported.
- Microphone capture disables echo cancellation, noise suppression and AGC (they remove water and hum sounds); resampling to 16 kHz is a windowed-sinc streaming resampler in the library.
- The library never calls the network for events: the caller posts `{label, confidence, room?, topk, fewShot}` to `POST /engine/audio/event`.
- Twin sounds replay the stored output of the exported pipeline on randomly drawn held-out clips, including misses, so the twin shows real model behaviour.
- Demo clips are CC0 / CC BY FSD50K eval clips the pipeline labels correctly (happy path for a stage button); this selection is stated in their manifest and LICENSES file.
- Rolling 5-minute detection timeline exposed by the library (`getTimeline()`), from the reference-repo survey suggestion.
- Verified in Chromium (Browser pane): onnxruntime-web 1.31.1 loads the self-hosted wasm from /models/audio/ort/ (both .mjs and .wasm requested), YAMNet session 1.0 s, about 28 ms per 0.96 s window single-threaded.

## Second pass (2026-12-05)

- Data: 809 more FSD50K clips (`ml/audio/fetch_fsd50k_extra.py`): weak classes for training and for the held-out set, plus 190 non-target eval clips (music, speech, applause, crowd, cheering) used only for false alarms per hour. DESED and SINS still skipped (see `data/README.md`).
- Stage simulation (`ml/audio/room.py`): synthetic RIR (RT60 0.2-0.9 s), laptop band-limit (100-300 Hz to 5-7.5 kHz), domestic noise at 0-20 dB SNR, gain -20-0 dB. Noise pools are split-disjoint (train/val/held-out). Every clip got one room version (`embed_room.py`).
- CRNN = frozen YAMNet trunk -> per-window projection (64) -> causal conv over 3 windows (no look-ahead) -> GRU (64) -> frame logits; clip label pooled from frames. Streaming ONNX keeps [z(t-2), z(t-1), h] as a 192-float state; `thresholds.json` gains `temporalState`, `useTemporal`, `model` (old readers ignore them).
- Held-out set changed: v2 = the 1279 first-pass clips + 129 new FSD50K eval clips (1408). The shipped v1 head and GRU were re-scored on both sets. Clean clip macro-F1 (v2): v1 head 0.481, v1 GRU 0.439, new head 0.496, new CRNN 0.526; stage/room version: 0.269, 0.242, 0.292, 0.329.
- Ships: the CRNN (best held-out macro-F1, clean and noisy). Trade-off stated in the card: it toggles more (7.2/min vs 5.1 new head, 3.7 v1 on spliced clean streams) and gives 61 (clean) / 93 (stage) false alarms per hour on non-target audio vs 64 / 55 for the new head.
- Thresholds: chosen on val (clean + room versions), then each alert class raised until val non-target clips (speech, music, laughter, clapping) give <= 2 alarms/h or the threshold hits 0.95. Training ran with 12/15 epochs and 3 torch threads because the CPU was shared.
