# Blockers: Senses and Hears views

- Audio library default `wasmPaths` ("/models/audio/ort/") fails under the Vite dev server: ONNX Runtime imports `ort-wasm-simd-threaded.mjs` dynamically, Vite rewrites the root-relative URL to `?import` and answers 500 for a file in `public/`. Worked around in `views/hears/audioSession.ts` by passing an absolute URL (`new URL("/models/audio/ort/", location.origin)`). The library itself is unchanged; its owner may want the same default.
- The twin does not send audio or a spectrogram for its sound events (`/engine/audio/twin-clips` lists clip ids and results only), so the Senses sound lane can only show a bundled example clip of the same class, labelled as such.
- A person placed by drag is reported by the twin as walking, so the breathing trace does not appear right after a drag; it appears when the twin splices a still-person recording (sitting, lying). Verified by `POST /engine/csi/infer` with `intel:sitting`: 26 bpm with a dataset badge.
- The replay fixture has no presence card and no audio events, so the accuracy table and the sound lane are empty states in replay.
- Seen while checking, not mine: `frontend/src/views/metabolism/sankeyLayout.ts(153)` failed `tsc` at the time of my last run (property `layer` on `SankeyNode`).
