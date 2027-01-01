"""Which note one instrument is playing: a window of samples in, four lanes out.

`pitch` is YIN (de Cheveigné and Kawahara, 2002): the window is compared
with itself shifted by every lag, and the first lag it repeats at about as
well as at any is the period. The fundamental need not be strong, only the period, which is
what a brass note with quiet low partials has. It hears one note at a time;
a chord has no one period, so it reads as no note or as a wrong one.

`NoteTracker` turns a frame's pitch into a note that holds still. A note
starts once `SETTLE` seconds of frames agree on it, so the slide into a note
and a stray frame start none; it stays through vibrato (`STAY` semitones
either way) and ends after `LET_GO` seconds with no pitch. Notes are MIDI
numbers at concert pitch, A4 = 440 Hz = 69.

The lanes, `LANES` in order, each in 0..1:

  note   the note / `NOTE_TOP`; 0 while none sounds
  gate   1 while a note sounds
  level  the window's level, 0 at `LEVEL_LO` dBFS and 1 at full scale;
         0 while no note sounds
  bend   how far the pitch is from the note: 0.5 in tune, 0 and 1 a semitone
         flat and sharp
"""

from __future__ import annotations

import math

import numpy as np

NOTE_TOP = 127                 # the pitch and note lanes' 1.0, a MIDI number
LANES = ("pitch", "note", "gate", "level", "bend")
REST = (0.0, 0.0, 0.0, 0.0, 0.5)

F_LO, F_HI = 60.0, 1400.0      # the pitches looked for, Hz
WINDOW_S = 0.040               # the samples read, seconds: two periods of F_LO and more
DIP = 0.15                     # a lag this unlike or less is a period (YIN's threshold)
FINE = 176_400.0               # a dip is measured at this many lags a second, or more
NEAR = 0.02                    # …unless a longer one is less unlike by more than this
CLEAR = 0.80                   # the least clarity a pitch is believed at
SETTLE = 0.030                 # seconds a new note is agreed on before it starts
LET_GO = 0.060                 # seconds without a pitch before a note ends
SLIDE = 1.0                    # semitones the pitch may move in a frame and still be the same sound
STAY = 0.65                    # semitones a held note keeps to either side
FLOOR_DB = -45.0               # the default quietest level heard, dBFS
LEVEL_LO = -60.0


def window(rate: float) -> int:
    """How many samples `pitch` reads at `rate`."""
    return int(rate * WINDOW_S)


def pitch(x: np.ndarray, rate: float) -> tuple[float, float]:
    """(Hz, clarity 0..1) of the samples `x`; (0, 0) when no lag in range is
    a dip, or when the period is shorter than the range's: the window repeats
    at every multiple of its period, so a sound over `F_HI` would else be
    heard octaves down. Clarity is 1 for a window that repeats exactly."""
    top = min(int(rate / F_LO) + 2, len(x) // 2)
    n = len(x) - top                                  # samples compared at every lag
    size = 1 << (len(x) + n - 1).bit_length()
    spectrum = np.fft.rfft(x, size) * np.conj(np.fft.rfft(x[:n], size))
    fine = 1
    while rate * fine < FINE:
        fine *= 2
    cross = fine * np.fft.irfft(spectrum, size * fine)[: top * fine]      # by 1/fine of a sample
    power = np.concatenate([[0.0], np.cumsum(x * x)])
    power = power[n] + power[n : n + top] - power[:top]
    diff = np.maximum(power - 2.0 * cross[::fine], 0.0)
    total = np.cumsum(diff[1:])
    if total[-1] <= 0.0:
        return 0.0, 0.0
    scale = np.zeros(top)
    scale[1:] = np.arange(1, top) / np.maximum(total, 1e-300)
    d = diff * scale
    d[0] = 1.0
    lo = max(2, int(rate / F_HI))
    mid = d[2 : top - 1]
    dips = np.nonzero((mid <= d[1 : top - 2]) & (mid < d[3 : top]))[0] + 2
    if not len(dips):
        return 0.0, 0.0
    # each dip's bottom, between the samples: a bright note's dips are so
    # narrow that one falling between two samples would look shallow
    at = dips[:, None] * fine + np.arange(-fine, fine + 1)
    near = np.interp(at / fine, np.arange(top), power) - 2.0 * cross[at]
    low = np.clip(np.argmin(near, axis=1), 1, 2 * fine - 1)
    row = np.arange(len(dips))
    a, b, c = near[row, low - 1], near[row, low], near[row, low + 1]
    curve = np.maximum(a - 2.0 * b + c, 1e-300)
    off = np.clip(0.5 * (a - c) / curve, -1.0, 1.0)
    depth = np.maximum(b - 0.25 * (a - c) * off, 0.0) * scale[dips]
    best = int(np.argmin(depth))
    if depth[best] <= DIP:
        # a strong harmonic alone dips early, but not as deep as the period
        best = int(np.argmax(depth <= min(depth[best] + NEAR, DIP)))
    if dips[best] < lo:
        return 0.0, 0.0
    lag = dips[best] + (low[best] - fine + off[best]) / fine
    return float(rate / lag), float(max(0.0, 1.0 - depth[best]))


class NoteTracker:
    """One instrument's note, a frame at a time. `floor` is the quietest
    window heard, dBFS RMS; `lanes` the values as of the last `step`."""

    def __init__(self, floor: float = FLOOR_DB):
        self.floor = floor
        self.lanes = np.array(REST)
        self.rest()

    def rest(self) -> None:
        """No note, and nothing remembered of the last one."""
        self.note: int | None = None
        self._next: int | None = None         # the note the last frames agree on
        self._agreed = 0.0                    # …for this many seconds
        self._lost = 0.0                      # seconds since the held note was heard
        self._pitch = 0.0                     # the sound as it moves, a MIDI number
        self.lanes[:] = REST

    def step(self, x: np.ndarray | None, rate: float, dt: float) -> np.ndarray:
        """One frame: `x` the newest samples (`window(rate)` of them or more;
        None for silence), `dt` the frame's seconds. Returns `lanes`."""
        db, at = -math.inf, None
        if x is not None:
            x = x[-window(rate) :]
            rms = math.sqrt(float(np.mean(x * x)))
            db = 20.0 * math.log10(rms) if rms > 0.0 else -math.inf
            if db >= self.floor:
                hz, clear = pitch(x, rate)
                if clear >= CLEAR:
                    at = 69.0 + 12.0 * math.log2(hz / 440.0)
        held = self.note
        self._follow(at, dt)
        if self.note is None:
            self.lanes[:] = REST
        else:
            if at is not None and (self.note != held or abs(at - self._pitch) <= SLIDE):
                self._pitch = at
            self.lanes[0] = self._pitch / NOTE_TOP
            self.lanes[1] = self.note / NOTE_TOP
            self.lanes[2] = 1.0
            self.lanes[3] = min(max(1.0 - db / LEVEL_LO, 0.0), 1.0)
            if at is not None and abs(at - self.note) <= 1.0:
                self.lanes[4] = 0.5 + 0.5 * (at - self.note)
        return self.lanes

    def _follow(self, at: float | None, dt: float) -> None:
        """The held note after a frame whose pitch is `at` (None: no pitch)."""
        if at is None:
            self._next, self._agreed = None, 0.0
            self._lost += dt
            if self._lost >= LET_GO:
                self.note = None
            return
        self._lost = 0.0
        if self.note is not None and abs(at - self.note) <= STAY:
            self._next, self._agreed = None, 0.0
            return
        near = round(at)
        self._agreed = self._agreed + dt if near == self._next else 0.0
        self._next = near
        if self._agreed >= SETTLE - 1e-9:
            self.note, self._next, self._agreed = near, None, 0.0
