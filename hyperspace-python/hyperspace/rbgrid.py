"""Rekordbox's collection and beatgrids, and where a deck's playhead is.

`Library` finds a track by title in a private copy of ``master.db`` (the
ANLZ files by path where the database cannot be read), `parse_anlz` reads a
track's beatgrid, and `PlayheadFit` places the playhead from the changes of a
0.1 s elapsed-time text. Nothing of Rekordbox's is opened for writing.
"""

from __future__ import annotations

import logging
import math
import shutil
import statistics
import struct
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

RB_ROOT = Path.home() / "Library" / "Pioneer" / "rekordbox"
RB_SHARE = RB_ROOT / "share"
USBANLZ = RB_SHARE / "PIONEER" / "USBANLZ"


def linfit(xs, ys):
    """Least-squares y = a + b·x; (a, b, residuals). Needs two distinct xs."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return my, 0.0, [y - my for y in ys]
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    a = my - b * mx
    return a, b, [y - (a + b * x) for x, y in zip(xs, ys)]


@dataclass
class Track:
    title: str
    artist: str | None
    bpm: float | None              # the library's BPM
    length_s: float | None
    anlz: str | None               # absolute path of ANLZ0000.DAT
    file: str | None
    source: str                    # "master.db" or "USBANLZ scan"


@dataclass
class Grid:
    times_s: list[float]           # each beat's time in the track
    beat_in_bar: list[int]         # 1–4
    bpms: list[float]              # the tempo the grid carries at each beat

    def bpm_at(self, pos: float) -> float | None:
        i = self.index_after(pos) - 1
        return self.bpms[max(0, min(i, len(self.bpms) - 1))] if self.bpms else None

    def period_at(self, j: int) -> float:
        """Seconds from beat j to the next (to the previous one at the end)."""
        ts = self.times_s
        if len(ts) < 2:
            return 0.5
        return ts[j + 1] - ts[j] if j + 1 < len(ts) else ts[j] - ts[j - 1]

    def index_after(self, pos: float) -> int:
        lo, hi = 0, len(self.times_s)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.times_s[mid] <= pos:
                lo = mid + 1
            else:
                hi = mid
        return lo


def parse_anlz(path: str | Path) -> tuple[Grid | None, str | None]:
    """The PQTZ beatgrid and PPTH path of an ANLZ ``.DAT`` file.

    The file is ``PMAI``, a 4-byte header length and a 4-byte file length,
    then tagged sections, each a 4-byte type, header length and section
    length, all big-endian. PQTZ: after its 12-byte tag header, two unknown
    words and a beat count, then 8 bytes a beat — beat in bar (u16), tempo
    in BPM × 100 (u16), time in ms (u32). PPTH: a 4-byte length, then the
    track's path in UTF-16BE.
    """
    data = Path(path).read_bytes()
    if data[:4] != b"PMAI":
        raise ValueError(f"{path}: not an ANLZ file")
    off = struct.unpack(">I", data[4:8])[0]
    grid, ppth = None, None
    while off + 12 <= len(data):
        tag = data[off:off + 4]
        _, ltag = struct.unpack(">II", data[off + 4:off + 12])
        if ltag <= 0:
            break
        if tag == b"PQTZ":
            n = struct.unpack(">I", data[off + 20:off + 24])[0]
            beats = [struct.unpack(">HHI", data[off + 24 + 8 * i:off + 32 + 8 * i]) for i in range(n)]
            grid = Grid([b[2] / 1000.0 for b in beats], [b[0] for b in beats], [b[1] / 100.0 for b in beats])
        elif tag == b"PPTH":
            ln = struct.unpack(">I", data[off + 12:off + 16])[0]
            ppth = data[off + 16:off + 16 + ln].decode("utf-16-be", "replace").rstrip("\0")
        off += ltag
    return grid, ppth


class Library:
    """Rekordbox's collection, read from a private copy of master.db."""

    def __init__(self):
        self.error = None
        self.db = None
        self._tmp = Path(tempfile.mkdtemp(prefix="hyperspace-rb-"))
        self._scan: list[tuple[str, str]] | None = None
        try:
            for name in ("master.db", "master.db-wal"):
                if (RB_ROOT / name).exists():
                    shutil.copy2(RB_ROOT / name, self._tmp / name)
            logging.getLogger("pyrekordbox").setLevel(logging.ERROR)
            try:
                from pyrekordbox import MasterDatabase  # type: ignore[import-not-found]
            except ImportError:
                from pyrekordbox import (
                    Rekordbox6Database as MasterDatabase,  # type: ignore[import-not-found]
                )
            for name in list(logging.root.manager.loggerDict):
                if name.startswith("pyrekordbox"):
                    logging.getLogger(name).setLevel(logging.ERROR)
            self.db = MasterDatabase(str(self._tmp / "master.db"))
        except Exception as e:  # noqa: BLE001 — any failure falls back to the USBANLZ scan
            self.error = f"{type(e).__name__}: {e}"

    def close(self):
        try:
            if self.db is not None:
                self.db.close()
        finally:
            shutil.rmtree(self._tmp, ignore_errors=True)

    def find(self, title: str, length_s: float | None = None,
             bpm_hint: float | None = None) -> list[Track]:
        """Tracks titled `title`, best first by length and BPM agreement."""
        if not title or title == "Not Loaded.":
            return []
        found = self._find_db(title) if self.db is not None else []
        if not found:
            found = self._find_scan(title)

        def score(t: Track):
            s = 0.0
            if length_s and t.length_s:
                s += abs(t.length_s - length_s)
            if bpm_hint and t.bpm:
                s += min(abs(t.bpm - bpm_hint * k) for k in (0.5, 1, 2)) / 10.0
            return s
        return sorted(found, key=score)

    def _find_db(self, title):
        out = []
        assert self.db is not None
        for c in self.db.get_content(Title=title).all():
            anlz = str(RB_SHARE) + c.AnalysisDataPath if c.AnalysisDataPath else None
            out.append(Track(c.Title, getattr(c, "ArtistName", None),
                             c.BPM / 100.0 if c.BPM else None,
                             float(c.Length) if c.Length else None, anlz, c.FolderPath, "master.db"))
        return out

    def _find_scan(self, title):
        if self._scan is None:
            self._scan = []
            for dat in USBANLZ.glob("*/*/ANLZ0000.DAT"):
                try:
                    _, p = parse_anlz(dat)
                except (OSError, ValueError, struct.error):
                    continue
                if p:
                    self._scan.append((str(dat), p))
        key = title.casefold()
        return [Track(title, None, None, None, dat, p, "USBANLZ scan")
                for dat, p in self._scan if key in Path(p).stem.casefold()]

    def some_track(self) -> Track | None:
        """An analysed track: the first in the library with an ANLZ file on disk."""
        if self.db is not None:
            for c in self.db.get_content().limit(200):
                if c.AnalysisDataPath and (Path(str(RB_SHARE) + c.AnalysisDataPath)).exists():
                    return Track(c.Title, getattr(c, "ArtistName", None),
                                 c.BPM / 100.0 if c.BPM else None,
                                 float(c.Length) if c.Length else None,
                                 str(RB_SHARE) + c.AnalysisDataPath, c.FolderPath, "master.db")
        dat = next(iter(USBANLZ.glob("*/*/ANLZ0000.DAT")), None)
        if dat is None:
            return None
        _, p = parse_anlz(dat)
        return Track(Path(p or "?").stem, None, None, None, str(dat), p, "USBANLZ scan")


class PlayheadFit:
    """Track position against perf_counter time, fitted from the elapsed text.

    Each change of the displayed elapsed time is one event: the display
    moved to `pos` somewhere between the previous poll and this one, so the
    event is stamped at their midpoint. Events older than `window_s` drop
    out; a jump (seek, loop, cue) or a pause clears them.

    With a known playback rate (from the BPM or tempo text), the fit keeps
    the integral R(t) of that rate over time, so every event projects to a
    position now even across a tempo move: position(t) = c + R(t), c the
    mean of pos − R(τ) over the events, and ahead of now R grows at the
    current rate. Without one, a straight line through the events gives
    the rate as well.
    """

    def __init__(self, window_s=8.0, min_events=8, jump_s=0.3):
        self.window_s, self.min_events, self.jump_s = window_s, min_events, jump_s
        self.events: deque = deque()          # (τ, pos, R(τ))
        self.resets = 0
        self.last_change_t = None
        self.R, self.t_last, self.r_last = 0.0, None, None

    def observe(self, t_prev: float, t_now: float, pos: float | None, prev: float | None,
                rate_hint: float | None):
        r = rate_hint or self.r_last or 1.0
        if self.t_last is not None:
            self.R += r * (t_now - self.t_last)
        self.t_last, self.r_last = t_now, r
        if pos is None:
            return
        if prev is not None and pos == prev:
            step = 0.1 / max(r, 0.1)
            if self.last_change_t is not None and t_now - self.last_change_t > 3 * step + 0.1:
                self._reset()
            return
        tau = 0.5 * (t_prev + t_now)
        fit = self.fit(rate_hint)
        if fit is not None and abs(pos - (fit[0] + fit[1] * tau)) > self.jump_s:
            self._reset()
        self.events.append((tau, pos, self.R - r * (t_now - tau)))
        self.last_change_t = t_now
        while self.events and tau - self.events[0][0] > self.window_s:
            self.events.popleft()

    def _reset(self):
        if self.events:
            self.resets += 1
        self.events.clear()

    def fit(self, rate=None):
        """(a, r, residual rms s): position = a + r·t from the latest poll on;
        None while too few events."""
        if len(self.events) < self.min_events or self.events[-1][0] - self.events[0][0] < 1.0:
            return None
        if rate:
            offs = [p - R for _, p, R in self.events]
            c = statistics.fmean(offs)
            rms = math.sqrt(statistics.fmean((o - c) ** 2 for o in offs))
            return c + self.R - rate * self.t_last, rate, rms
        ts = [e[0] for e in self.events]
        ps = [e[1] for e in self.events]
        a, r, res = linfit(ts, ps)
        return a, r, math.sqrt(statistics.fmean(x * x for x in res))
