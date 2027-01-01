"""Web-Audio-equivalent spectrum front end.

Replicates AnalyserNode semantics so the constants ported into bands.py
keep their meaning: fftSize 4096, Blackman window, FFT normalised by 1/N,
per-call magnitude smoothing s = τ·prev + (1−τ)·|X| applied in linear
magnitude, then dB conversion — per the Web Audio spec's
getFloatFrequencyData definition.
"""

from __future__ import annotations

import numpy as np

FFT_SIZE = 4096
SMOOTHING = 0.15


def _blackman(n: int) -> np.ndarray:
    # The spec's Blackman: a0=0.42, a1=0.5, a2=0.08 (alpha = 0.16).
    k = np.arange(n)
    return 0.42 - 0.5 * np.cos(2 * np.pi * k / n) + 0.08 * np.cos(4 * np.pi * k / n)


def to_db(mag: np.ndarray) -> np.ndarray:
    """A magnitude spectrum in dB; silence is −inf."""
    with np.errstate(divide="ignore"):
        return 20.0 * np.log10(mag)


class Analyser:
    """Feed it samples; read the smoothed dB spectrum like an AnalyserNode."""

    def __init__(self, sample_rate: float = 48_000.0):
        self.sample_rate = sample_rate
        self.bins = FFT_SIZE // 2
        self._window = _blackman(FFT_SIZE)
        self._buf = np.zeros(FFT_SIZE)       # the newest samples; `keep` holds more
        self._smooth = np.zeros(self.bins)

    def keep(self, n: int) -> None:
        """Keep the newest `n` samples from here on, where that is more than
        are kept now; the spectrum still reads the newest `FFT_SIZE`."""
        self._buf = np.concatenate([np.zeros(max(n - len(self._buf), 0)), self._buf])

    def feed(self, samples: np.ndarray) -> None:
        """Append mono samples; keeps as many of the most recent as before."""
        n, held = len(samples), len(self._buf)
        if n >= held:
            self._buf = samples[-held:].astype(np.float64)
        else:
            self._buf = np.concatenate([self._buf[n:], samples.astype(np.float64)])

    def transform(self) -> np.ndarray:
        """The window's complex spectrum, normalised by 1/N, length fftSize/2.
        Linear: a mix's transform is the same mix of its channels'."""
        return np.fft.rfft(self._buf[-FFT_SIZE:] * self._window)[: self.bins] / FFT_SIZE

    def smooth(self, mag: np.ndarray) -> np.ndarray:
        """One smoothing step toward the magnitude `mag`; the smoothed
        magnitude (this analyser's own array, replaced each call)."""
        self._smooth = SMOOTHING * self._smooth + (1 - SMOOTHING) * mag
        return self._smooth

    def rest(self) -> None:
        """Forget the smoothing: what a long silence leaves it at."""
        self._smooth = np.zeros(self.bins)

    def magnitude(self) -> np.ndarray:
        """The smoothed linear magnitude spectrum, length fftSize/2."""
        return self.smooth(np.abs(np.fft.rfft(self._buf[-FFT_SIZE:] * self._window))[: self.bins] / FFT_SIZE)

    def float_frequency_data(self) -> np.ndarray:
        """Smoothed spectrum in dB, length fftSize/2 (like getFloatFrequencyData)."""
        return to_db(self.magnitude())

    def band_bins(self, lo_hz: float, hi_hz: float) -> tuple[int, int]:
        """Band edges → bin indices, with the reference's exact rounding."""
        nyq = self.sample_rate / 2
        lo = max(1, int(np.floor(lo_hz / nyq * self.bins)))
        hi = min(self.bins - 1, max(2, int(np.ceil(hi_hz / nyq * self.bins))))
        return lo, hi
