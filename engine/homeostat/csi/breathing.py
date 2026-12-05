from dataclasses import dataclass

import numpy as np
from scipy import signal

BAND_HZ = (0.1, 0.5)
FS_HZ = 10.0


@dataclass
class BreathingEstimate:
    bpm: float
    confidence: float
    prominence: float
    trace: np.ndarray
    fs_hz: float


def resample_uniform(amp: np.ndarray, t_s: np.ndarray, fs: float = FS_HZ) -> np.ndarray:
    grid = np.arange(t_s[0], t_s[-1], 1.0 / fs)
    return np.stack([np.interp(grid, t_s, row) for row in amp])


def confidence_from_prominence(prominence: float) -> float:
    return float(np.clip((np.log10(max(prominence, 1e-9)) - 0.3) / 0.9, 0.0, 1.0))


def estimate(amp: np.ndarray, fs: float = FS_HZ, band: tuple[float, float] = BAND_HZ) -> BreathingEstimate:
    """amp: [subcarriers, time] amplitude sampled uniformly at fs."""
    x = np.asarray(amp, dtype=np.float64)
    x = x / (np.abs(x).mean(axis=1, keepdims=True) + 1e-9)
    x = signal.detrend(x, axis=1)
    sos = signal.butter(2, band, btype="bandpass", fs=fs, output="sos")
    pad = min(x.shape[1] - 1, int(3 * fs / band[0]))
    y = signal.sosfiltfilt(sos, x, axis=1, padlen=pad)
    y = y - y.mean(axis=1, keepdims=True)
    _, _, vt = np.linalg.svd(y, full_matrices=False)
    comp = vt[0]
    n = len(comp)
    nfft = max(4096, 1 << int(np.ceil(np.log2(n * 8))))
    spec = np.abs(np.fft.rfft(comp * np.hanning(n), nfft)) ** 2
    freqs = np.fft.rfftfreq(nfft, 1.0 / fs)
    inband = (freqs >= band[0]) & (freqs <= band[1])
    f_in, p_in = freqs[inband], spec[inband]
    k = int(np.argmax(p_in))
    f_peak = float(f_in[k])
    away = np.abs(f_in - f_peak) > max(0.03, 2.0 / (n / fs))
    floor = float(np.mean(p_in[away])) if away.any() else float(np.mean(p_in))
    prominence = float(p_in[k] / (floor + 1e-12))
    trace = comp / (np.abs(comp).max() + 1e-12)
    return BreathingEstimate(
        bpm=f_peak * 60.0,
        confidence=confidence_from_prominence(prominence),
        prominence=prominence,
        trace=trace,
        fs_hz=fs,
    )
