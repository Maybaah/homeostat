import { interpolateLab } from "d3-interpolate";

function channels(color: string): [number, number, number] {
  const hex = /^#([0-9a-f]{6})$/i.exec(color.trim());
  if (hex) {
    const n = parseInt(hex[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  const rgb = /rgba?\(([^)]+)\)/.exec(color);
  if (rgb) {
    const [r, g, b] = rgb[1].split(/[,\s/]+/).map(Number);
    return [r, g, b];
  }
  return [128, 128, 128];
}

/** 256 packed ABGR colours: the well colour up to the domain hue, then towards ink for the top 30%. */
export function buildRamp(well: string, hue: string, ink: string): Uint32Array {
  const lower = interpolateLab(well, hue);
  const upper = interpolateLab(hue, interpolateLab(hue, ink)(0.6));
  const ramp = new Uint32Array(256);
  for (let i = 0; i < 256; i += 1) {
    const t = i / 255;
    const [r, g, b] = channels(t < 0.7 ? lower(t / 0.7) : upper((t - 0.7) / 0.3));
    ramp[i] = (255 << 24) | (b << 16) | (g << 8) | r;
  }
  return ramp;
}

export function rampStops(hue: string): string[] {
  return [0.1, 0.3, 0.5, 0.7, 0.85, 1].map((t) =>
    t <= 0.7 ? `color-mix(in lab, ${hue} ${(t / 0.7) * 100}%, var(--well))` : `color-mix(in lab, var(--ink) ${((t - 0.7) / 0.3) * 60}%, ${hue})`,
  );
}
