"""YAMNet log-mel frontend in numpy, matching tf.signal semantics of the reference implementation.

The browser library (frontend/src/lib/audio/features.ts) implements the same math; both are
checked against each other by tests/test_parity.py and the Node parity test.
"""

import numpy as np

SAMPLE_RATE = 16000
WIN = 400
HOP = 160
NFFT = 512
MEL_BANDS = 64
MEL_MIN = 125.0
MEL_MAX = 7500.0
LOG_OFFSET = 0.001
PATCH_FRAMES = 96
PATCH_HOP = 48
MIN_SAMPLES = 15600
HOP_SAMPLES = 7680


def _hz_to_mel(hz):
    return 1127.0 * np.log1p(np.asarray(hz, dtype=np.float64) / 700.0)


def mel_matrix() -> np.ndarray:
    bins = NFFT // 2 + 1
    freqs = np.linspace(0.0, SAMPLE_RATE / 2.0, bins)[1:]
    spec_mel = _hz_to_mel(freqs)[:, None]
    edges = np.linspace(_hz_to_mel(MEL_MIN), _hz_to_mel(MEL_MAX), MEL_BANDS + 2)
    lower, center, upper = edges[:-2][None, :], edges[1:-1][None, :], edges[2:][None, :]
    w = np.maximum(0.0, np.minimum((spec_mel - lower) / (center - lower), (upper - spec_mel) / (upper - center)))
    return np.vstack([np.zeros((1, MEL_BANDS)), w]).astype(np.float32)


HANN = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(WIN) / WIN)).astype(np.float32)
MEL = mel_matrix()


def pad_waveform(x: np.ndarray) -> np.ndarray:
    n = len(x)
    pad = max(0, MIN_SAMPLES - n)
    n = max(n, MIN_SAMPLES)
    after = n - MIN_SAMPLES
    hops = int(np.ceil(after / HOP_SAMPLES))
    pad += HOP_SAMPLES * hops - after
    return np.pad(x, (0, pad)).astype(np.float32)


def log_mel(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    if len(x) < WIN:
        return np.zeros((0, MEL_BANDS), np.float32)
    n_frames = 1 + (len(x) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n_frames)[:, None]
    frames = x[idx] * HANN[None, :]
    mag = np.abs(np.fft.rfft(frames.astype(np.float64), n=NFFT, axis=1)).astype(np.float32)
    return np.log(mag @ MEL + LOG_OFFSET).astype(np.float32)


def patches(lm: np.ndarray) -> np.ndarray:
    if len(lm) < PATCH_FRAMES:
        return np.zeros((0, PATCH_FRAMES, MEL_BANDS), np.float32)
    n = 1 + (len(lm) - PATCH_FRAMES) // PATCH_HOP
    idx = np.arange(PATCH_FRAMES)[None, :] + PATCH_HOP * np.arange(n)[:, None]
    return lm[idx]


def waveform_to_patches(x: np.ndarray) -> np.ndarray:
    return patches(log_mel(pad_waveform(x)))


def load_wav_16k(path) -> np.ndarray:
    import soundfile as sf
    from scipy.signal import resample_poly

    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr != SAMPLE_RATE:
        g = np.gcd(int(sr), SAMPLE_RATE)
        x = resample_poly(x, SAMPLE_RATE // g, int(sr) // g).astype(np.float32)
    return x
