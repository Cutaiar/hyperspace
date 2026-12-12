"""The library's verbs and its read: a client's deck's loadable patches and
module presets, through `Library`'s own calls.

Each verb names a **group** as its id: a module's group (``bloom``, ``lfo``)
or ``loadable``, the loadable patches (`library.LOADABLE`, a whole look).

- ``load``: the patch ``name`` of the group;
- ``step``: the next (``by`` 1) or previous (``by`` −1) patch in the group's
  list, round from the end (`Library.next`, `prev`);
- ``reset``: the group's default patch, else its fresh values;
- ``new``: a new loadable patch, its nodes laid out from ``at`` (layout units,
  `LoadedPatch.new`); the loadable patches only;
- ``save``: the group's values written over its current patch
  (`Library.overwrite`); refused while none is current, or while the loaded
  patch was never opened from a file (`Library.unsaved`), whose name a save
  would write over: that is ``save_as``'s;
- ``save_as``: the group's values written as the patch ``name``, made current.

A verb that loads (``load``, ``step``, ``reset``, ``new``) lands a loadable
patch **off air** unless it says ``air``: on a deck that is on air it is
refused, so a client never replaces the look the room sees by default. With
no meta controller the one deck is on air. A module's group loads wherever
the client is: its strip steps a module's patches on the deck that shows them.

``load`` with ``off_air`` loads a loadable patch onto the deck **off air**,
whichever deck the client is on, by the meta controller's road
(`DeckInstall.load_named`, a pad's): refused while the crossfader is between
its ends or fading, and where there is no deck off air; the library says what
loaded on its status line. With no meta controller it loads onto the
client's one deck, as a pick always could.

Each is a batch of its own, in no gesture, and is the ``panel`` role's only
(`clients.VERBS_OF`). Its undo step is the library's, where the library has
one: a load, a step, a reset and a new are one step each on the stack that
watches the group (`Library._push`); a save changes no value and is none.
What the library refuses at landing (a shared library gone missing, a full
disk) is said on its own warning line (`Library.error`), as it says any
failed call, and the reply carries the same words.

`read(surface, by, group)` is what a strip shows of a group: its current
patch, whether its values have moved off it, whether that patch has a file,
its default, and the deck as the panel says it. `files(surface, by, group)`
is what a file dialog opens on: the group's folder, the folder its current
patch's file is in, its patches by name, the name a new save would take, and
the name a file is listed by; it reads the disk, so it is asked when a dialog
opens or answers, never once a frame.

Imports `library` and the package's `refusal`."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..library import LOADABLE, LibraryError
from .refusal import BAD_COMMAND, BAD_VALUE, NOTHING, REFUSED, Refusal

LOADS = ("load", "step", "reset", "new")    # the verbs that load: off air unless they say air

Landing = Callable[[], dict[str, Any]]


def library_of(deck: Any) -> Any:
    """The library as `deck` sees it (`LoadedPatch.lib`, a `DeckLibrary`), or None."""
    return getattr(getattr(deck, "loaded_patch", None), "lib", None)


def bad_group(group: Any) -> Refusal | None:
    """Why `group` names no group: not words, or words a file's path could take apart."""
    if not isinstance(group, str) or not group.strip() or "/" in group or "\\" in group \
            or group.startswith("."):
        return Refusal(BAD_COMMAND, f"a library group is a group's name, not {group!r}")
    return None


def on_air(surface: Any, deck: Any) -> bool:
    """Is `deck` what the room sees? With no meta controller, its one deck is."""
    meta = surface.meta
    return meta is None or getattr(meta, "on_air", None) is deck


def read(surface: Any, by: Any, group: str) -> dict[str, Any] | Refusal:
    """Group `group` of client `by`'s deck as a strip shows it."""
    if (why := bad_group(group)) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    loaded = getattr(lib, "loaded_patch", None) if group == LOADABLE else None
    try:
        dirty = lib.reg is not None and lib.is_dirty(group)
    except (LibraryError, OSError):
        dirty = False
    return {
        "group": group,
        "deck": surface.words(deck) if surface.meta is not None else None,
        "current": lib.current(group),
        "kind": group in lib.kinds,
        "default": lib.default_name(group),
        "dirty": bool(dirty),
        "unsaved": lib.unsaved(group),
        "new": loaded is not None,
    }


def files(surface: Any, by: Any, group: str, *, off_air: bool = False,
          at: str | None = None) -> dict[str, Any] | Refusal:
    """Group `group`'s files as a file dialog opens on them, on client `by`'s
    deck, or with `off_air` the deck off air's (the client's own where there is
    none): ``home``, the group's folder; ``folder``, the folder its current
    patch's file is in, else ``home``; ``current``; ``items``, its patches by
    name; for the loadable patches ``save_name``, the name a one-press save of
    the client's deck would give (`Install.next_save_name`); and with `at`, a
    file's path, ``at``: the name that file is listed by (`Library.name_at`),
    None for a file that is no patch of the group."""
    if (why := bad_group(group)) is not None:
        return why
    if not isinstance(off_air, bool):
        return Refusal(BAD_VALUE, f"files takes off_air as true or false, not {off_air!r}")
    if at is not None and (not isinstance(at, str) or not at):
        return Refusal(BAD_VALUE, f"files takes at as a file's path, not {at!r}")
    deck = surface.deck_of(by)
    own = library_of(deck)
    if own is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    lib, shown = own, deck
    if off_air and surface.meta is not None:
        where = surface.meta.off_air_project()
        if where is not None:
            lib, shown = where.lib, surface.meta.off_air
    home = lib.home / group
    cur = lib.current(group)
    try:
        path = lib.path_of(group, cur) if cur else None
    except (LibraryError, OSError):
        path = None
    out: dict[str, Any] = {
        "group": group,
        "deck": surface.words(shown) if surface.meta is not None else None,
        "home": str(home),
        "folder": str(path.parent if path is not None and path.parent.is_dir() else home),
        "current": cur,
        "items": lib.list(group),
    }
    if group == LOADABLE:
        out["save_name"] = own.install.next_save_name()
    if at is not None:
        out["at"] = lib.name_at(Path(at), group)
    return out


def check(surface: Any, deck: Any, cmd: Any) -> Landing | Refusal:
    """Library verb `cmd` checked on `deck`: its landing, or why not."""
    words = surface.words(deck)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{words} has no library")
    group, args = cmd.id, cmd.args
    if (why := bad_group(group)) is not None:
        return why
    air = args.get("air", False)
    if not isinstance(air, bool):
        return Refusal(BAD_VALUE, f"{cmd.verb} {group} takes air as true or false, not {air!r}")
    off_air = args.get("off_air", False)
    if not isinstance(off_air, bool):
        return Refusal(BAD_VALUE, f"{cmd.verb} {group} takes off_air as true or false, "
                                  f"not {off_air!r}")
    if off_air and (cmd.verb != "load" or group != LOADABLE):
        return Refusal(REFUSED, f"off_air loads a loadable patch: load {LOADABLE}, "
                                f"not {cmd.verb} {group}")
    if group not in lib.groups() and group != LOADABLE:
        return Refusal(REFUSED, f"the library keeps no patches of {group}")
    if off_air and surface.meta is not None:
        return _off_air(surface, args["name"])
    if cmd.verb in LOADS and group == LOADABLE and not air and not off_air \
            and on_air(surface, deck):
        return Refusal(REFUSED, f"{words} is on air: a loadable patch loads off air; "
                                "say air to load it on air")
    verb = cmd.verb
    if verb == "load":
        name = args["name"]
        if name not in lib.list(group):
            return Refusal(NOTHING, f"no patch {name!r} in {group}")
        return _landing(lib, verb, group, lambda: lib.load(group, name), name)
    if verb == "step":
        by = args["by"]
        if by not in (1, -1) or isinstance(by, bool):
            return Refusal(BAD_VALUE, f"step {group} takes by as 1 or -1, not {by!r}")
        if not lib.list(group):
            return Refusal(NOTHING, f"no patches in {group} to step through")
        return _landing(lib, verb, group, lambda: lib.next(group) if by > 0 else lib.prev(group))
    if verb == "reset":
        return _landing(lib, verb, group, lambda: lib.reset(group))
    if verb == "new":
        loaded = getattr(lib, "loaded_patch", None)
        if group != LOADABLE or loaded is None:
            return Refusal(REFUSED, f"new makes a loadable patch; {group} is a module's")
        at = args.get("at", (0.0, 0.0))
        if (not isinstance(at, (list, tuple)) or len(at) != 2
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                           and math.isfinite(v) for v in at)):
            return Refusal(BAD_VALUE, f"new takes at as two numbers, not {at!r}")
        return _landing(lib, verb, group, lambda: loaded.new((float(at[0]), float(at[1]))))
    if verb == "save":
        cur = lib.current(group)
        if cur is None:
            return Refusal(NOTHING, f"no patch of {group} is loaded: save_as names one")
        if lib.unsaved(group):
            return Refusal(REFUSED, f"{cur} was never opened from a file: save_as names it, "
                                    "so no file of that name is written over")
        return _landing(lib, verb, group, lambda: lib.overwrite(group), cur)
    name = args["name"]
    if not name.strip():
        return Refusal(BAD_VALUE, "a patch needs a name")
    return _landing(lib, verb, group, lambda: lib.save_as(group, name), name)


def _off_air(surface: Any, name: str) -> Landing | Refusal:
    """Loadable patch `name` loaded onto the deck off air by the meta
    controller's road (`DeckInstall.load_named`), or why not."""
    meta = surface.meta
    if (why := meta.bars_load()) is not None:
        return Refusal(REFUSED, f"{name}: {why}")
    where = meta.off_air_project()
    if where is None:
        return Refusal(REFUSED, f"{name}: not loaded — there is no deck off air to load")
    lib = where.lib
    if name not in lib.list(LOADABLE):
        return Refusal(NOTHING, f"no patch {name!r} in {LOADABLE}")
    deck = meta.off_air

    def land() -> dict[str, Any]:
        error, warned = lib.error, (getattr(lib, "said", None) or {}).get("warning")
        if where.load_named(name) is None:      # said on the library's own lines
            now = (getattr(lib, "said", None) or {}).get("warning")
            why = (lib.error if lib.error != error else "") or (lib.warning if now != warned else "")
            raise RuntimeError(why or f"{name}: not loaded")
        return {"verb": "load", "id": LOADABLE, "current": lib.current(LOADABLE),
                "name": name, "deck": surface.words(deck)}
    return land


def _landing(lib: Any, verb: str, group: str, call: Callable[[], Any],
             name: str | None = None) -> Landing:
    """Landing `call`: what the group's current patch is after it. What the
    library raises is said on its warning line and raised on, so the reply says it."""
    def land() -> dict[str, Any]:
        try:
            got = call()
        except (LibraryError, OSError) as e:
            lib.error = f"library: {e}"
            raise RuntimeError(lib.error) from e
        out: dict[str, Any] = {"verb": verb, "id": group, "current": lib.current(group)}
        if verb == "load" and isinstance(got, list):
            out["missing"] = got
        if name is not None:
            out["name"] = name
        return out
    return land
