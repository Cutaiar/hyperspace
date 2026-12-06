"""Every display's surface, and the file both Macs share: `<library>/surfaces.json`.

The meta controller's, beside `displays.json` and kept the same way: a row per display under
its memory (`placement.memory`), each carrying `at`, when it was last chosen; the merge takes
the later of each row, the file's on a tie, so both Macs converge in any order. No loadable
patch reaches this file. ::

    {"schema": "surfaces/3",
     "displays": {"EPSON PJ": {"on": true, "at": 1733000000.25,
                               "slices": [{"src": [[0, 0], [1, 0], [1, 1], [0, 1]],
                                           "dst": [[0.03, 0.05], ...],
                                           "name": "top", "on": true, "feather": 0,
                                           "grid": {"cols": 3, "rows": 3, "curve": "spline",
                                                    "offsets": [[0, 0], ...]}}],
                               "masks": [{"points": [[0.1, 0.1], ...], "feather": 6,
                                          "invert": false}]}}}

What a row holds is `surfaces.read`'s. A display with no row has no surface.

**Schemas.** This build reads and writes `surfaces.SCHEMA` only. A file of an older schema
is one it can't read (below), in words naming `tools/migrate_library.py`, which lifts it;
this Mac's copy in an older schema is neither used nor written. An older build reads a
newer file as one it can't read, and so never writes over it.

**No edit that nothing keeps.** While this Mac's copy is refused (an older schema) and the
shared file is too, or the library is away, nothing could keep an edit: `refusal` says so,
`set` changes nothing, and the editor shows the words in place of its controls.

**The library away.** `<home>/surfaces.last.json` is this Mac's copy: the rows as it last
saw them, read at launch, and what a change waits in until the library is back. A file that
can't be read (half synced, another schema) is never written over: the rows in memory stand,
`said` says so, and it's read again.

**No disk on the frame thread.** Reads and writes run on workers of their own
(`sharedfile.Worker`); `look`, `get` and `set` touch memory only.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from . import placement, sharedfile, surfaces
from .sharedfile import Worker
from .surfaces import Surface

FILE = "surfaces.json"
COPY = "surfaces.last.json"
SCHEMA = surfaces.SCHEMA
LOOK_S = 1.0
RETRY_S = 2.0
RETRY_MAX_S = 30.0
STALL_S = 5.0
LAUNCH_S = 3.0
CLOSE_S = 0.5
SYNC_S = 60.0

Rows = dict[str, dict]


def _at(entry: dict) -> float:
    at = entry.get("at")
    return float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else 0.0


def merged(doc: Rows, mine: Rows) -> Rows:
    """The later of each row; the file's on a tie."""
    out = {tag: dict(e) for tag, e in doc.items()}
    for tag, e in mine.items():
        if tag not in out or _at(e) > _at(out[tag]):
            out[tag] = dict(e)
    return out


class OlderSchema(ValueError):
    """A file of a schema before `SCHEMA`: the tool's to lift."""


def _parse(data: bytes) -> Rows:
    """The rows of a `SCHEMA` file; a ValueError, in words, for anything else."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except RecursionError as e:
        raise ValueError("nested too deep") from e
    if isinstance(doc, dict) and doc.get("schema") in surfaces.OLDER:
        raise OlderSchema(f"{doc['schema']} is an older schema: run tools/migrate_library.py "
                          "--apply to lift it")
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"schema {doc.get('schema')!r}" if isinstance(doc, dict) else "not a table")
    raw = doc.get("displays")
    if not isinstance(raw, dict) or not all(isinstance(e, dict) for e in raw.values()):
        raise ValueError("displays is not a table of tables")
    return {placement.memory(str(t)): e for t, e in raw.items()}


def _text(rows: Rows, **more) -> str:
    return json.dumps({"schema": SCHEMA, "displays": rows, **more}, indent=2, sort_keys=True) + "\n"


@dataclass
class Editing:
    """The display the editor is open on (`tag`, its label), what its window shows for it
    (the test card in place of the picture, the handles: `outputs.Handoff.marks`), and the
    editor's own state, `ui_surface`'s."""

    tag: str
    testcard: bool = False
    handles: bool = True            # the handles on the projector too
    marks: tuple[tuple[float, float, int], ...] = ()
    mode: str = "slices"            # "slices", "warp" or "masks": what the canvases edit
    slice: int = 0                  # the selected slice
    solo: bool = False              # the projector shows the selected slice alone, the test card
    split: int = 2                  # how many slices the split helpers make
    # the selected handle: ("dst", slice, corner) on the wall, ("src", slice, corner) on the
    # source, ("point", mask, i)
    picked: tuple = ()
    welded: tuple[tuple[int, int], ...] = ()   # the (slice, corner)s a `dst` drag moves
    points: tuple[int, ...] = ()    # the selected slice's selected control points (warp)
    # the warp canvas's drag under way: ("move" | "spread", the surface as it began, where it
    # began) or ("box", where it began, the points selected before it)
    gesture: tuple = ()
    resizing: Surface | None = None  # the surface a cols or rows slider's drag began from
    cells: tuple[int, int] = (3, 3)  # the size a new warp gets
    card: tuple = ()                # the test card's warp grid (`outputs.Handoff.card_grid`)
    grab: tuple[float, float] = (0.0, 0.0)   # the picked handle less the cursor, as it was taken
    adding: tuple[tuple[float, float], ...] | None = None   # a new mask's points so far
    draft: Surface | None = None    # what a drag under way shows, chosen when it ends
    drawn: bool = True              # the editor was drawn since the last `SurfaceList.look`


@dataclass
class _Seen:
    state: str
    why: str = ""
    stat: tuple = ()
    rows: Rows | None = None
    wrote: bool = False
    write_error: str = ""


def _cycle(path: Path, root: Path, mine: Rows, seen: tuple, force: bool, tmp: str) -> _Seen:
    """One look at the shared file, on the worker: a stat; if it moved or something must be
    written, a read, a merge and, only if the file doesn't say it already, a write."""
    try:
        stat = sharedfile.stat(path, root)
        if stat == seen and not force:
            return _Seen(sharedfile.SAME, stat=stat)
        try:
            doc, state = _parse(path.read_bytes()), sharedfile.OK
        except FileNotFoundError:
            doc, state = None, sharedfile.ABSENT if root.is_dir() else sharedfile.GONE
            if state == sharedfile.GONE:
                return _Seen(state, stat=sharedfile.stat(path, root))
        except OSError as e:
            return _Seen(sharedfile.BAD if root.is_dir() else sharedfile.GONE, why=str(e)[:120],
                         stat=sharedfile.stat(path, root))
        except (ValueError, TypeError) as e:
            return _Seen(sharedfile.BAD, why=str(e)[:120], stat=sharedfile.stat(path, root))
        rows = merged(doc or {}, mine)
        out = _Seen(state, rows=rows)
        if rows == (doc or {}):
            out.wrote = True
        else:
            try:
                sharedfile.put(path, _text(rows), tmp)
                out.wrote = True
            except OSError as e:
                out.write_error = str(e)[:120]
        out.stat = sharedfile.stat(path, root)
        return out
    except Exception as e:  # noqa: BLE001 — nothing a disk does reaches the app
        return _Seen(sharedfile.BAD, why=f"{type(e).__name__}: {e}"[:120])


class SurfaceList:
    """The rows, on this Mac. `root` the library, `home` this Mac's folder (None: no copy).
    `said` is what the panel shows, "" when all's well."""

    def __init__(self, root: Path, home: Path | None = None, *, local_only: bool = False,
                 notes: list[str] | None = None, clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time):
        self.root = Path(root)
        self.path = self.root / FILE
        self.copy = Path(home) / COPY if home is not None else None
        self.local_only = local_only
        self.notes = notes if notes is not None else []
        self.clock, self.wall = clock, wall
        self.rows: Rows = {}
        self.said = ""
        self.editing: Editing | None = None
        self._parsed: dict[str, tuple[int, Surface]] = {}
        self._force = False
        self._seen: tuple = ()
        self._copy_text: str | None = None
        self._copy_refused = ""         # why this Mac's copy is neither used nor written
        self._shared_ok = False         # the shared file read and kept up at the last look
        self._tmp = f"{FILE}.{os.getpid()}.{id(self):x}.tmp"
        self._shared = Worker("surfaces: library")
        self._local = Worker("surfaces: this Mac")
        self._local_lock = threading.Lock()
        self._closing = False
        self._done: deque[_Seen] = deque()
        self._asked = False
        self._asked_at = 0.0
        self._next = float("-inf")
        self._delay = RETRY_S
        self._read_copy()
        self._give()
        if self._shared.wait(LAUNCH_S):
            self._take()
        elif not local_only:
            self._say("The shared library isn't answering: surfaces from this Mac's last rows.")

    @classmethod
    def open(cls, cfg: dict, home: Path) -> SurfaceList:
        """This launch's rows, from the library config.toml names (else where this Mac's copy
        says it last was). Waits `LAUNCH_S` for the first read at most."""
        lp = cfg.get("library", {}).get("path", "")
        notes = cfg.setdefault("notes", [])
        root, local = sharedfile.library_root(lp, bool(cfg.get("error")), home / COPY, home, FILE)
        return cls(root, home, local_only=local, notes=notes)

    # ---- reading ----

    def get(self, tag: str) -> Surface:
        """The surface of the display labelled `tag`: `surfaces.NONE` with no row. Parsed once
        per row as chosen."""
        key = placement.memory(tag) if tag else ""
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
        the editor's, while it is open there; () for the card's own lines."""
        e = self.editing
        if e is not None and tag and placement.memory(tag) == placement.memory(e.tag):
            return e.card
        return ()

    # ---- choosing ----

    def refusal(self) -> str:
        """Why an edit can't be kept, in words; "" while this Mac's copy or the shared file
        takes one. Only this Mac's copy refused and the shared file refused or away."""
        if not self._copy_refused or self._shared_ok:
            return ""
        return (f"Surfaces can't be edited: {self._copy_refused}, and {self.said or FILE + ' is away'}"
                )[:300]

    def set(self, tag: str, s: Surface) -> bool:
        """`s` on the display `tag`, chosen now, and True; False, nothing changed, while
        `refusal` says why. Memory only: the worker writes it. Always later than the row it
        replaces, whatever this Mac's clock says."""
        if self.refusal():
            self._note(f"surfaces: {self.refusal()}")
            return False
        key = placement.memory(tag)
        old = _at(self.rows.get(key, {}))
        at = round(max(self.wall(), old + 0.001), 3)
        self.rows[key] = surfaces.row_of(s, at)
        self._parsed[key] = (id(self.rows[key]), s)
        self._force = True
        self._next = float("-inf")
        self._keep_copy()
        return True

    # ---- keeping up ----

    def _read_copy(self) -> None:
        if self.copy is None:
            return
        try:
            self.rows = _parse(self.copy.read_bytes())
        except FileNotFoundError:
            return
        except OlderSchema as e:
            self._copy_refused = f"{COPY}: {e}"
            self._note(f"surfaces: {self._copy_refused}; not used, and not written over")
            self.copy = None
        except (OSError, ValueError, TypeError) as e:
            self._note(f"surfaces: {COPY} could not be read ({e}): not used")

    def _give(self) -> None:
        if self.local_only:
            return
        force = bool(self._force or self.said)
        mine = {t: dict(e) for t, e in self.rows.items()}
        self._asked, self._asked_at, self._force = True, self.clock(), False
        path, root, seen, tmp = self.path, self.root, self._seen, self._tmp
        self._shared.give(lambda: self._done.append(_cycle(path, root, mine, seen, force, tmp)))

    def _take(self) -> None:
        while self._done:
            self._landed(self._done.popleft())

    def _landed(self, r: _Seen) -> None:
        now = self.clock()
        self._asked = False
        self._seen = r.stat
        if r.state == sharedfile.SAME:
            self._next, self._delay = now + LOOK_S, RETRY_S
            return
        self._shared_ok = r.rows is not None and r.wrote
        if r.rows is None:
            self._force = True
            self._say("The shared library isn't there: surfaces from this Mac's last rows, and a "
                      "change is kept here until it's back." if r.state == sharedfile.GONE else
                      f"{FILE} could not be read ({r.why}): surfaces as they were, and nothing is "
                      "written over it.")
            self._keep_copy()
            self._backoff(now)
            return
        landed = merged(r.rows, self.rows)
        before = self.rows
        self.rows = {t: (self.rows[t] if self.rows.get(t) == e else e) for t, e in landed.items()}
        ed = self.editing
        if ed is not None:
            key = placement.memory(ed.tag)
            if self.rows.get(key) is not before.get(key):
                # the other Mac's row landed: a selection by place in it may name another handle
                ed.picked, ed.welded, ed.adding, ed.draft = (), (), None, None
                ed.points, ed.gesture, ed.resizing = (), (), None
                ed.slice = min(ed.slice, len(self.get(ed.tag).slices) - 1)
        self._force = self._force or self.rows != r.rows
        if r.wrote:
            if self.said:
                self._note(f"surfaces: {FILE} is back")
            self.said = ""
            self._next, self._delay = now + LOOK_S, RETRY_S
        else:
            self._force = True
            self._say(f"{FILE} not written ({r.write_error}): kept on this Mac, and tried again.")
            self._backoff(now)
        self._keep_copy()

    def _backoff(self, now: float) -> None:
        self._next = now + self._delay
        self._delay = min(self._delay * 2, RETRY_MAX_S)

    def _copy_now(self) -> str:
        return _text(self.rows, **({} if self.local_only else {"library": str(self.root)}))

    def _keep_copy(self) -> None:
        if self.copy is None:
            return
        text = self._copy_now()
        if text != self._copy_text:
            self._copy_text = text
            self._local.give(lambda path=self.copy, text=text: self._put_local(path, text))

    def _put_local(self, path: Path, text: str) -> None:
        with self._local_lock:
            if self._closing:
                return
            try:
                sharedfile.put(path, text, still=lambda: not self._closing)
            except OSError as e:
                self._note(f"surfaces: {path.name} not written: {e}")

    def look(self) -> None:
        """Each frame, memory only: what the worker found, and its next cycle when one is due.
        An editor not drawn since the last look (its section left, the panel hidden) is
        closed, so no test card or handle stays on a projector with nothing to turn it off."""
        e = self.editing
        if e is not None:
            if e.drawn:
                e.drawn = False
            else:
                self.editing = None
        self._take()
        now = self.clock()
        if self._asked:
            if now - self._asked_at >= STALL_S:
                self._say("The shared library isn't answering: surfaces as they are, and a change "
                          "is kept on this Mac until it does.")
        elif now >= self._next:
            self._give()

    def sync(self, timeout: float = SYNC_S) -> None:
        """Wait for a whole cycle, for the tests and tools; a TimeoutError past `timeout`."""
        def waited(worker: Worker) -> None:
            if not worker.wait(timeout):
                raise TimeoutError(f"{worker.name}: nothing after {timeout} s")
        waited(self._shared)
        self._take()
        self._give()
        waited(self._shared)
        self._take()
        waited(self._local)

    def close(self) -> None:
        """A quit, or ⌘R: this Mac's copy written now, a failure said."""
        self._take()
        if self.copy is None:
            return
        self._closing = True
        got = self._local_lock.acquire(timeout=CLOSE_S)
        try:
            sharedfile.put(self.copy, self._copy_now(), f"{self.copy.name}.quit.tmp")
        except OSError as e:
            words = f"surfaces: {self.copy.name} not saved at quit ({e}): a change just made is lost"
            self._note(words)
            print(words, file=sys.stderr)
        finally:
            if got:
                self._local_lock.release()

    # ---- saying ----

    def _note(self, note: str) -> None:
        self.notes.append(note[:200])

    def _say(self, words: str) -> None:
        if words != self.said:
            self.said = words
            self._note(f"surfaces: {words}")
