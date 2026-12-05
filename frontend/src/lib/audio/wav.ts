import { resampleTo16k } from "./resample";

export type DecodedAudio = { samples: Float32Array; sampleRate: number };

export function decodeWav(input: ArrayBuffer | Uint8Array): DecodedAudio {
  const bytes = input instanceof Uint8Array ? input : new Uint8Array(input);
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const tag = (o: number) => String.fromCharCode(bytes[o], bytes[o + 1], bytes[o + 2], bytes[o + 3]);
  if (tag(0) !== "RIFF" || tag(8) !== "WAVE") throw new Error("not a RIFF/WAVE file");
  let fmt = 0;
  let channels = 1;
  let rate = 16000;
  let bits = 16;
  let o = 12;
  while (o + 8 <= bytes.length) {
    const id = tag(o);
    const size = v.getUint32(o + 4, true);
    const body = o + 8;
    if (id === "fmt ") {
      fmt = v.getUint16(body, true);
      channels = v.getUint16(body + 2, true);
      rate = v.getUint32(body + 4, true);
      bits = v.getUint16(body + 14, true);
      if (fmt === 0xfffe) fmt = v.getUint16(body + 24, true);
    } else if (id === "data") {
      const frameBytes = (bits / 8) * channels;
      const n = Math.floor(Math.min(size, bytes.length - body) / frameBytes);
      const out = new Float32Array(n);
      for (let i = 0; i < n; i++) {
        let s = 0;
        for (let c = 0; c < channels; c++) {
          const p = body + i * frameBytes + (c * bits) / 8;
          if (fmt === 3 && bits === 32) s += v.getFloat32(p, true);
          else if (bits === 16) s += v.getInt16(p, true) / 32768;
          else if (bits === 24) s += ((v.getUint8(p) | (v.getUint8(p + 1) << 8) | (v.getInt8(p + 2) << 16)) / 8388608);
          else if (bits === 32) s += v.getInt32(p, true) / 2147483648;
          else if (bits === 8) s += (v.getUint8(p) - 128) / 128;
          else throw new Error(`unsupported WAV format ${fmt}/${bits}`);
        }
        out[i] = s / channels;
      }
      return { samples: out, sampleRate: rate };
    }
    o = body + size + (size % 2);
  }
  throw new Error("WAV has no data chunk");
}

export function wavTo16k(input: ArrayBuffer | Uint8Array): Float32Array {
  const { samples, sampleRate } = decodeWav(input);
  return resampleTo16k(samples, sampleRate);
}
