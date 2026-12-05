import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createAudioEngine } from "../engine";
import { cosine, memoryStore } from "../fewshot";
import { logMel, padWaveform, waveformToPatches } from "../features";
import { wavTo16k } from "../wav";

const here = path.dirname(fileURLToPath(import.meta.url));
const pub = path.resolve(here, "../../../../public");
const models = path.join(pub, "models", "audio") + path.sep;
const samples = path.join(pub, "audio-samples");

type ManifestClip = { file: string; classId: string; expected: string[]; expectedSpeechOnly: boolean };
type Parity = { clips: { file: string; logmel: number[][]; embeddings: number[][] }[] };

let failures = 0;
const check = (ok: boolean, msg: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${msg}`);
  if (!ok) failures++;
};

const engine = createAudioEngine({
  modelBaseUrl: models,
  fetchBytes: async (url) => {
    const b = await readFile(url);
    return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer;
  },
  store: memoryStore(),
});
await engine.load();

const parity: Parity = JSON.parse(await readFile(path.join(here, "fixtures", "parity.json"), "utf8"));
for (const c of parity.clips) {
  const x = wavTo16k(await readFile(path.join(samples, c.file)));
  const lm = logMel(padWaveform(x));
  let maxDiff = 0;
  c.logmel.forEach((row, i) => row.forEach((v, j) => (maxDiff = Math.max(maxDiff, Math.abs(v - lm[i][j])))));
  check(maxDiff < 1e-3, `${c.file}: log-mel matches numpy (max abs diff ${maxDiff.toExponential(2)})`);
  const patches = waveformToPatches(x);
  const res = await engine.analyze(x);
  check(patches.length === res.frames.length, `${c.file}: ${patches.length} patches -> ${res.frames.length} frames`);
}

const ort = await import("onnxruntime-web/wasm");
const yamnet = await ort.InferenceSession.create(await readFile(path.join(models, "yamnet.onnx")));
for (const c of parity.clips) {
  const x = wavTo16k(await readFile(path.join(samples, c.file)));
  const patches = waveformToPatches(x).slice(0, c.embeddings.length);
  const flat = new Float32Array(patches.length * 96 * 64);
  patches.forEach((p, i) => flat.set(p, i * 96 * 64));
  const out = await yamnet.run({ patches: new ort.Tensor("float32", flat, [patches.length, 96, 64]) });
  const emb = out.embeddings.data as Float32Array;
  const cs = c.embeddings.map((e, i) => cosine(e, emb.subarray(i * 1024, (i + 1) * 1024)));
  const minCos = Math.min(...cs);
  check(minCos > 0.99, `${c.file}: browser vs Python YAMNet embedding cosine min ${minCos.toFixed(6)} over ${cs.length} windows`);
}

const manifest: { clips: ManifestClip[] } = JSON.parse(await readFile(path.join(samples, "manifest.json"), "utf8"));
let correct = 0;
for (const c of manifest.clips) {
  const res = await engine.analyze(await readFile(path.join(samples, c.file)));
  const got = res.detections.filter((d) => !d.fewShot && d.homeEvent !== "fridge_anomaly").map((d) => d.classId);
  if (c.expectedSpeechOnly) {
    const ok = got.length === 0 && res.frames.every((f) => f.speech && f.topK.length === 0 && !f.embedding);
    check(ok, `${c.file}: speech frames flagged and dropped (${res.frames.length} frames, ${got.length} detections)`);
    if (ok) correct++;
    continue;
  }
  const same = JSON.stringify(got) === JSON.stringify(c.expected);
  check(same, `${c.file}: detections ${JSON.stringify(got)} == Python ${JSON.stringify(c.expected)}`);
  if (got.includes(c.classId)) correct++;
}
console.log(`demo clips with the expected label: ${correct}/${manifest.clips.length}`);

const byClass = (id: string) => manifest.clips.filter((c) => c.classId === id).map((c) => c.file);
const teachFiles = byClass("dripping").concat(byClass("running_water")).slice(0, 3);
const clips = await Promise.all(teachFiles.map((f) => readFile(path.join(samples, f))));
const proto = await engine.teach("my sound", clips, { threshold: 0.6 });
check(proto.examples === 3 && proto.vector.length === 1024, `teach() built a prototype from ${proto.examples} clips`);
const again = await engine.analyze(clips[0]);
check(again.detections.some((d) => d.fewShot && d.label === "my sound"), "taught sound is detected on one of its examples");
await engine.forget("my sound");
const after = await engine.analyze(clips[0]);
check(!after.detections.some((d) => d.fewShot) && engine.prototypes().length === 0, "forget() removes the prototype");
check(engine.getTimeline().length > 0, `timeline holds ${engine.getTimeline().length} recent detections`);

if (failures) {
  console.error(`${failures} check(s) failed`);
  process.exit(1);
}
console.log("all browser pipeline checks passed");
