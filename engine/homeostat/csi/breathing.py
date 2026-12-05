from dataclasses import dataclass

import numpy as np
from scipy import ndimage, signal

BAND_HZ = (0.1, 0.5)
PHASE_BAND_HZ = (0.05, 0.7)
LEGACY_BAND_HZ = BAND_HZ
FS_HZ = 10.0
TOP_K = 10
HARMONIC_RATIO = 0.0
CONFIDENCE_THRESHOLD = 0.5


@dataclass
class BreathingEstimate:
    bpm: float
    confidence: float
    prominence: float
    trace: np.ndarray
    fs_hz: float
    periodicity: float = 0.0


def resample_uniform(amp: np.ndarray, t_s: np.ndarray, fs: float = FS_HZ) -> np.ndarray:
    grid = np.arange(t_s[0], t_s[-1], 1.0 / fs)
    return np.stack([np.interp(grid, t_s, row) for row in amp])


def resample_antialiased(x: np.ndarray, t_s: np.ndarray, fs: float = FS_HZ) -> np.ndarray:
    """Irregular packets -> uniform fs: interpolate at the native mean rate, low-pass below fs/2, then
    interpolate to fs."""
    t = np.asarray(t_s, np.float64)
    keep = np.concatenate([[True], np.diff(t) > 1e-6])
    t, x = t[keep], np.asarray(x, np.float64)[:, keep]
    native = (len(t) - 1) / max(t[-1] - t[0], 1e-9)
    if native > 1.25 * fs:
        fine = np.arange(t[0], t[-1], 1.0 / native)
        xf = np.stack([np.interp(fine, t, row) for row in x])
        sos = signal.butter(4, 0.4 * fs, btype="low", fs=native, output="sos")
        x, t = signal.sosfiltfilt(sos, xf, axis=1), fine
    return resample_uniform(x, t, fs)


def conj_phase(csi: np.ndarray) -> np.ndarray:
    """csi: complex [time, rx, ...]; phase of conjugate products between receive antennas, unwrapped in time,
    as [channels, time]. The product cancels the oscillator offsets that are common to all antennas."""
    c = np.asarray(csi)
    n, rx = c.shape[0], c.shape[1]
    out = [
        np.unwrap(np.angle(c[:, a] * np.conj(c[:, b])), axis=0).reshape(n, -1).T
        for a in range(rx)
        for b in range(a + 1, rx)
    ]
    return np.concatenate(out) if out else np.zeros((0, n))


def hampel(x: np.ndarray, half: int = 5, n_sigma: float = 3.0) -> np.ndarray:
    med = ndimage.median_filter(x, size=(1, 2 * half + 1), mode="nearest")
    dev = np.abs(x - med)
    mad = 1.4826 * ndimage.median_filter(dev, size=(1, 2 * half + 1), mode="nearest")
    return np.where(dev > n_sigma * mad + 1e-12, med, x)


def confidence_from_prominence(prominence: float) -> float:
    return float(np.clip((np.log10(max(prominence, 1e-9)) - 0.3) / 0.9, 0.0, 1.0))


def estimate_rate(
    x: np.ndarray,
    fs: float = FS_HZ,
    band: tuple[float, float] = PHASE_BAND_HZ,
    top_k: int = TOP_K,
    harmonic_ratio: float = HARMONIC_RATIO,
) -> BreathingEstimate:
    """x: [channels, time] uniformly sampled at fs (amplitude or antenna phase difference).
    Hampel + detrend + unit variance per channel; channels ranked by periodicity (power within one resolution
    bin of their in-band peak over their in-band power); the top-k normalised spectra are averaged; parabolic
    peak interpolation; a peak whose half frequency carries at least harmonic_ratio of its power is taken as
    the second harmonic. Confidence is the periodicity of the combined spectrum."""
    x = np.asarray(x, np.float64)
    x = x[np.std(x, axis=1) > 1e-9]
    n = x.shape[1] if x.ndim == 2 else 0
    if len(x) == 0 or n < 8:
        return BreathingEstimate(0.0, 0.0, 0.0, np.zeros(n), fs, 0.0)
    x = signal.detrend(hampel(x), axis=1)
    x = x / (x.std(axis=1, keepdims=True) + 1e-12)
    nfft = 1 << int(np.ceil(np.log2(n * 16)))
    spec = np.abs(np.fft.rfft(x * np.hanning(n), nfft, axis=1)) ** 2
    freqs = np.fft.rfftfreq(nfft, 1.0 / fs)
    inband = (freqs >= band[0]) & (freqs <= min(band[1], 0.45 * fs))
    f_in, p = freqs[inband], spec[:, inband]
    res = 1.5 * fs / n
    peak = f_in[p.argmax(axis=1)]
    near = np.abs(f_in[None, :] - peak[:, None]) <= res
    score = (p * near).sum(axis=1) / (p.sum(axis=1) + 1e-12)
    order = np.argsort(-score)[:top_k]
    comb = (p[order] / (p[order].sum(axis=1, keepdims=True) + 1e-12)).mean(axis=0)
    k = int(comb.argmax())
    shift = 0.0
    if 0 < k < len(comb) - 1:
        a, b, c = np.log(comb[k - 1 : k + 2] + 1e-20)
        den = a - 2 * b + c
        shift = 0.5 * (a - c) / den if den < 0 else 0.0
    f_peak = float(f_in[k] + shift * (f_in[1] - f_in[0]))
    if harmonic_ratio and f_peak / 2 >= band[0]:
        half = np.abs(f_in - f_peak / 2) <= res / 2
        if half.any() and comb[half].max() >= harmonic_ratio * comb[k]:
            f_peak = float(f_in[half][comb[half].argmax()])
    at_peak = np.abs(f_in - f_peak) <= res
    periodicity = float(comb[at_peak].sum() / (comb.sum() + 1e-12))
    floor = float(comb[~at_peak].mean()) if (~at_peak).any() else float(comb.mean())
    prominence = float(comb[at_peak].max() / (floor + 1e-12))
    sel = x[order]
    ref = sel[0]
    trace = (sel * np.sign((sel @ ref) + 1e-12)[:, None]).mean(axis=0)
    sos = signal.butter(2, (band[0], min(band[1], 0.45 * fs)), btype="bandpass", fs=fs, output="sos")
    trace = signal.sosfiltfilt(sos, trace, padlen=min(n - 1, int(3 * fs / band[0])))
    trace = trace / (np.abs(trace).max() + 1e-12)
    return BreathingEstimate(
        bpm=f_peak * 60.0,
        confidence=float(np.clip(periodicity, 0.0, 1.0)),
        prominence=prominence,
        trace=trace,
        fs_hz=fs,
        periodicity=periodicity,
    )


def estimate_csi(csi: np.ndarray, t_s: np.ndarray | None = None, fs: float = FS_HZ, **kw) -> BreathingEstimate:
    """csi: complex [time, rx, ...] with at least two receive antennas; t_s: packet times (s) or None if
    already uniform at fs. Uses the antenna phase difference (conjugate multiplication)."""
    x = conj_phase(csi)
    if t_s is not None:
        x = resample_antialiased(x, t_s, fs)
    return estimate_rate(x, fs=fs, **kw)


def estimate_legacy(
    amp: np.ndarray, fs: float = FS_HZ, band: tuple[float, float] = LEGACY_BAND_HZ
) -> BreathingEstimate:
    """The first estimator (band-pass + first principal component + FFT peak), kept for comparison."""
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


def estimate(amp: np.ndarray, fs: float = FS_HZ, band: tuple[float, float] = BAND_HZ) -> BreathingEstimate:
    """amp: [subcarriers, time] amplitude sampled uniformly at fs. Still the first estimator: estimate_rate /
    estimate_csi did not beat it on held-out NIST recordings (ml/csi/reports/breathing_nist.json)."""
    return estimate_legacy(amp, fs=fs, band=band)
