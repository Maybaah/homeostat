import * as ort from "onnxruntime-web/wasm";
import { MEL_BANDS, PATCH_FRAMES } from "./features";
import type { ThresholdsFile } from "./types";

export type LoadedModels = {
  yamnet: ort.InferenceSession;
  head: ort.InferenceSession;
  temporal: ort.InferenceSession | null;
  audiosetNames: string[];
  thresholds: ThresholdsFile;
};

export const TEMPORAL_STATE = 64;

export async function loadModels(
  base: string,
  fetchBytes: (url: string) => Promise<ArrayBuffer>,
  wasmPaths: string | undefined,
  wantTemporal: boolean,
): Promise<LoadedModels> {
  if (wasmPaths) ort.env.wasm.wasmPaths = wasmPaths;
  ort.env.wasm.numThreads = 1;
  const json = async <T>(name: string) => JSON.parse(new TextDecoder().decode(await fetchBytes(base + name))) as T;
  const session = async (name: string) =>
    ort.InferenceSession.create(new Uint8Array(await fetchBytes(base + name)), { executionProviders: ["wasm"] });
  const [yamnet, head, temporal, audiosetNames, thresholds] = await Promise.all([
    session("yamnet.onnx"),
    session("home_head.onnx"),
    wantTemporal ? session("home_temporal.onnx") : Promise.resolve(null),
    json<string[]>("yamnet_classes.json"),
    json<ThresholdsFile>("thresholds.json"),
  ]);
  return { yamnet, head, temporal, audiosetNames, thresholds };
}

export async function runYamnet(m: LoadedModels, patches: Float32Array[]) {
  const n = patches.length;
  const data = new Float32Array(n * PATCH_FRAMES * MEL_BANDS);
  patches.forEach((p, i) => data.set(p, i * PATCH_FRAMES * MEL_BANDS));
  const out = await m.yamnet.run({ patches: new ort.Tensor("float32", data, [n, PATCH_FRAMES, MEL_BANDS]) });
  const scores = out.scores.data as Float32Array;
  const emb = out.embeddings.data as Float32Array;
  return Array.from({ length: n }, (_, i) => ({
    scores: scores.slice(i * 521, (i + 1) * 521),
    embedding: emb.slice(i * 1024, (i + 1) * 1024),
  }));
}

export async function runHead(m: LoadedModels, embedding: Float32Array): Promise<Float32Array> {
  const out = await m.head.run({ embeddings: new ort.Tensor("float32", embedding, [1, 1024]) });
  return (out.probs.data as Float32Array).slice();
}

export async function runTemporal(m: LoadedModels, embedding: Float32Array, state: Float32Array) {
  const out = await m.temporal!.run({
    embedding: new ort.Tensor("float32", embedding, [1, 1024]),
    state: new ort.Tensor("float32", state, [1, 1, state.length]),
  });
  return { probs: (out.probs.data as Float32Array).slice(), state: (out.state_out.data as Float32Array).slice() };
}
