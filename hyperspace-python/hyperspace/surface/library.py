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

Each is a batch of its own, in no gesture, and is the ``panel`` role's only
(`clients.VERBS_OF`). Its undo step is the library's, where the library has
one: a load, a step, a reset and a new are one step each on the stack that
watches the group (`Library._push`); a save changes no value and is none.
What the library refuses at landing (a shared library gone missing, a full
disk) is said on its own warning line (`Library.error`), as it says any
failed call, and the reply carries the same words.

`read(surface, by, group)` is what a strip shows of a group: its current
patch, whether its values have moved off it, whether that patch has a file,
its default, and the deck as the panel says it.

Imports `library` and the package's `refusal`."""

from __future__ import annotations

import math
from collections.abc import Callable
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
    if group not in lib.groups() and group != LOADABLE:
        return Refusal(REFUSED, f"the library keeps no patches of {group}")
    if cmd.verb in LOADS and group == LOADABLE and not air and on_air(surface, deck):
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
