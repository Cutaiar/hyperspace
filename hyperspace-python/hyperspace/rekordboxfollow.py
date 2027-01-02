"""Rekordbox's tempo and beat, read off its window, in the process of
`rekordboxsource`.

The tempo is the followed deck's BPM readout. The beat's phase comes from
where that deck's playhead is (`rbgrid.PlayheadFit` over its elapsed text)
on the track's own beatgrid. A track that is not found, has no grid or has
not played long enough to fit gives the tempo alone, and the clock keeps its
phase.

The followed deck is the one already followed while it plays, else the first
that does. With no deck playing there is nothing to follow and the clock runs
free.

A thread of its own does every read (`Follower.step`), so the frame thread
only reads the last answer (`poll`). Every `SLOW_S` it reads all decks, and at
`FAST_HZ` the followed deck's elapsed time.

macOS only: the screen is `rbscreen`'s, loaded when the first read is due.
Nothing in the engine's process imports this.
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from dataclasses import dataclass

from . import rbgrid, rbscreen

FAST_HZ = 71.0        # not a multiple of a display rate, so the two clocks do not beat
SLOW_S = 0.1          # every deck read this often
LAYOUT_S = 1.0        # a change of layout looked for this often
RETRY_S = 2.0         # after the window could not be read
IDLE_S = 0.1          # the thread's wait with no deck to follow
PLAYING_S = 0.5       # a deck whose elapsed time moved this recently is playing
STALE_S = 1.0         # s an answer is followed for
RMS_MAX_S = 0.05      # a playhead fit worse than this places no beat

FIELDS = ["title", "elapsed", "elapsed_tenths", "remaining", "remaining_tenths", "bpm", "tempo"]
FAST_FIELDS = ("elapsed", "elapsed_tenths")
NOT_LOADED = "Not Loaded."

NOT_HERE = "Rekordbox is read on a Mac"
NOT_RUNNING = "Rekordbox isn't running"
NOT_ALLOWED = "Allow Accessibility access"
UNREADABLE = "Can't read Rekordbox"
OTHER_LAYOUT = "Use a 2-deck layout"
NOTHING_PLAYING = "Play a deck"
READING = "Reading Rekordbox…"


class Unreadable(Exception):
    """Rekordbox cannot be read now; the message is the panel's words."""


@dataclass
class Deck:
    """One loaded deck as read."""
    title: str
    bpm: float | None
    elapsed_s: float | None
    length_s: float | None


class Screen:
    """Rekordbox's decks off its window. Every method may raise `Unreadable`."""

    def __init__(self):
        if sys.platform != "darwin":
            raise Unreadable(NOT_HERE)
        pid = rbscreen.rekordbox_pid()
        if pid is None:
            raise Unreadable(NOT_RUNNING)
        ax = rbscreen.AX(pid)
        if not ax.trusted:
            raise Unreadable(NOT_ALLOWED)
        try:
            self.reader = rbscreen.Reader(ax, fields=FIELDS)
        except rbscreen.WindowGone as e:
            raise Unreadable(UNREADABLE) from e
        self.looked_at = time.perf_counter()
        self.titles: dict[int, str] = {}

    def decks(self) -> dict[int, Deck]:
        """Every loaded deck. A window with no decks in it, and one whose deck
        fields cannot be told apart by deck, are unreadable."""
        now = time.perf_counter()
        if now - self.looked_at >= LAYOUT_S:
            self.looked_at = now
            if self.reader.structure_changed() and not self.reader.rediscover("layout"):
                raise Unreadable(UNREADABLE)
        self._usable()
        vals = self.reader.read()
        if vals and all(v is None for v in vals.values()):
            raise Unreadable(UNREADABLE)
        self._usable()              # a dead element makes `read` walk the window again
        out = {}
        for d in range(len(self.reader.layout.decks)):
            s = rbscreen.deck_state(vals, d)
            title = s["title"]
            if not title or title == NOT_LOADED:
                continue
            length = (s["elapsed_s"] + s["remaining_s"]
                      if s["elapsed_s"] is not None and s["remaining_s"] is not None else None)
            out[d] = Deck(title, s["bpm"], s["elapsed_s"], length)
        # a load can swap a deck's elements (an empty BPM readout is another kind)
        titles = {d: deck.title for d, deck in out.items()}
        if titles != self.titles:
            self.titles = titles
            self.reader.rediscover("track load")
            self._usable()
        return out

    def _usable(self) -> None:
        layout = self.reader.layout
        if not layout.decks:
            raise Unreadable(UNREADABLE)
        if not layout.paired:
            raise Unreadable(OTHER_LAYOUT)

    def elapsed(self, deck: int) -> float | None:
        """One deck's elapsed time, seconds: the fast read."""
        items = [it for it in self.reader.items if it[0] == deck and it[1] in FAST_FIELDS]
        return rbscreen.deck_state(self.reader.read(items=items), deck)["elapsed_s"]


def _pool():
    """An autorelease pool for a thread of its own, where there is one."""
    try:
        from objc import autorelease_pool
    except ImportError:
        return contextlib.nullcontext()
    return autorelease_pool()


class Follower:
    """Follows the playing deck (see the module). `screen` makes the reader and
    `library` the collection, both on the reading thread; `start=False` leaves
    the thread off and `step` to the caller. The library is closed, and its
    copy removed, on the thread that opened it: its database connection is
    that thread's alone."""

    def __init__(self, *, screen=Screen, library=rbgrid.Library, now=time.perf_counter,
                 start: bool = True):
        self.now = now
        self._make_screen, self._make_library = screen, library
        self.screen = None
        self.library = None
        self.problem: str | None = None
        self.deck: int | None = None
        self.decks: dict[int, Deck] = {}
        self._moved: dict[int, float] = {}       # deck → when its elapsed time last changed
        self._seen: dict[int, tuple] = {}        # deck → (title, elapsed)
        self._grids: dict[str, rbgrid.Grid | None] = {}
        self._fit = rbgrid.PlayheadFit()
        self._prev: float | None = None          # the followed deck's last elapsed
        self._prev_t = self._slow_at = self._retry_at = float("-inf")
        self._got: tuple | None = None           # (deck, bpm, beat or None, when)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        if start:
            self._thread = threading.Thread(target=self._run, name="rekordbox-follow", daemon=True)
            self._thread.start()

    # ---- the reading thread ----

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                began = time.perf_counter()
                with _pool():
                    self.step()
                period = 1.0 / FAST_HZ if self.deck is not None else IDLE_S
                self._stop.wait(max(0.001, period - (time.perf_counter() - began)))
        finally:
            self._close_library()

    def step(self) -> None:
        """One read: the decks when due, then the followed deck's playhead."""
        now = self.now()
        if now < self._retry_at:
            return
        try:
            if self.screen is None:
                self.screen = self._make_screen()
            if now - self._slow_at >= SLOW_S:
                self._slow_at = now
                self._look(self.screen.decks(), now)
            if self.deck is not None:
                self._track(self.screen)
            self.problem = None
        except Unreadable as e:
            self._drop(str(e), now)
        except Exception as e:  # noqa: BLE001 — a read must never end the thread
            self._drop(f"Rekordbox: {type(e).__name__}", now)

    def _drop(self, problem: str, now: float) -> None:
        self.problem, self.screen, self._retry_at = problem, None, now + RETRY_S
        self.decks, self.deck, self._seen, self._moved = {}, None, {}, {}
        with self._lock:
            self._got = None

    def _look(self, decks: dict[int, Deck], now: float) -> None:
        """Take a read of every deck and settle which one is followed."""
        for d, deck in decks.items():
            before = self._seen.get(d)
            if before is not None and before[0] == deck.title and before[1] != deck.elapsed_s:
                self._moved[d] = now
            self._seen[d] = (deck.title, deck.elapsed_s)
        playing = [d for d in sorted(decks)
                   if now - self._moved.get(d, float("-inf")) <= PLAYING_S]
        was = self.deck
        title = self.decks[was].title if was in self.decks else None
        self.decks = decks
        if was not in playing:
            self.deck = playing[0] if playing else None
        if self.deck != was or self.deck is None or decks[self.deck].title != title:
            self._fit, self._prev = rbgrid.PlayheadFit(), None
            with self._lock:
                self._got = None

    def _grid(self, deck: Deck):
        """The track's beatgrid, looked up once per title; None where there is none."""
        if deck.title not in self._grids:
            grid = None
            try:
                if self.library is None:
                    self.library = self._make_library()
                found = self.library.find(deck.title, deck.length_s)
                if found and found[0].anlz:
                    grid = rbgrid.parse_anlz(found[0].anlz)[0]
            except Exception:  # noqa: BLE001 — no grid: the tempo is still followed
                grid = None
            self._grids[deck.title] = grid
        return self._grids[deck.title]

    def _track(self, screen) -> None:
        assert self.deck is not None
        deck = self.decks[self.deck]
        grid = self._grid(deck)
        t0 = self.now()
        pos = screen.elapsed(self.deck)
        now = 0.5 * (t0 + self.now())
        rate = None
        if grid is not None and deck.bpm and pos is not None:
            at = grid.bpm_at(pos)
            rate = deck.bpm / at if at else None
        self._fit.observe(self._prev_t if self._prev is not None else now, now, pos,
                          self._prev, rate)
        self._prev, self._prev_t = pos, now
        if not deck.bpm:
            return
        with self._lock:
            self._got = (self.deck, deck.bpm, self._beat(grid, rate, now), now)

    def _beat(self, grid, rate: float | None, now: float) -> float | None:
        """The grid's beat under the fitted playhead at `now`, or None."""
        fit = self._fit.fit(rate) if grid is not None and rate else None
        if grid is None or fit is None or fit[2] > RMS_MAX_S:
            return None
        here = fit[0] + fit[1] * now
        i = grid.index_after(here) - 1
        if not 0 <= i < len(grid.times_s):
            return None
        period = grid.period_at(i)
        return i + (here - grid.times_s[i]) / period if period > 0 else None

    # ---- once a frame ----

    def poll(self, t: float) -> tuple[float, float | None] | None:
        """``(bpm, beat or None)`` at frame time `t`, taken as now, or None."""
        with self._lock:
            got = self._got
        if got is None:
            return None
        _, bpm, beat, at = got
        ago = self.now() - at
        if ago > STALE_S:
            return None
        return bpm, None if beat is None else beat + ago * bpm / 60.0

    # ---- in words ----

    @property
    def found(self) -> bool:
        """Is a Rekordbox being read?"""
        return self.screen is not None

    @property
    def linked(self) -> bool:
        with self._lock:
            return self._got is not None

    def words(self) -> str:
        """The link's state for the panel, short enough for the tempo block's row."""
        if self.problem is not None:
            return self.problem
        with self._lock:
            got = self._got
        if got is None:
            return NOTHING_PLAYING if self.screen is not None else READING
        deck, bpm, beat, _ = got
        return f"Deck {deck + 1} · {bpm:.2f}" + ("" if beat is not None else " · tempo only")

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(2.0)       # a thread still in a read closes it after
        else:
            self._close_library()

    def _close_library(self) -> None:
        library, self.library = self.library, None
        if library is not None:
            library.close()
