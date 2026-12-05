const HALF_TAPS = 16;

function kernel(x: number, cutoff: number): number {
  if (Math.abs(x) >= HALF_TAPS) return 0;
  const w = 0.42 + 0.5 * Math.cos((Math.PI * x) / HALF_TAPS) + 0.08 * Math.cos((2 * Math.PI * x) / HALF_TAPS);
  const t = Math.PI * x * cutoff;
  return cutoff * (x === 0 ? 1 : Math.sin(t) / t) * w;
}

export class StreamingResampler {
  private readonly ratio: number;
  private readonly cutoff: number;
  private hist = new Float32Array(0);
  private pos = 0;

  constructor(readonly inRate: number, readonly outRate = 16000) {
    this.ratio = inRate / outRate;
    this.cutoff = Math.min(1, outRate / inRate) * 0.95;
  }

  push(chunk: Float32Array): Float32Array {
    if (this.inRate === this.outRate) return chunk.slice();
    const buf = new Float32Array(this.hist.length + chunk.length);
    buf.set(this.hist);
    buf.set(chunk, this.hist.length);
    const out: number[] = [];
    while (this.pos + HALF_TAPS < buf.length) {
      const center = Math.floor(this.pos);
      const frac = this.pos - center;
      let s = 0;
      for (let k = -HALF_TAPS + 1; k <= HALF_TAPS; k++) {
        const i = center + k;
        if (i >= 0 && i < buf.length) s += buf[i] * kernel(k - frac, this.cutoff);
      }
      out.push(s);
      this.pos += this.ratio;
    }
    const keepFrom = Math.max(0, Math.floor(this.pos) - HALF_TAPS);
    this.hist = buf.slice(keepFrom);
    this.pos -= keepFrom;
    return Float32Array.from(out);
  }

  flush(): Float32Array {
    return this.push(new Float32Array(HALF_TAPS * 2 + Math.ceil(this.ratio)));
  }
}

export function resampleTo16k(x: Float32Array, rate: number): Float32Array {
  if (rate === 16000) return x;
  const r = new StreamingResampler(rate, 16000);
  const a = r.push(x);
  const b = r.flush();
  const n = Math.round((x.length * 16000) / rate);
  const out = new Float32Array(n);
  out.set(a.subarray(0, n));
  if (a.length < n) out.set(b.subarray(0, n - a.length), a.length);
  return out;
}
