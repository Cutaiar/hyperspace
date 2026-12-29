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

A save of the loadable patches (``save``, ``save_as``, ``save_new``) writes
the GRAPH layout its ``layout`` carries: the saving client's own positions
over the deck's loaded patch's map (``{node id: [x, y]}``, null for a node
it has forgotten), and ``token`` and ``serial``, the map they were laid
over as the client's graph read named it, as ``save_patch``'s
(`carried_arg`, `carrying`). Where another load has landed since, the
layout is not written: the save writes what it would for a client with no
layout, the layout a panel kept over the map now (``keep_layout``), else
the map as the engine holds it.

The files' own verbs write a file and make **no undo step** (the trash is
their net, ARCHITECTURE §3.10):

- ``rename_patch``: the patch ``name`` of a renamable group (`RENAMABLE`)
  called ``to`` (`Library.rename`: the file, the name inside it, the meta
  controller's bank where it names it);
- ``trash``: the patch ``name`` sent to the trash (`Library.delete`);
- ``restore``: the trashed file the id names (its path, as `trash` lists
  it) put back (`Library.restore_trash`, never over a file);
- ``empty_trash``, named by no id: every file the trash lists deleted for
  good (`Library.empty_trash`);
- ``move_patch``: the loadable patch ``name`` moved into ``folder`` (``""``: the
  top) (`Library.move`);
- ``save_new``: the client's deck saved as a new loadable patch ``name``,
  never over a file, taking the next empty pad (`MetaState.save_named`); with
  ``folder`` the name is one leaf, a ``/`` in it part of the name
  (`harmless`), saved in that folder; with no ``name``, the name grown from
  the loaded patch's (`MetaState.save_new`, as a press of
  ``preset.save_new`` saves);
- ``retake``, on the loadable patches: a new thumbnail of the client's deck's
  picture for the patch that deck holds (`Library.retake`); the patch's file
  is not written. Refused while that patch has no file;
- ``launch_opens``, on the loadable patches: what a launch opens on this
  Mac from the next launch on, ``opens`` one of `library.LAUNCH_OPENS`
  (`Library.set_launch`).

A verb that loads (``load``, ``step``, ``reset``, ``new``) lands a loadable
patch **off air** unless it says ``air``: on a deck that is on air it is
refused, so a client never replaces the look the room sees by default. With
no meta controller the one deck is on air. A module's group loads wherever
the client is: its strip steps a module's patches on the deck that shows them.

``load`` with ``off_air`` loads a loadable patch onto the deck **off air**,
whichever deck the client is on, by the meta controller's road
(`DeckMetaState.load_named`, a pad's): refused while the crossfader is between
its ends or fading, and where there is no deck off air; the library says what
loaded on its status line. With no meta controller it loads onto the
client's one deck, as a pick always could. A ``load``'s reply names the deck it landed
on (``deck``, the panel's words for it) where there are two.

Each is a batch of its own, in no gesture, and is the ``panel`` role's only
(`clients.VERBS_OF`). Its undo step is the library's, where the library has
one: a load, a step, a reset and a new are one step each on the stack that
watches the group (`Library._push`); a save changes no value and is none.
What the library refuses at landing (a shared library gone missing, a full
disk) is said on its own warning line (`Library.error`), as it says any
failed call, and the reply carries the same words.

`read(surface, by, group)` is what a strip shows of a group: its current
patch and the folder it is in, whether its values have moved off it,
whether that patch has a file, its default, and the deck as the panel says
it and whether it is on air. `listing(surface, by, group)` is the
group's patches by name, and `trash(surface,
by)` the files the trash holds, each with its group's word; both list a
folder, so they are asked on a poll, never once a frame. `lines(surface,
by)` is the library's warning, error and status lines, the meta controller's
save and where the library is (`where`). `files(surface, by, group)`
is what a file dialog opens on: the group's folder, the folder its current
patch's file is in, its patches by name, the name a new save would take, and
the name a file is listed by; it reads the disk, so it is asked when a dialog
opens or answers, never once a frame. `folders(surface, by)` is every folder
under the loadable patches', empty ones too (`Library.folders`); it walks
them, so it is asked on a poll. `recent(surface, by)` is this Mac's recent
loadable patches, the newest first (`Library.recent`); it reads a file and
lists a folder, so it is asked when a start screen opens, never once a frame.

Imports `library`, `groupwords` and the package's `clients`, `commands` and `refusal`."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ..groupwords import group_word
from ..library import (
    LAUNCH_OPENS,
    LAUNCH_STARTUP,
    LOADABLE,
    NO_LIBRARY,
    RENAMABLE,
    LibraryError,
    carried,
    fold_folder,
    harmless,
    layout_map,
    saving,
)
from .clients import PANEL
from .commands import FILE_VERBS as FILES
from .refusal import BAD_COMMAND, BAD_VALUE, NOTHING, REFUSED, ROLE, Refusal

LOADS = ("load", "step", "reset", "new")    # the verbs that load: off air unless they say air

Landing = Callable[[], dict[str, Any]]


def _panel_only(by: Any, what: str) -> Refusal | None:
    """A role other than the panel's may not read `what` (a folder's files and paths)."""
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not read {what}")
    return None


def library_of(deck: Any) -> Any:
    """The library as `deck` sees it (`LoadedPatch.lib`, a `DeckLibrary`), or None."""
    return getattr(getattr(deck, "loaded_patch", None), "lib", None)


def bad_group(group: Any) -> Refusal | None:
    """Why `group` names no group: not words, or words a file's path could take apart."""
    if not isinstance(group, str) or not group.strip() or "/" in group or "\\" in group \
            or group.startswith("."):
        return Refusal(BAD_COMMAND, f"a library group is a group's name, not {group!r}")
    return None


def layout_arg(verb: str, given: Any) -> dict[str, list[float] | None] | Refusal:
    """A saving verb's ``layout`` read: node ids to [x, y] (made whole layout
    units, as a panel puts them) or null."""
    if not isinstance(given, Mapping):
        return Refusal(BAD_VALUE, f"{verb} takes layout as node ids to [x, y], not {given!r}")
    out: dict[str, list[float] | None] = {}
    for k, v in given.items():
        if isinstance(k, str) and v is None:
            out[k] = None
            continue
        if (not isinstance(k, str) or not isinstance(v, (list, tuple)) or len(v) != 2
                or not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                           and math.isfinite(x) for x in v)):
            return Refusal(BAD_VALUE, f"{verb} takes layout as node ids to [x, y], "
                                      f"not {k!r}: {v!r}")
        out[k] = [round(float(v[0])), round(float(v[1]))]
    return out


def carried_arg(verb: str, args: Any) -> tuple[dict[str, Any], tuple[int, int] | None] | Refusal:
    """A saving verb's ``layout`` (`layout_arg`) and the map it was laid
    over: ``token`` and ``serial`` as the client's graph read named that map
    (`graphmodel.LayoutMap`), both or neither; neither, the map as the save
    finds it."""
    laid = layout_arg(verb, args.get("layout", {}))
    if isinstance(laid, Refusal):
        return laid
    token, serial = args.get("token"), args.get("serial")
    if token is None and serial is None:
        return laid, None
    if not isinstance(token, int) or isinstance(token, bool):
        return Refusal(BAD_VALUE, f"{verb} takes token as a whole number, not {token!r}")
    if not isinstance(serial, int) or isinstance(serial, bool):
        return Refusal(BAD_VALUE, f"{verb} takes serial as a whole number, not {serial!r}")
    return laid, (token, serial)


def carrying(lp: Any, given: tuple[dict[str, Any], tuple[int, int] | None]) -> Any:
    """What a save carrying `given` (`carried_arg`) lands under: its layout
    over loaded patch `lp`'s map (`library.carried` under `saving`) when the
    map is still the one it was laid over; over another map (another load
    landed first) nothing, so the save writes what it would for a client
    that carried none: the layout a panel kept over this map, else the map."""
    laid, over = given
    m = layout_map(lp) if lp is not None else None
    if m is None or (over is not None and (m.token, m.serial) != over):
        return contextlib.nullcontext()
    return saving(carried(lp, laid))


def _carrying(lib: Any, given: tuple[dict[str, Any], tuple[int, int] | None],
              call: Callable[[], Any]) -> Callable[[], Any]:
    """`call` under the layout a save carries (`carrying`), the loaded
    patch's map as it is when the save lands."""
    def run() -> Any:
        with carrying(getattr(lib, "loaded_patch", None), given):
            return call()
    return run


def on_air(surface: Any, deck: Any) -> bool:
    """Is `deck` what the room sees? With no meta controller, its one deck is."""
    meta = surface.meta
    return meta is None or getattr(meta, "on_air", None) is deck


def read(surface: Any, by: Any, group: str, *, dirty: bool = True) -> dict[str, Any] | Refusal:
    """Group `group` of client `by`'s deck as a strip shows it. Whether its
    values have moved off its patch compares them all (a loadable patch's
    whole graph): with `dirty` false it is not asked, and ``dirty`` is None.
    ``desk_notes``: the desk rows the last load of a loadable patch dropped,
    in words (none for a module's group)."""
    if (why := bad_group(group)) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    loaded = getattr(lib, "loaded_patch", None) if group == LOADABLE else None
    moved: bool | None = None
    if dirty:
        try:
            moved = lib.reg is not None and lib.is_dirty(group)
        except (LibraryError, OSError):
            moved = False
    cur = lib.current(group)
    return {
        "group": group,
        "deck": surface.words(deck) if surface.meta is not None else None,
        "on_air": on_air(surface, deck),
        "current": cur,
        "folder": lib.folder_of(group, cur)[0],
        "kind": group in lib.kinds,
        "default": lib.default_name(group),
        "dirty": None if moved is None else bool(moved),
        "unsaved": lib.unsaved(group),
        "new": loaded is not None,
        "desk_notes": [str(n) for n in getattr(loaded, "desk_notes", None) or ()],
    }


def listing(surface: Any, by: Any, group: str) -> list[str] | Refusal:
    """Group `group`'s patches by name on client `by`'s deck (`Library.list`).
    It lists a folder.
    A folder that cannot be listed is said on the library's error line."""
    if (why := bad_group(group) or _panel_only(by, "the library's files")) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    try:
        return lib.list(group)
    except (LibraryError, OSError) as e:
        lib.error = f"library: {e}"
        return Refusal(REFUSED, lib.error)


def trash(surface: Any, by: Any) -> list[dict[str, str]] | Refusal:
    """The files the trash holds, newest first (`Library.trash`), each its
    ``path`` (what ``restore`` names), ``group``, ``tag`` (the group's word),
    ``name``, ``when`` and ``folder``. It lists a folder."""
    if (why := _panel_only(by, "the trash")) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    try:
        items = lib.trash()
    except OSError as e:
        lib.error = f"library: {e}"
        return Refusal(REFUSED, lib.error)
    return [{"path": str(t.path), "file": t.path.name, "group": t.group,
             "tag": group_word(t.group), "name": t.name, "when": t.when, "folder": t.folder}
            for t in items]


def lines(surface: Any, by: Any, *, dirty: bool = True) -> dict[str, Any] | Refusal:
    """The library's lines on client `by`'s deck (``warning``, ``error``,
    ``status``), how many times each of ``status`` and ``warning`` was said
    (``said``: the same words said again are news again), why the meta
    controller's last save failed (``meta``, "" while it saves), ``where``
    (`where`), ``machine``, the folder this Mac's
    own files are kept in (`Library.machine`), and ``launch``, what a launch
    opens here (`Library.launch`). Cheap enough to read a frame."""
    if (why := _panel_only(by, "the library's lines")) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    saver = getattr(getattr(lib, "base", lib), "meta_saver", None)
    return {"warning": lib.warning, "error": lib.error, "status": lib.status,
            "said": {k: int(v) for k, v in (getattr(lib, "said", None) or {}).items()},
            "meta": str(getattr(saver, "error", "") or ""),
            "where": where(lib), "machine": str(getattr(lib, "machine", lib.home)),
            "launch": getattr(lib, "launch", LAUNCH_STARTUP)}


def where(lib: Any) -> list[list[Any]]:
    """Where the library is, as the SYSTEM page says it: each line its words
    and whether it is an error. The library's root and, when it is elsewhere,
    the machine home; a shared library that was not there at launch says so,
    an error, for as long as the app runs."""
    root = lib.home
    machine = getattr(lib, "machine", root)
    missing = getattr(lib, "missing", None)
    if missing is not None and missing.name == NO_LIBRARY:
        out = [[("library: none set — saves are off (put library.path in "
                 "machine.json, then restart)"), True]]
    elif missing is not None:
        out = [[f"library: {missing} — not found, saves are off (restart once it is there)", True]]
    else:
        out = [[f"library: {root}", False]]
    if machine != root:
        out.append([f"machine: {machine}", False])
    return out


def folders(surface: Any, by: Any) -> list[str] | Refusal:
    """Every folder under the loadable patches' on client `by`'s deck, every
    folder down, spelled as on disk, empty ones too (`Library.folders`)."""
    if (why := _panel_only(by, "the library's folders")) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    try:
        return lib.folders()
    except (LibraryError, OSError) as e:
        lib.error = f"library: {e}"
        return Refusal(REFUSED, lib.error)


def recent(surface: Any, by: Any) -> list[str] | Refusal:
    """This Mac's recent loadable patches by listed name, the newest first,
    then the rest of the library by the file written last (`Library.recent`
    with ``fill``), `library.RECENT_KEPT` at most."""
    if (why := _panel_only(by, "the recent patches")) is not None:
        return why
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no library")
    try:
        return lib.recent(fill=True)
    except (LibraryError, OSError) as e:
        lib.error = f"library: {e}"
        return Refusal(REFUSED, lib.error)


def files(surface: Any, by: Any, group: str, *, off_air: bool = False,
          at: str | None = None) -> dict[str, Any] | Refusal:
    """Group `group`'s files as a file dialog opens on them, on client `by`'s
    deck, or with `off_air` the deck off air's (the client's own where there is
    none): ``home``, the group's folder; ``folder``, the folder its current
    patch's file is in, else ``home``; ``current``; ``items``, its patches by
    name; for the loadable patches ``save_name``, the name a one-press save of
    the client's deck would give (`MetaState.next_save_name`); and with `at`, a
    file's path, ``at``: the name that file is listed by (`Library.name_at`),
    None for a file that is no patch of the group, ``there``: whether a file is
    there, and ``save_name``'s for it, ``saves_as``: the name a save at that
    place takes, None for a place outside the group's folder. So a dialog's
    pick is read where the library is, never by the panel's process."""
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
        out["save_name"] = own.meta_state.next_save_name()
    if at is not None:
        out["at"] = lib.name_at(Path(at), group)
        out["there"] = Path(at).exists()
        out["saves_as"] = save_name(home, Path(at))
    return out


def save_name(home: Path, path: Path) -> str | None:
    """The patch name a file picked in a save dialog stands for: its folder under
    the group's folder `home` and its file name less ``.json`` (``party/moo final``);
    None for a place outside that folder."""
    path = Path(path)
    stem = path.name[:-5] if path.name.lower().endswith(".json") else path.name
    try:
        rel = path.parent.resolve().relative_to(Path(home).resolve())
    except (ValueError, OSError):
        return None
    folder = rel.as_posix()
    if not stem.strip():
        return None
    return stem if folder in ("", ".") else f"{folder}/{stem}"


def check(surface: Any, deck: Any, cmd: Any) -> Landing | Refusal:
    """Library verb `cmd` checked on `deck`: its landing, or why not."""
    words = surface.words(deck)
    lib = library_of(deck)
    if lib is None:
        return Refusal(REFUSED, f"{words} has no library")
    if cmd.verb in FILES:
        return _file(lib, cmd)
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
    laid = carried_arg(verb, args)
    if isinstance(laid, Refusal):
        return laid
    if verb == "load":
        name = args["name"]
        if name not in lib.list(group):
            return Refusal(NOTHING, f"no patch {name!r} in {group}")
        land = _landing(lib, verb, group, lambda: lib.load(group, name), name)
        if surface.meta is None:
            return land
        return lambda: {**land(), "deck": words}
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
        return _landing(lib, verb, group, _carrying(lib, laid, lambda: lib.overwrite(group)), cur)
    name = args["name"]
    if not name.strip():
        return Refusal(BAD_VALUE, "a patch needs a name")
    return _landing(lib, verb, group, _carrying(lib, laid, lambda: lib.save_as(group, name)), name)


def _file(lib: Any, cmd: Any) -> Landing | Refusal:
    """A files' verb `cmd` checked on library `lib`: its
    landing, or why not. A folder that cannot be listed while it is checked
    is said on the library's error line and refused; what the library
    refuses as it lands is said on its warning line (a rename, a restore, an
    empty, a save anew) or its error line (the rest), and the reply says it."""
    try:
        return _file_checked(lib, cmd)
    except (LibraryError, OSError) as e:
        lib.error = f"library: {e}"
        return Refusal(REFUSED, lib.error)


def _file_checked(lib: Any, cmd: Any) -> Landing | Refusal:
    verb, group, args = cmd.verb, cmd.id, cmd.args
    if verb == "empty_trash":
        return _landing(lib, verb, "", lambda: {"gone": lib.empty_trash()}, warn=True)
    if verb == "restore":
        item = next((t for t in lib.trash() if str(t.path) == group), None)
        if item is None:
            return Refusal(NOTHING, f"no file {group} in the trash")
        return _landing(lib, verb, item.group,
                        lambda: {"name": lib.restore_trash(item)}, warn=True, at=group)
    if (why := bad_group(group)) is not None:
        return why
    if verb == "save_new":
        if group != LOADABLE:
            return Refusal(REFUSED, f"save_new saves a loadable patch; {group} is a module's")
        name, folder = args.get("name"), args.get("folder")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            return Refusal(BAD_VALUE, "a patch needs a name")
        if folder is not None and not isinstance(folder, str):
            return Refusal(BAD_VALUE, f"save_new takes folder as words, not {folder!r}")
        if folder is not None and name is None:
            return Refusal(BAD_VALUE, "save_new takes folder with a name to save under in it")
        if folder is not None and name is not None:
            name = harmless(name.strip())
            name = f"{folder}/{name}" if folder else name
        laid = carried_arg(verb, args)
        if isinstance(laid, Refusal):
            return laid

        def save() -> dict[str, Any]:
            state = lib.meta_state
            # said on the library's own lines
            if not (state.save_new() if name is None else state.save_named(name)):
                raise RuntimeError(state.bank_error or f"{name or 'the patch'}: not saved")
            return {"name": lib.current(LOADABLE)}
        return _landing(lib, verb, group, _carrying(lib, laid, save), warn=True)
    if verb == "launch_opens":
        opens = args["opens"]
        if group != LOADABLE:
            return Refusal(REFUSED, f"launch_opens says which loadable patch a launch opens; "
                                    f"{group} is a module's")
        if opens not in LAUNCH_OPENS:
            return Refusal(BAD_VALUE, f"launch_opens takes opens as one of "
                                      f"{', '.join(LAUNCH_OPENS)}, not {opens!r}")
        return _landing(lib, verb, group, lambda: {"opens": lib.set_launch(opens)}, warn=True)
    if verb == "retake":
        if group != LOADABLE:
            return Refusal(REFUSED, f"retake takes a loadable patch's thumbnail; {group} "
                                    "is a module's")
        cur = lib.current(group)
        if cur is None or lib.unsaved(group) or lib.path_of(group, cur) is None:
            return Refusal(NOTHING, "no thumbnail to retake: this patch has no file yet — "
                                    "save it first")
        return _landing(lib, verb, group, lambda: {"name": cur, "path": str(lib.retake())},
                        warn=True)
    name = args["name"]
    if name not in lib.list(group):
        return Refusal(NOTHING, f"no patch {name!r} in {group}")
    if verb == "trash":
        return _landing(lib, verb, group, lambda: {"name": name, "trashed": lib.delete(group, name)})
    if verb == "rename_patch":
        to = args["to"]
        if group not in RENAMABLE:
            return Refusal(REFUSED, f"{group_word(group)}: only a loadable patch or a patch "
                                    "is renamed")
        if not to.strip():
            return Refusal(BAD_VALUE, "a patch needs a name")
        return _landing(lib, verb, group, lambda: (lib.rename(group, name, to),
                                                   {"name": to, "was": name})[1], warn=True)
    folder = args["folder"]
    if group != LOADABLE:
        return Refusal(REFUSED, f"move_patch moves a loadable patch; {group} has no folders")
    if not isinstance(folder, str):
        return Refusal(BAD_VALUE, f"move_patch takes folder as words, not {folder!r}")
    key = fold_folder(folder.strip().strip("/"))
    if key is None or (key and key not in {fold_folder(f) for f in lib.folders()}):
        return Refusal(NOTHING, f"no folder {folder!r} in {LOADABLE}")
    return _landing(lib, verb, group, lambda: {"name": name, "path": str(lib.move(name, folder))})


def _off_air(surface: Any, name: str) -> Landing | Refusal:
    """Loadable patch `name` loaded onto the deck off air by the meta
    controller's road (`DeckMetaState.load_named`), or why not."""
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
             name: str | None = None, *, warn: bool = False, at: str | None = None) -> Landing:
    """Landing `call`: what the group's current patch is after it, and what
    a files' verb's `call` returns. What the library raises is said on its
    error line (`warn`: its warning line) and raised on, so the reply says it.
    `at` is the id the reply names, where it is not the group."""
    def land() -> dict[str, Any]:
        try:
            got = call()
        except (LibraryError, OSError) as e:
            if warn:
                lib.say(warning=f"library: {e}")
                raise RuntimeError(lib.warning) from e
            lib.error = f"library: {e}"
            raise RuntimeError(lib.error) from e
        out: dict[str, Any] = {"verb": verb, "id": at if at is not None else group,
                               "current": lib.current(group) if group else None}
        if verb in FILES:
            out.update(got)
            return out
        if verb == "load" and isinstance(got, list):
            out["missing"] = got
        if name is not None:
            out["name"] = name
        return out
    return land
