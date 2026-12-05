# Audio library ("home that hears")

npm packages the UI agent must install in `frontend/`:

- `onnxruntime-web@1.31.1` exactly (dependency; the library imports `onnxruntime-web/wasm`, and the wasm binary in `public/models/audio/ort/` is from this version)
- `tsx` (devDependency; only to run the Node test)

Framework-agnostic TypeScript. Everything runs in the tab: microphone -> AudioWorklet -> 16 kHz streaming resampler ->
log-mel (same math as `ml/audio/features.py`) -> YAMNet (ONNX) -> embedding + AudioSet top-k -> home-event head + GRU
smoother -> thresholds and hysteresis -> detections. Raw audio never leaves the tab and the library makes no network
call except fetching its own model files; posting an event to the engine is the caller's job.

Model files are self-hosted in `frontend/public/models/audio/` (YAMNet 15 MB, head, GRU, thresholds, class names, ORT
wasm in `ort/`). Nothing is fetched from a CDN.

## API

```ts
import { createAudioEngine } from "@/lib/audio";

const audio = createAudioEngine();            // options: modelBaseUrl ("/models/audio/"), wasmPaths, topK, temporal, timelineMs
await audio.load();                           // optional; every method loads lazily
audio.on("logmel", ({ frame, index, t }) => drawColumn(frame));   // 64 log-mel bands every 10 ms, for a spectrogram
audio.on("frame", (f) => show(f));            // every 0.48 s: { t, label, classId, homeEvent, confidence, probs, topK, embedding, speech, fewShot?, fridgeAnomaly? }
audio.on("speech", ({ t }) => showIgnored()); // speech windows are flagged and dropped (no embedding, no top-k, no event)
audio.on("detection", (d) => {                // rising edge after thresholds + hysteresis
  // d = { id, label, classId, homeEvent, confidence, topK, t, at, fewShot?, experimental? }
  fetch("/engine/audio/event", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ label: d.fewShot ? d.label : d.classId, confidence: d.confidence, room, topk: d.topK, fewShot: d.fewShot }),
  });
});
audio.on("detectionEnd", (entry) => {});
await audio.startMicrophone();                // asks for the mic; echo cancellation, noise suppression and AGC are off
audio.stop();

await audio.analyze(wavArrayBuffer);          // WAV bytes or Float32Array (16 kHz unless a rate is passed); returns { frames, detections }
await audio.playSample("/audio-samples/running_water_1.wav"); // plays it and feeds it through the live path in real time

const clip = await audio.recordClip(3000);    // 3 s from the running microphone (for teach)
await audio.teach("cat flap", [c1, c2, c3, c4, c5]); // >= 3 clips, 5 recommended; prototype persisted in IndexedDB
await audio.forget("cat flap");
audio.prototypes();

await audio.calibrateFridge();                // experimental: learn your fridge's hum profile (last seconds of mic, or clips)
audio.getTimeline();                          // detections of the last 5 minutes
audio.classes();                              // [{ id, label, homeEvent }]
audio.reset();
```

`homeEvent` values match `shared/src/engine/audio.ts` (`leak`, `drip`, `kettle`, `door`, `fall`, `washing`,
`washing_done`, `fridge`, `fridge_anomaly`, `glass`, `smoke`, `speech`, `other`) plus `custom` for taught sounds
(send them with `fewShot: true`). Labels are honest about what the model can tell: `smoke_alarm` is "alarm beeping
(smoke alarm?)", `washing_done` is "appliance beep (washing machine finished?)". The fridge anomaly is experimental.

The spectrogram (`logmel`) is emitted for every 10 ms frame before the speech decision; it never leaves the page.

## Vite

The library sets `ort.env.wasm.wasmPaths = "/models/audio/ort/"`, so no Vite config is needed. If Vite's dependency
pre-bundling complains about `onnxruntime-web`, add `optimizeDeps: { exclude: ["onnxruntime-web"] }`.

## Tests

From the repo root (needs `onnxruntime-web` and `tsx` installed in `frontend/`):

```
npx tsx frontend/src/lib/audio/test/pipeline.test.ts
```

It checks log-mel parity with numpy, YAMNet embedding parity with Python (cosine > 0.99), that every demo clip in
`frontend/public/audio-samples/` yields the same detections as the Python pipeline, speech dropping, teach/forget and the
timeline. `bash ml/audio/test_all.sh` runs this plus the Python tests.

## Demo clips and honesty

`frontend/public/audio-samples/manifest.json` lists 28 clips (3 each for running water, dripping, kettle, door slam,
impact, glass break, alarm, washing machine; 2 appliance beeps; 2 speech clips that must be dropped) with the labels the
pipeline produces and Freesound attribution (`LICENSES.md`). They were chosen among held-out clips the model gets right,
so they show the happy path. Real held-out metrics (clip macro-F1 0.48, per-class F1 from 0.28 for appliance beep to
0.76 for glass break; fridge hum has too little data, F1 0) are in `engine/artifacts/audio/card.json` and
`GET /engine/audio/card`; show them on the model card, not invented numbers. There is no fridge demo clip.
