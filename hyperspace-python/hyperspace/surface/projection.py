"""A display's surface, as a client in the ``panel`` role reads and edits it:
its slices, warps and masks (`surfaces.Surface`), kept for each display by the
displays' rows (`surfacelist.SurfaceList`, `displays.Running.surfaces`), and
the editor open on one display at a time (`surfacelist.Editing`), whose test
card and handles that display's window shows.

Read, `read`: the display's row as the file holds it (`surfaces.read` makes
it a `Surface`), the size and flips of the window open on it here, why no edit
can be kept now (``refusal``, the rows' own words), and whether the editor is
open on it. Reading it while the editor is open there keeps the editor open:
an editor nobody read since the rows' last look closes
(`SurfaceList.look`), so no test card stays on a projector whose editor is
no longer drawn.

Verbs:

- ``surface``: display `id`'s surface is ``surface``, a row as
  `surfaces.row_of` writes it (its ``at`` is ignored: a choice is stamped
  now). With ``held`` true it is what a drag under way shows on the
  projector (`Editing.draft`), chosen by the gesture's last ``surface``
  without it; a held one needs the editor open on `id`. A step on the meta
  controller's undo stack, which holds every display's surface
  (`surfacelist.Kept`): a click is one step, a drag (a gesture) one step
  however many frames it runs, one write a frame.
- ``surface_editor``: the editor on display `id`, ``open`` (true: opened
  there, closing it on any other display; false: closed), and what its
  window shows: ``testcard``, ``solo``, the selected ``slice`` and the
  handles, ``marks`` (``[x, y, kind]``, `outputs.MARK_*`). No undo step; it
  may join a ``surface`` drag's batch, so a frame of a drag is one batch.

A ``surface`` is refused in the rows' words while nothing could keep an edit
(`SurfaceList.refusal`); ``surface_editor`` is not, so the editor still shows
those words and takes its handles off the projector. Neither names a param.
`Running` is duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import surfaces
from ..outputs import MARK_CORNER, MARK_POINT, MARK_SELECTED, MAX_MARKS
from ..surfacelist import Editing
from .commands import Command, finite
from .refusal import BAD_VALUE, REFUSED, Refusal

NO_SURFACES = "no surfaces on this Mac: run without --laptop to edit a display's surface"
NOT_OPEN = "the surface editor is not open on {tag}"
MARK_KINDS = (MARK_CORNER, MARK_POINT, MARK_SELECTED)
FLAGS = ("testcard", "solo")


def _store(run: Any) -> Any:
    return getattr(run, "surfaces", None) if run is not None else None


def _open_on(store: Any, tag: str) -> Editing | None:
    e = store.editing
    return e if e is not None and e.tag == tag else None


def _window(run: Any, tag: str) -> tuple[list[int] | None, list[bool]]:
    """([w, h] of the window open on `tag` here, None for none; [flip x, flip y] as the
    picture is on the wall)."""
    open_on = run.window_on(tag)
    if open_on is None:
        return None, [False, False]
    sl, also = open_on
    size = also.size if also is not None else sl.size
    sw = also if also is not None else sl.switches
    got = [int(size[0]), int(size[1])] if size[0] > 0 and size[1] > 0 else None
    return got, [bool(sw.flip_x), bool(sw.flip_y)]


def read(run: Any, tag: str) -> dict[str, Any] | None:
    """Display `tag`'s surface as the editor reads it (see the module); None with no
    surfaces on this Mac."""
    store = _store(run)
    if store is None:
        return None
    e = _open_on(store, tag)
    if e is not None:
        e.drawn = True
    size, flips = _window(run, tag)
    return {"tag": tag, "row": store.row(tag), "size": size, "flips": flips,
            "refusal": store.refusal(), "open": e is not None}


def check(run: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, one of `commands.SURFACE_VERBS`, checked against the running app's rows
    `run`: its landing, or why not."""
    store = _store(run)
    if store is None:
        return Refusal(REFUSED, NO_SURFACES)
    if cmd.verb == "surface_editor":
        return _editor(store, cmd)
    held = cmd.args.get("held", False)
    if not isinstance(held, bool):
        return Refusal(BAD_VALUE, f"surface {cmd.id} takes held as true or false, not {held!r}")
    if not isinstance(cmd.args["surface"], dict):
        return Refusal(BAD_VALUE, f"surface {cmd.id} takes surface as a table, a row of "
                                  f"{surfaces.SCHEMA}, not {cmd.args['surface']!r}")
    s, said = surfaces.read(cmd.args["surface"])
    if said:
        return Refusal(BAD_VALUE, f"surface {cmd.id}: {'; '.join(said)}")
    why = store.refusal()
    if why:
        return Refusal(REFUSED, why)
    if held and _open_on(store, cmd.id) is None:
        return Refusal(REFUSED, NOT_OPEN.format(tag=cmd.id))

    def land() -> dict[str, Any]:
        e = _open_on(store, cmd.id)
        if held:
            if e is not None:
                e.draft = s
        else:
            store.set(cmd.id, s)
            if e is not None:
                e.draft = None
        return {"verb": cmd.verb, "id": cmd.id, "held": held}
    return land


def _marks(v: Any) -> tuple[tuple[float, float, int], ...] | None:
    if not isinstance(v, list) or len(v) > MAX_MARKS:
        return None
    out = []
    for m in v:
        if (not isinstance(m, list | tuple) or len(m) != 3 or not finite(m[0]) or not finite(m[1])
                or isinstance(m[2], bool) or m[2] not in MARK_KINDS):
            return None
        out.append((float(m[0]), float(m[1]), int(m[2])))
    return tuple(out)


def _editor(store: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    args = cmd.args
    for k in ("open", *FLAGS):
        if k in args and not isinstance(args[k], bool):
            return Refusal(BAD_VALUE, f"surface_editor {cmd.id} takes {k} as true or false, "
                                      f"not {args[k]!r}")
    at = args.get("slice", 0)
    if isinstance(at, bool) or not isinstance(at, int) or at < 0:
        return Refusal(BAD_VALUE, f"surface_editor {cmd.id} takes slice as a whole number from "
                                  f"0, not {at!r}")
    marks = _marks(args["marks"]) if "marks" in args else ()
    if marks is None:
        return Refusal(BAD_VALUE, f"surface_editor {cmd.id} takes marks as a list of at most "
                                  f"{MAX_MARKS} [x, y, kind], kind one of "
                                  f"{', '.join(map(str, MARK_KINDS))}, not {args['marks']!r}")
    if args.get("open") is False:
        def close() -> dict[str, Any]:
            if _open_on(store, cmd.id) is not None:
                store.editing = None
            return {"verb": cmd.verb, "id": cmd.id, "open": False}
        return close
    if args.get("open") is not True and _open_on(store, cmd.id) is None:
        return Refusal(REFUSED, NOT_OPEN.format(tag=cmd.id))

    def land() -> dict[str, Any]:
        e = _open_on(store, cmd.id)
        if e is None:
            e = store.editing = Editing(cmd.id)
        for k in FLAGS:
            if k in args:
                setattr(e, k, args[k])
        if "slice" in args:
            e.slice = at
        if "marks" in args:
            e.marks = marks
        return {"verb": cmd.verb, "id": cmd.id, "open": True}
    return land
