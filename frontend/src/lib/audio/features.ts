export const SAMPLE_RATE = 16000;
export const WIN = 400;
export const HOP = 160;
export const NFFT = 512;
export const MEL_BANDS = 64;
export const PATCH_FRAMES = 96;
export const PATCH_HOP = 48;
export const MIN_SAMPLES = 15600;
export const HOP_SAMPLES = 7680;
const MEL_MIN = 125;
const MEL_MAX = 7500;
const LOG_OFFSET = 0.001;
const BINS = NFFT / 2 + 1;

const hzToMel = (hz: number) => 1127.0 * Math.log1p(hz / 700.0);

function buildMel(): Float32Array {
  const w = new Float32Array(BINS * MEL_BANDS);
  const lo = hzToMel(MEL_MIN);
  const hi = hzToMel(MEL_MAX);
  const edges = new Float64Array(MEL_BANDS + 2);
  for (let i = 0; i < edges.length; i++) edges[i] = lo + ((hi - lo) * i) / (MEL_BANDS + 1);
  for (let b = 1; b < BINS; b++) {
    const m = hzToMel(((SAMPLE_RATE / 2) * b) / (BINS - 1));
    for (let j = 0; j < MEL_BANDS; j++) {
      const l = edges[j];
      const c = edges[j + 1];
      const u = edges[j + 2];
      w[b * MEL_BANDS + j] = Math.max(0, Math.min((m - l) / (c - l), (u - m) / (u - c)));
    }
  }
  return w;
}

const MEL = buildMel();
const HANN = new Float32Array(WIN).map((_, n) => 0.5 - 0.5 * Math.cos((2 * Math.PI * n) / WIN));
const COS = new Float64Array(NFFT / 2).map((_, k) => Math.cos((-2 * Math.PI * k) / NFFT));
const SIN = new Float64Array(NFFT / 2).map((_, k) => Math.sin((-2 * Math.PI * k) / NFFT));
const REV = (() => {
  const r = new Uint16Array(NFFT);
  const bits = Math.log2(NFFT);
  for (let i = 0; i < NFFT; i++) {
    let x = i;
    let y = 0;
    for (let b = 0; b < bits; b++) {
      y = (y << 1) | (x & 1);
      x >>= 1;
    }
    r[i] = y;
  }
  return r;
})();

const re = new Float64Array(NFFT);
const im = new Float64Array(NFFT);
const mag = new Float64Array(BINS);

function fftMagnitude(frame: Float32Array) {
  for (let i = 0; i < NFFT; i++) {
    re[REV[i]] = i < WIN ? frame[i] : 0;
    im[REV[i]] = 0;
  }
  for (let size = 2; size <= NFFT; size <<= 1) {
    const half = size >> 1;
    const step = NFFT / size;
    for (let start = 0; start < NFFT; start += size) {
      for (let k = 0; k < half; k++) {
        const wr = COS[k * step];
        const wi = SIN[k * step];
        const a = start + k;
        const b = a + half;
        const tr = re[b] * wr - im[b] * wi;
        const ti = re[b] * wi + im[b] * wr;
        re[b] = re[a] - tr;
        im[b] = im[a] - ti;
        re[a] += tr;
        im[a] += ti;
      }
    }
  }
  for (let k = 0; k < BINS; k++) mag[k] = Math.hypot(re[k], im[k]);
}

const frameBuf = new Float32Array(WIN);

export function logMelFrame(x: Float32Array, offset: number, out: Float32Array = new Float32Array(MEL_BANDS)): Float32Array {
  for (let i = 0; i < WIN; i++) frameBuf[i] = Math.fround(x[offset + i] * HANN[i]);
  fftMagnitude(frameBuf);
  for (let j = 0; j < MEL_BANDS; j++) {
    let s = 0;
    for (let b = 1; b < BINS; b++) s += mag[b] * MEL[b * MEL_BANDS + j];
    out[j] = Math.log(s + LOG_OFFSET);
  }
  return out;
}

export function padWaveform(x: Float32Array): Float32Array {
  let pad = Math.max(0, MIN_SAMPLES - x.length);
  const n = Math.max(x.length, MIN_SAMPLES);
  const after = n - MIN_SAMPLES;
  const hops = Math.ceil(after / HOP_SAMPLES);
  pad += HOP_SAMPLES * hops - after;
  const out = new Float32Array(x.length + pad);
  out.set(x);
  return out;
}

export function logMel(x: Float32Array): Float32Array[] {
  if (x.length < WIN) return [];
  const n = 1 + Math.floor((x.length - WIN) / HOP);
  const frames: Float32Array[] = [];
  for (let i = 0; i < n; i++) frames.push(logMelFrame(x, i * HOP));
  return frames;
}

export function patchesFromFrames(frames: Float32Array[]): Float32Array[] {
  if (frames.length < PATCH_FRAMES) return [];
  const n = 1 + Math.floor((frames.length - PATCH_FRAMES) / PATCH_HOP);
  const out: Float32Array[] = [];
  for (let p = 0; p < n; p++) out.push(stackPatch(frames, p * PATCH_HOP));
  return out;
}

export function stackPatch(frames: Float32Array[], start: number): Float32Array {
  const patch = new Float32Array(PATCH_FRAMES * MEL_BANDS);
  for (let i = 0; i < PATCH_FRAMES; i++) patch.set(frames[start + i], i * MEL_BANDS);
  return patch;
}

export function waveformToPatches(x: Float32Array): Float32Array[] {
  return patchesFromFrames(logMel(padWaveform(x)));
}

export function rmsDb(x: Float32Array, start = 0, end = x.length): number {
  let s = 0;
  for (let i = start; i < end; i++) s += x[i] * x[i];
  return 10 * Math.log10(s / Math.max(1, end - start) + 1e-12);
}

export class LogMelStream {
  private buf = new Float32Array(SAMPLE_RATE * 4);
  private len = 0;
  private consumed = 0;
  readonly frames: Float32Array[] = [];
  readonly frameRms: number[] = [];
  framesEmitted = 0;

  push(chunk: Float32Array, onFrame?: (frame: Float32Array, index: number) => void) {
    if (this.len + chunk.length > this.buf.length) {
      const next = new Float32Array(Math.max(this.buf.length * 2, this.len + chunk.length));
      next.set(this.buf.subarray(0, this.len));
      this.buf = next;
    }
    this.buf.set(chunk, this.len);
    this.len += chunk.length;
    let off = 0;
    while (off + WIN <= this.len) {
      const f = logMelFrame(this.buf, off);
      let s = 0;
      for (let i = off; i < off + HOP; i++) s += this.buf[i] * this.buf[i];
      this.frames.push(f);
      this.frameRms.push(s / HOP);
      onFrame?.(f, this.framesEmitted);
      this.framesEmitted++;
      off += HOP;
    }
    if (off > 0) {
      this.buf.copyWithin(0, off, this.len);
      this.len -= off;
      this.consumed += off;
    }
  }

  trim(keep: number) {
    const drop = this.frames.length - keep;
    if (drop > 0) {
      this.frames.splice(0, drop);
      this.frameRms.splice(0, drop);
    }
  }

  reset() {
    this.len = 0;
    this.consumed = 0;
    this.frames.length = 0;
    this.frameRms.length = 0;
    this.framesEmitted = 0;
  }
}
