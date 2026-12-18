"""Every display's surface on this Mac: the ``surfaces`` key of this Mac's
device settings (`machinestore.DEVICES`, ``<home>/machine.json``).

The meta controller's, beside the display rows (`displays`) and kept the same way: a
display's surface is a fact about this Mac's projector, so each Mac holds its own. A row
per display under its memory (`placement.memory`), each carrying `at`, when it was last
chosen. No loadable patch reaches it. ::

    "devices": {"surfaces": {"EPSON PJ": {"on": true, "at": 1733000000.25,
                             "slices": [{"src": [[0, 0], [1, 0], [1, 1], [0, 1]],
                                         "dst": [[0.03, 0.05], ...],
                                         "name": "top", "on": true, "feather": 0,
                                         "grid": {"cols": 3, "rows": 3, "curve": "spline",
                                                  "offsets": [[0, 0], ...]}}],
                             "masks": [{"points": [[0.1, 0.1], ...], "feather": 6,
                                        "invert": false}]}}}

What a row holds is `surfaces.read`'s. A display with no row has no surface.

**No disk on the frame thread.** A choice is offered to a `metastore.Saver` (the `devices`
owner), whose worker writes it once it has stood; `look`, `get` and `set` touch memory only.
A write that fails is `said`, and tried again with the next.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from . import machinestore, metastore, placement, surfaces
from .surfaces import Surface

KEY = "surfaces"        # the rows' key in the store's `devices` namespace

Rows = dict[str, dict]


def _at(entry: dict) -> float:
    at = entry.get("at")
    return float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else 0.0


def stored(home: Path) -> Rows:
    """The rows this Mac's store holds, by the display's memory; {} with none."""
    raw = machinestore.read(home, machinestore.DEVICES).get(KEY)
    if not isinstance(raw, dict):
        return {}
    return {placement.memory(str(t)): dict(e) for t, e in raw.items() if isinstance(e, dict)}


@dataclass
class Editing:
    """The display the editor is open on (`tag`, its label) and what its window shows for it
    while it is: the test card in place of the picture, the handles (`outputs.Handoff.marks`),
    the selected slice alone (`solo`), and the edit a drag holds before it is chosen
    (`draft`). The control API's `surface_editor` and `surface` verbs write it
    (`surface.projection`); the editor's own selection is the panel's."""

    tag: str
    testcard: bool = False
    marks: tuple[tuple[float, float, int], ...] = ()
    slice: int = 0                  # the selected slice
    solo: bool = False              # the projector shows the selected slice alone, the test card
    draft: Surface | None = None    # what a drag under way shows, chosen when it ends
    drawn: bool = True              # the editor was read since the last `SurfaceList.look`
    card_of: tuple = ()             # (the slice, its test card's grid) `SurfaceList.card` last drew


class SurfaceList:
    """The rows, on this Mac. `home` this Mac's folder (None: tests, nothing kept). `said`
    is what the panel shows, "" when all's well."""

    def __init__(self, home: Path | None = None, *, notes: list[str] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time):
        self.home = Path(home) if home is not None else None
        self.notes = notes if notes is not None else []
        self.clock, self.wall = clock, wall
        self.rows: Rows = stored(self.home) if self.home is not None else {}
        self.editing: Editing | None = None
        self._parsed: dict[str, tuple[int, Surface]] = {}
        self._saver = (metastore.Saver(self.home, clock=clock, owner=machinestore.DEVICES)
                       if self.home is not None else None)
        if self._saver is not None:
            self._saver.seed({KEY: self.rows})

    @classmethod
    def open(cls, cfg: dict, home: Path) -> SurfaceList:
        """This launch's rows, from this Mac's store."""
        return cls(home, notes=cfg.setdefault("notes", []))

    @property
    def said(self) -> str:
        saver = self.__dict__.get("_saver")
        return f"surfaces: {saver.error}" if saver is not None and saver.error else ""

    # ---- reading ----

    def get(self, tag: str) -> Surface:
        """The surface of the display labelled `tag`: `surfaces.NONE` with no row. Parsed once
        per row as chosen."""
        return self._surface(placement.memory(tag) if tag else "", tag)

    def _surface(self, key: str, tag: str) -> Surface:
        e = self.rows.get(key)
        if e is None:
            return surfaces.NONE
        have = self._parsed.get(key)
        if have is not None and have[0] == id(e):
            return have[1]
        s, said = surfaces.read(e)
        for words in said:
            self._note(f"surfaces: {tag}: {words}")
        self._parsed[key] = (id(e), s)
        return s

    def shown(self, tag: str) -> tuple[Surface, bool, tuple]:
        """(the surface, the test card, the handles) a window on the display `tag` presents
        with: the card and the handles only while the editor is open on it. A solo slice is
        shown alone, on, with the card."""
        s = self.get(tag)
        e = self.editing
        if e is not None and tag and placement.memory(tag) == placement.memory(e.tag):
            s = e.draft if e.draft is not None else s
            if e.solo and 0 <= e.slice < len(s.slices):
                one = replace(s.slices[e.slice], on=True)
                return Surface(True, (one,), s.masks), True, e.marks
            return s, e.testcard, e.marks
        return s, False, ()

    def card(self, tag: str) -> tuple:
        """The warp grid the test card draws for the display `tag` (`outputs.Handoff.card_grid`):
        the selected slice's, as shown, while the editor is open there; () for the card's own
        lines."""
        e = self.editing
        if e is None or not tag or placement.memory(tag) != placement.memory(e.tag):
            return ()
        s = e.draft if e.draft is not None else self.get(tag)
        sl = s.slices[min(max(e.slice, 0), len(s.slices) - 1)]
        have = getattr(e, "card_of", ())
        if not have or have[0] != sl:
            have = e.card_of = (sl, surfaces.card_grid(sl))
        return have[1]

    def row(self, tag: str) -> dict | None:
        """The display `tag`'s row as the file holds it, None with no row. Never changed in
        place: a choice replaces it."""
        return self.rows.get(placement.memory(tag) if tag else "")

    def held(self) -> dict[str, Surface]:
        """Every row's surface, by the display's memory (`placement.memory`)."""
        return {key: self._surface(key, key) for key in self.rows}

    # ---- choosing ----

    def refusal(self) -> str:
        """Why an edit can't be kept, in words; "" while one can: always, this Mac's store
        being its own (a write that fails is `said`, and tried again)."""
        return ""

    def set(self, tag: str, s: Surface) -> bool:
        """`s` on the display `tag`, chosen now, and True; False, nothing changed, while
        `refusal` says why. Memory only: the worker writes it. Always later than the row it
        replaces, whatever this Mac's clock says."""
        if self.refusal():
            self._note(f"surfaces: {self.refusal()}")
            return False
        return self._choose(placement.memory(tag), s)

    def landed(self) -> dict[str, Surface]:
        """The rows changed elsewhere since this was last asked: none, the rows being this
        Mac's alone (`undo.Undo.aside`'s door)."""
        return {}

    def put_held(self, held: dict[str, Surface]) -> None:
        """Each display's surface as `held` (`held`'s) has it, chosen now where it differs; a
        display it has no row for gets none. Nothing while `refusal` says why."""
        if self.refusal():
            return
        for key in {*self.rows, *held}:
            want = held.get(key, surfaces.NONE)
            if self._surface(key, key) != want:
                self._choose(key, want)

    def _choose(self, key: str, s: Surface) -> bool:
        old = _at(self.rows.get(key, {}))
        at = round(max(self.wall(), old + 0.001), 3)
        self.rows[key] = surfaces.row_of(s, at)
        self._parsed[key] = (id(self.rows[key]), s)
        if self._saver is not None:
            self._saver.offer({KEY: {t: dict(e) for t, e in self.rows.items()}})
        return True

    # ---- keeping ----

    def look(self) -> None:
        """Each frame, memory only: a choice handed to the saver once it stood. An editor not
        drawn since the last look (its section left, the panel hidden) is closed, so no test
        card or handle stays on a projector with nothing to turn it off."""
        e = self.editing
        if e is not None:
            if e.drawn:
                e.drawn = False
            else:
                self.editing = None
        if self._saver is not None:
            self._saver.tick()

    def sync(self, timeout: float = 0.0) -> None:
        """Write what waits now, for what isn't the frame: the tests, and tools."""
        if self._saver is not None:
            self._saver.flush()

    def close(self) -> None:
        """A quit, or ⌘R: what waits is written here and now, and a failure is said."""
        if self._saver is None:
            return
        self._saver.flush()
        if self._saver.error:
            words = f"surfaces: a surface just chosen is lost: {self._saver.error}"
            self._note(words)
            print(words, file=sys.stderr)

    def _note(self, note: str) -> None:
        self.notes.append(note[:200])


class Kept:
    """The displays' surfaces as the meta controller's undo stack holds them (`undo.Undo.aside`):
    every row's surface, by the display's memory. A restore chooses each surface that differs
    again (`SurfaceList.put_held`); a display with no row then gets `surfaces.NONE`. While the
    rows can keep no edit (`SurfaceList.refusal`) a restore is refused in those words."""

    KEY = "surfaces"

    def __init__(self, store: SurfaceList):
        self.store = store

    def doc(self) -> dict[str, Surface]:
        return self.store.held()

    def put(self, doc: dict[str, Surface]) -> None:
        self.store.put_held(doc)

    def refuses(self) -> str | None:
        return self.store.refusal() or None

    def landed(self) -> dict[str, Surface]:
        return self.store.landed()
