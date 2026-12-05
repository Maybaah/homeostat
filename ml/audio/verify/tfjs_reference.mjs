import * as tf from "@tensorflow/tfjs";
import fs from "node:fs";
import path from "node:path";

const dir = "../tfjs_yamnet";
const mj = JSON.parse(fs.readFileSync(path.join(dir, "model.json"), "utf8"));
const specs = mj.weightsManifest.flatMap((g) => g.weights);
const bufs = mj.weightsManifest.flatMap((g) => g.paths.map((p) => fs.readFileSync(path.join(dir, p))));
const all = Buffer.concat(bufs);
const model = await tf.loadGraphModel(tf.io.fromMemory({ modelTopology: mj.modelTopology, weightSpecs: specs, weightData: all.buffer.slice(all.byteOffset, all.byteOffset + all.byteLength), format: mj.format, generatedBy: mj.generatedBy, convertedBy: mj.convertedBy }));

function readF32Wav(file) {
  const b = fs.readFileSync(file);
  let o = 12;
  while (o < b.length) {
    const id = b.toString("ascii", o, o + 4);
    const size = b.readUInt32LE(o + 4);
    if (id === "data") return new Float32Array(b.buffer.slice(b.byteOffset + o + 8, b.byteOffset + o + 8 + size));
    o += 8 + size + (size % 2);
  }
}

const ref = JSON.parse(fs.readFileSync("py_ref.json", "utf8"));
const cos = (a, b) => { let d = 0, na = 0, nb = 0; for (let i = 0; i < a.length; i++) { d += a[i] * b[i]; na += a[i] ** 2; nb += b[i] ** 2; } return d / Math.sqrt(na * nb); };
for (const [fn, r] of Object.entries(ref)) {
  const x = readF32Wav(fn);
  const outs = model.execute(tf.tensor1d(x));
  const arrs = await Promise.all((Array.isArray(outs) ? outs : [outs]).map((t) => t.array()));
  const shapes = (Array.isArray(outs) ? outs : [outs]).map((t) => t.shape);
  const emb = arrs.find((a, i) => shapes[i][1] === 1024);
  const sc = arrs.find((a, i) => shapes[i][1] === 521);
  const spec = arrs.find((a, i) => shapes[i][1] === 64);
  const n = Math.min(emb.length, r.emb.length);
  const cs = [];
  for (let i = 0; i < n; i++) cs.push(cos(emb[i], r.emb[i]));
  let maxSc = 0;
  for (let i = 0; i < n; i++) for (let j = 0; j < 521; j++) maxSc = Math.max(maxSc, Math.abs(sc[i][j] - r.scores[i][j]));
  let maxSpec = 0;
  for (let i = 0; i < 5; i++) for (let j = 0; j < 64; j++) maxSpec = Math.max(maxSpec, Math.abs(spec[i][j] - r.logmel0[i][j]));
  console.log(fn, "shapes", JSON.stringify(shapes), "pyPatches", r.emb.length, "minCos", Math.min(...cs).toFixed(6), "maxScoreDiff", maxSc.toExponential(2), "maxLogmelDiff", maxSpec.toExponential(2));
}
