"""Stage/room simulation: synthetic room impulse response, laptop-microphone band-limit, domestic noise at an SNR, gain."""

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 16000


def synthetic_rir(rng, rt60):
    n = int(SR * min(1.2 * rt60, 1.0))
    t = np.arange(n) / SR
    tail = rng.standard_normal(n) * np.exp(-6.9 * t / rt60)
    tail[: int(0.002 * SR)] = 0.0
    drr_db = rng.uniform(-3, 8)
    tail *= 10 ** (-drr_db / 20) / (np.sqrt(np.sum(tail ** 2)) + 1e-9)
    h = np.zeros(n, np.float64)
    h[0] = 1.0
    return (h + tail).astype(np.float32)


def band_limit(x, rng):
    lo = rng.uniform(100, 300)
    hi = rng.uniform(5000, 7500)
    sos = butter(4, [lo, hi], btype="bandpass", fs=SR, output="sos")
    return sosfilt(sos, x).astype(np.float32)


def active_power(x):
    f = len(x) // 1600
    if f < 2:
        return float(np.mean(x ** 2)) + 1e-10
    p = np.mean(x[: f * 1600].reshape(f, 1600) ** 2, axis=1)
    return float(np.mean(np.sort(p)[-max(1, f // 4):])) + 1e-10


def stage(x, rng, noise_pool, snr=(0.0, 20.0)):
    """Far-field laptop microphone in a noisy room: reverb, band-limit, background noise, gain."""
    x = x.astype(np.float32)
    rt60 = rng.uniform(0.2, 0.9)
    y = fftconvolve(x, synthetic_rir(rng, rt60))[: len(x)].astype(np.float32)
    y *= np.sqrt(active_power(x) / active_power(y))
    if noise_pool:
        bg = noise_pool[rng.integers(len(noise_pool))]
        if len(bg) < len(y):
            bg = np.tile(bg, int(np.ceil(len(y) / len(bg))))
        s = rng.integers(0, len(bg) - len(y) + 1)
        bg = bg[s:s + len(y)]
        db = rng.uniform(*snr)
        y = y + bg * np.sqrt(active_power(y) / (np.mean(bg ** 2) + 1e-10) / 10 ** (db / 10))
    y = band_limit(y, rng)
    y += rng.standard_normal(len(y)).astype(np.float32) * 10 ** (rng.uniform(-70, -55) / 20)
    gain = 10 ** (rng.uniform(-20, 0) / 20)
    peak = np.max(np.abs(y)) + 1e-9
    gain = min(gain, 0.99 / peak)
    return (y * gain).astype(np.float32)
