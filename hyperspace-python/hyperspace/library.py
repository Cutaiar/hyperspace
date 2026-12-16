"""The loadable patch & project library — the Ableton model over the registry.

Two kinds of file, both plain JSON you can open in a text editor:

  module preset   one registry *group* (view, camera, band…): a patch of one
                  group, ``<root>/patches/<group>/``,
                  ``{"schema": "hyperspace.patch/6", "name", "group",
                  "values": {id: base}}`` (an older patch or a
                  ``hyperspace.preset/1`` is refused, the tool's to lift),
                  produced by ``Registry.snapshot
                  (group)`` and applied with ``Registry.restore``. The
                  analyzer's loadable patches also carry ``layout``:
                  restore hands the layout to a hook registered with
                  ``on_layout`` *before* the values, so a loadable patch can
                  rebuild its params first, and a save asks the group's
                  ``extra`` hook for it.
  install file    the meta controller's file, one per install:
                  ``installs/<name>.json``, ``{"schema": "hyperspace.install/1",
                  "name", "note", "startup", "bank", "plays", "tuning", "modules",
                  "layout"}``. ``tuning`` is the meta controller's values (a
                  show's ``session``); ``plays`` is the playlist a launch
                  starts.
  project         the show, the file before the install file
                  (``hyperspace.project/2`` or ``/3``, ``*.hyp.json``): not
                  read — refused in words naming tools/migrate_library.py,
                  which writes each as its install file
                  (`tools/migration/shows.py`). An install file holds what a
                  show did — the meta controller's values under ``tuning``,
                  ``modules`` (the meta controller groups' module presets: the
                  band strip's scene and layout), and the **bank**:
                  twenty-four pointers to loadable patch files (``SLOTS``;
                  loadable.py), the desk's pads — the APC40's clip rows 1, 4
                  and 5 load one each (``Install.load_slot``), F1–F8 the first
                  eight (``F_KEYS``), ⇧F1–F8 save the live state *as* it
                  (``save_slot``); ``startup`` is the loadable patch Home
                  brings up (``Install.home``) and a launch opens with. The
                  file holds the bank only as far as its last filled slot,
                  never fewer than eight entries (``bank_doc``). A module the install names by a
                  loadable patch that carries a ``layout`` gets that layout
                  back on load, the same road a strip load takes. The bus
                  cuts and the hands' and clouds' looks are each loadable
                  patch's.

A third kind of document is *not* the library's own format but goes
through the same doors: a **document kind** registered with ``kind()``
— the loadable patches, ``hyperspace.loadable/15`` under ``loadable/``,
which loadable.py's ``LoadedPatch`` loads and writes (the
one kind: the routing loadable patches are loadable patches). For such a group the
library does the file half — list, load / save as / delete / rename, the
dirty dot, the watch — and the kind's hooks do the document half:
``load(doc, path)`` applies it, ``document(name)`` is what a save
writes, ``signature()`` is what ``is_dirty`` compares. One strip
(ui_loadable.py) then serves every group.

Library layout — **one tier**: every loadable patch is the user's,
listed, loaded, renamed and deleted alike. Nothing ships in the wheel,
nothing is "factory", nothing is hidden; a fresh library is empty, and
the app starts on a blank loadable patch in an unsaved show.

  $HYPERSPACE_HOME/<group>/<slug>.json       module presets (default ~/Hyperspace,
                                 or the [library] path)
  $HYPERSPACE_HOME/loadable/[<folder>/…/]<slug>.json
                                 loadable patches, in folders if the owner made
                                 any: listed every folder down,
                                 less hidden ones, by folder-qualified name
                                 (``party/TRIP``; ``_index``, `path_slug`)
  $HYPERSPACE_HOME/loadable/[<folder>/…/]<slug>.png
                                 that patch's thumbnail (`thumb_path`): a
                                 picture beside it, never listed, watched or
                                 loaded; it follows its patch through a
                                 rename, a move, a delete and a restore
  $HYPERSPACE_HOME/patches/<slug>.json       patches
  $HYPERSPACE_HOME/installs/<slug>.json      install files
  $HYPERSPACE_HOME/config.toml, bindings.json
  <machine>/trash/<group>/[<folder>/]<slug>.<date>-<time>.json
                                 (this Mac's home, never the shared library)
                                 a loadable patch file as it was before a save
                                 overwrote it or a delete removed it
                                 (``to_trash``) or a rename replaced
                                 it: no group, never watched; listed,
                                 restored and emptied from the PRESETS page
                                 (``trash``, ``restore_trash``,
                                 ``empty_trash``)

``home()`` is the one resolver for that folder (config.py and the binding
table path go through it).

This Mac's own memory is the ``library`` namespace of the machine home's
store (`machinestore`, ``<machine>/machine.json``): `LAST_INSTALL`, `RECENT`
and `LAUNCH` are its keys, read by `Library._kept` and written through
`machinestore`.

Which install opens: the one opened last, its
name the store's ``last_install`` (written by every load and save
as). None, or one that is gone or will not read (the reason in `error`),
and the app starts on an unsaved show called ``untitled`` with an empty
bank (``_open_default``).

Which loadable patch a launch opens is this Mac's choice, `Library.launch`,
one of `LAUNCH_OPENS`, the store's ``launch_opens`` (written
by `set_launch`; no key, or words it does not know, is the startup patch):
the install's startup patch, or the patch loaded or saved last here
(`Install.load_launch`). Those are the store's
``recent_patches``, a list of listed names, the newest first, the
last `RECENT_KEPT` (`Library.recent`, `note_recent`): every load of a
loadable patch by name and every save of one writes it, a rename or a move
carries its name along, and what a launch itself opens does not count. A
start screen reads them filled out with the rest of the library, the file
written last first (`recent(fill=True)`), so it has patches to show on a Mac
that has loaded none; a launch that opens the latest never takes a filled one.

Loading a module preset fills ids it doesn't name (in its values, or
through its layout: `on_layout`) from the group's *default* module preset (one called "default", `DEFAULT_NAME`, else the
values the objects were constructed with); a whole loadable patch (loadable.py)
fills them from the values the objects were constructed with alone
(`_fresh_of`; never a ``default.json``), so a loadable patch is the
same state whatever it lands on; ids the registry doesn't know are reported in ``warning`` and
returned, never fatal. ``is_dirty(group)`` says whether the group's bases
have moved off what the loaded (or default) loadable patch would produce.

The tree is watched like source: ``poll()`` (hotreload.py calls it) picks
up an edited file and re-applies the loadable patch or install that is loaded
from it, so a tweak in an editor shows in the running app. A ``schema``
string on every file is how the formats grow: the app reads the current one
and refuses any other in words; tools/migrate_library.py lifts an old file.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
import os
import re
import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import libraryspec, machinestore, undo
from . import patches as patchdoc
from . import schema as schemawords
from .graphmodel import LayoutMap
from .groupwords import group_word
from .hot_slots import DeckInstallSlots, DeckLibrarySlots
from .libraryspec import LibraryError
from .params import (
    F_KEYS,
    PATCH_GROUPS,
    SHARED_META_GROUPS,
    Registry,
    in_group,
)
from .pointer import Through

SLOTS = 24                # the bank: F1–F8, then the desk's clip rows 4 and 5
# F_KEYS (8) is the slots a function key reaches, and a show file's bank is
# never shorter. It is imported from params, where the F-keys' load / save
# triggers are declared (params may not import library); `library.F_KEYS`
# is the name the rest of the app reads.
LOADABLE = libraryspec.LOADABLE   # the loadable patches' group and folder, a document kind (loadable.py)
# the new loadable patch's name (`LoadedPatch.new`), until it is saved
UNTITLED_PATCH = "untitled"
# <root>/patches/<slug>.json: the patches — a group of nodes
# and its boundary, saved once, spawned anywhere (patches.py). A document
# kind of the library's own (`Library.__init__`), so the folder lists,
# renames and goes to the trash like the loadable patches'; but a patch is never
# loaded through the group's door — it is spawned (`patches.spawn`) — so
# the kind's `load` refuses, and its `document` and `signature` are never
# asked. Read through `read_patch` (the schema and `patches.check`),
# written through `save_patch`.
# A module preset is a **patch of one param group**,
# the current ``hyperspace.patch`` with a ``group`` key, under
# ``<root>/patches/<group>/<slug>.json`` (`group_dir`) — never listed among
# the spawnable patches (`_files` reads ``patches/`` one level), opened from
# its group's strip (`load`: a spawn that replaces the group's values)
PATCHES = libraryspec.PATCHES
PATCH_SCHEMA = patchdoc.SCHEMA          # "hyperspace.patch/6"
PATCH_SPAWNED = "a patch is spawned, not loaded"
# what `read_patch` says of a patch of one group asked for by name
GROUP_PATCH_WORDS = "{name} is a patch of the {group} group: open it from that group's strip"
# what `read` says of a file in a group's folder that is no patch of that group
NOT_GROUP_WORDS = "{file} is {what}, not a patch of the {group} group"
# the groups `rename` serves: the loadable patches and the patches (a module preset
# is saved under another name instead)
RENAMABLE = (LOADABLE, PATCHES)
# a playlist (playlist.py), a kind of its own in ``<root>/playlists/``,
# read and written here and never landed: it names loadable patches, and holds no look
PLAYLISTS = libraryspec.PLAYLISTS
PLAYLIST_KIND, PLAYLIST_VERSION = "hyperspace.playlist", 1
PLAYLIST_LANDED = "a playlist is played, not loaded"
# <home>/trash/<group>/: a loadable patch file as it was, copied there before a
# save overwrites it or a delete removes it (`to_trash`).
# No group and never watched. `Library.trash` lists it, `restore_trash` puts a
# file back (never over a file) and `empty_trash` empties it
# (the one delete in the app that keeps no copy)
TRASH = "trash"
# the trash's file names: <stem>.<YYYYMMDD-HHMMSS>[-n]<suffix> (`to_trash`)
_TRASHED = re.compile(r"(?P<stem>.+)\.(?P<stamp>\d{8}-\d{6})(?:-(?P<n>\d+))?(?P<suffix>\.[^.]+)")
# a loadable patch's thumbnail: a PNG beside its file, same folder and stem
# (`thumb_path`). The library lists, watches and loads ``*.json`` alone, so
# the picture is never a patch, never a reload and never a trash row
THUMB_SUFFIX = ".png"
THUMB_WANTS = 8             # thumbnails asked for and not yet taken, at most
HOME_ENV = "HYPERSPACE_HOME"
DEFAULT_HOME = Path("~/Hyperspace")

# one install file per install, the tuning with the bank beside it.
# `<library>/installs/<name>.json`; shows (below) are read and never written
INSTALL_KIND = "hyperspace.install"
INSTALL_VERSION = 2
INSTALL_SCHEMA = f"{INSTALL_KIND}/{INSTALL_VERSION}"
INSTALLS = libraryspec.INSTALLS
INSTALL_SUFFIX = ".json"
TUNING = "tuning"                   # an install file's key for the meta controller's values
PLAYS = "plays"                     # the playlist a launch starts by itself
# this Mac's memory: keys of the machine store's `machinestore.LIBRARY` namespace
LAST_INSTALL = "last_install"       # the install opened last: its file name less .json
RECENT = "recent_patches"           # the patches loaded or saved last: listed names, newest first
RECENT_KEPT = 24                    # how many of them it holds
# what a launch opens on this Mac (`Library.launch`, `libraryspec`)
LAUNCH_STARTUP, LAUNCH_LATEST = libraryspec.LAUNCH_STARTUP, libraryspec.LAUNCH_LATEST
LAUNCH_SCREEN, LAUNCH_OPENS = libraryspec.LAUNCH_SCREEN, libraryspec.LAUNCH_OPENS
LAUNCH = "launch_opens"             # what a launch opens: one of them
PROJECT_KIND = "hyperspace.project"       # a show, the file before the install file: refused
UNTITLED = "untitled"
# the tail of save-as's note on a full bank (`Install.save_new`)
BANK_FULL = "the bank is full: it is in the patch list"
# what `Install.home` says when the show names no startup loadable patch
HOME_UNSET = "home: this install names no startup patch"
# where the GRAPH page's nodes sit, ``{"<node id>": [x, y]}`` —
# a show's own key for the meta controller's nodes (devices, the analyzer, the LFOs,
# the outputs), a loadable patch's (loadable.LAYOUT_KEY) for the look's. No key: every
# node is laid out automatically, and nothing is dirty
LAYOUT = "layout"


def read_layout(value: Any) -> tuple[dict[str, list[float]], int]:
    """A file's ``layout`` value as {node id: [x, y]} (whole canvas units),
    and how many entries were not a name and two finite numbers (dropped).
    None is an empty map; a value that is no map, an empty map and one drop."""
    return read_positions(value)


def read_positions(value: Any) -> tuple[dict[str, list[float]], int]:
    """A layout value as {node id: [x, y]}, and how many entries were dropped
    (`read_layout`)."""
    if value is None:
        return {}, 0
    if not isinstance(value, dict):
        return {}, 1
    out: dict[str, list[float]] = {}
    bad = 0
    for k, xy in value.items():
        try:
            x, y = (float(v) for v in xy)
        except (TypeError, ValueError):
            bad += 1
            continue
        if not (isinstance(k, str) and k and math.isfinite(x) and math.isfinite(y)):
            bad += 1
            continue
        out[k] = [round(x), round(y)]
    return out, bad

# the module preset a group resets to: one named this, if it has one, else the
# values its objects were built with
DEFAULT_NAME = "default"

# the param groups with no patches of one group (module presets): no strip, no
# entry in `groups()`, no default, never in an install's `modules` — `defaults`
# is the fresh values. Their params are untouched: the effects are the graph's
# (the FX page stays). `fx`: not a useful representation of shaders. `hands`:
# the feel keeps its defaults, and a patch that wants other ones says so itself
NO_PRESETS = libraryspec.NO_PRESETS


def _meta_of(reg):
    """The meta registry `reg` follows, or `reg` itself."""
    return getattr(reg, "meta_reg", None) or reg


NEWER_WORDS = ("{file} was saved by a newer build ({schema}): on this Mac run git pull and "
               "uv sync, then restart. The file is untouched")


def install_stem(file_name: str) -> str:
    """An install file's name less its suffix."""
    return file_name.removesuffix(INSTALL_SUFFIX)


def installs(root: Path) -> list[Path]:
    """Every install file under `root`, ``installs/*.json`` less dot-files, by name."""
    return sorted(p for p in (root / INSTALLS).glob(f"*{INSTALL_SUFFIX}")
                  if not p.name.startswith("."))


# ---- GRAPH's layout: the engine's maps, each panel's own over them ----
#
# A map's owner (a loaded patch, the show) holds `layout`, the file's positions
# and the ones the engine suggests for a node a client adds, and
# `layout_serial`, which a load moves: every panel then takes the map as it is.
# A panel's own positions are the panel's (`ui_client.Layout`); a save writes
# the layout of the client saving (`saving`: GRAPH's save as patch carries it
# in its batch, `carried`), else the host's panel's
# (`install_saver`), else the engine's map.

# [the host's panel's layout, the panel saving now]: anything with `placed(map)`
_savers: list[Any] = globals().get("_savers", [None, None])


def install_saver(layout: Any) -> None:
    """`layout` is the host's panel's: a save no panel asked for (the desk's,
    a key's, the bank's autosave) writes it. DEBT: layout-saver-by-host"""
    _savers[0] = layout


class saving:
    """``with saving(layout):`` a save from the panel whose layout this is
    writes it; ``saving(None)``: a client with no layout, so the engine's map."""

    def __init__(self, layout: Any) -> None:
        self.layout, self.was = layout, None

    def __enter__(self) -> None:
        self.was, _savers[1] = _savers[1], (self.layout if self.layout is not None else _NONE)

    def __exit__(self, *exc: object) -> None:
        _savers[1] = self.was


_NONE = object()           # `saving(None)`: no panel's layout, even the host's


class carried:
    """A layout a client's batch carries for `owner`'s map, for ``with
    saving(carried(owner, given)):``: `given` maps node ids to [x, y], or to
    None for a node the client has no position for; every other node keeps
    the map's, and any other owner its own map."""

    def __init__(self, owner: Any, given: dict[str, Any]) -> None:
        self.token, self.given = layout_token(owner), dict(given)

    def placed(self, m: LayoutMap) -> dict[str, list[float]]:
        if m.token != self.token:
            return {k: list(v) for k, v in m.places.items()}
        out = {k: list(v) for k, v in m.places.items() if k not in self.given}
        out.update({k: list(v) for k, v in self.given.items() if v is not None})
        return out


# the last token handed to a layout map's owner: one owner's for as long as it lives
_tokens: list[int] = globals().get("_tokens", [0])


def layout_token(owner: Any) -> int:
    """The token that names `owner`'s layout map to a client (`LayoutMap`),
    given on first asking and kept on the owner."""
    got = owner.__dict__.get("layout_token")
    if got is None:
        _tokens[0] += 1
        got = owner.__dict__["layout_token"] = _tokens[0]
    return got


def layout_map(owner: Any) -> LayoutMap | None:
    """`owner`'s layout map as a client reads it (`graphmodel.LayoutMap`: its
    token, its serial and a copy of its places); None for no owner. The copy
    is kept on the owner and made again only when its serial or its places
    move, so a read every frame copies nothing while nothing moves."""
    if owner is None:
        return None
    serial = getattr(owner, "layout_serial", 0)
    places = getattr(owner, "layout", None) or {}
    held = owner.__dict__.get("_layout_map")
    if held is None or held.serial != serial or held.places != places:
        held = owner.__dict__["_layout_map"] = LayoutMap(
            layout_token(owner), serial, {k: list(v) for k, v in places.items()})
    return held


def written_layout(owner: Any) -> dict[str, list[float]]:
    """`owner`'s layout as a save writes it: the saving panel's (`saving`,
    handed the map as a client reads it, `layout_map`), else the host's
    panel's, else the engine's map."""
    saver = _savers[1] if _savers[1] is not None else _savers[0]
    if saver is not None and saver is not _NONE:
        return saver.placed(layout_map(owner))
    return {k: list(v) for k, v in (getattr(owner, "layout", None) or {}).items()}


# the last layout serial handed out, by any map: a serial is never handed out twice,
# so one an undo puts back names that load's arrangements alone
_serials: list[int] = globals().get("_serials", [0])


def gave_layout(owner: Any) -> None:
    """A load gave `owner` its map: every panel takes it as it is, its own
    positions over the map before put by (an undo of the load puts the
    serial, and so them, back: `Marks`, `Install.mark`)."""
    _serials[0] += 1
    owner.layout_serial = _serials[0]


# library roots that were named but not there at launch: no
# write may land under one — `_write_text` and `to_trash` refuse it, so a
# writer that forgot to ask `Library.writable` still creates nothing
_missing: set[Path] = set()


# the library's name when config.toml names no [library] path: the shared folder is the
# only library and the home is no library, so this is never a folder — nothing lists and
# every save is refused in words
NO_LIBRARY = "(no [library] path set)"
NO_LIBRARY_WORDS = ("no library set — not saved. Put [library] path = \"<the Google Drive "
                    "Hyperspace folder>\" in {config}, then restart")


def missing_text(path: Path) -> str:
    """What a write into a missing shared library says, or into none at all."""
    if path.name == NO_LIBRARY:
        return NO_LIBRARY_WORDS.format(config=path.parent / "config.toml")
    return (f"shared library not found at {path} — not saved; fix [library] path or the "
            "folder, then restart")


def _refuse_missing(path: Path) -> None:
    for root in _missing:
        if path == root or root in path.parents:
            raise LibraryError(missing_text(root))


# ---------------------------------------------------------------- home

def home() -> Path:
    """The library folder: $HYPERSPACE_HOME, else ~/Hyperspace. Not created."""
    raw = os.environ.get(HOME_ENV)
    return (Path(raw) if raw else DEFAULT_HOME).expanduser()


def ensure_home(root: Path | None = None) -> Path:
    """Create the library home (no library folder in it: those are made by the
    `Library` that is one — a machine home is no library) and return it."""
    root = home() if root is None else root
    root.mkdir(parents=True, exist_ok=True)
    return root


# ---------------------------------------------------------------- files

def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "untitled"


def path_slug(name: str) -> str:
    """A loadable patch's file key from its folder-qualified name:
    ``party/TRIP 2`` → ``party/trip-2`` — the folder as it is on
    disk (each segment stripped of spaces at its ends), the leaf through
    `slug`. ``/`` is only ever the folder separator: a segment that is
    empty, ``.``, ``..`` or hidden (``.cache``) — and so an absolute path
    — raises LibraryError, so a name can never point a read or a write
    outside ``loadable/``. `slug` itself stays flat: shows, module presets
    and patches have no folders, and a ``/`` in their names is a ``-``."""
    name = str(name)
    folder, _, leaf = name.rpartition("/")
    parts = [s.strip() for s in folder.split("/")] if "/" in name else []
    if any(not s or s.startswith(".") for s in parts):
        raise LibraryError(f"{name}: not a patch name — a folder may not be empty, "
                           "hidden or '..'")
    return "/".join([*parts, slug(leaf)])


def split_name(name: str) -> tuple[str, str]:
    """``party/deep/TRIP`` → (``party/deep``, ``TRIP``); a bare name's
    folder is ``""``."""
    folder, _, leaf = str(name).rpartition("/")
    return folder, leaf


def fold(name: str) -> str | None:
    """The one comparison key of a loadable patch name: `path_slug`,
    lowered — folder segments stripped and case-folded, the leaf slugged
    (``Party /TRIP 2`` → ``party/trip-2``), as APFS would find the file.
    None for a name that could name no file (``../x``)."""
    try:
        return path_slug(name).lower()
    except LibraryError:
        return None


def fold_folder(folder: str) -> str | None:
    """`fold` of a folder alone: ``""`` for the top, None for one that
    could hold no loadable patch."""
    if not folder:
        return ""
    key = fold(f"{folder}/x")
    return None if key is None else key[:-2]


def harmless(name: str) -> str:
    """A loadable patch's own ``name`` as the list shows it: a
    ``/`` in a listed name always means a folder, so a file whose own name
    holds one (``AC/DC``, from before folders existed) is listed with it made a
    ``" - "`` (``AC - DC``) — no reader splits it, no writer makes a
    folder of it; a save writes the shown name back into the file."""
    return name.replace("/", " - ")


def next_name(base: str | None, taken: set[str], *, key=None) -> str:
    """A name for a new loadable patch grown from `base`, the loaded patch's name:
    the first ``"<stem> <n>"`` whose slug is not in
    `taken`, a set of slugs. A base that ends in whitespace and a number
    after a non-empty stem counts on from that number (``TRIP 2`` →
    ``TRIP 3``); any other is its own stem and counting starts at 2
    (``TRIP`` → ``TRIP 2``, ``2001`` → ``2001 2``). With no base the stem
    is ``PRESET`` and counting starts at 1. `key` is what a candidate is
    compared by (`slug`; for a loadable patch in a folder the caller's
    `Library._fold` of the qualified name — the one fold)."""
    key = key or slug
    base = (base or "").strip()
    if not base:
        stem, n = "PATCH", 1
    else:
        m = re.fullmatch(r"(.*\S)\s+(\d+)", base, re.DOTALL)
        stem, n = (m.group(1), int(m.group(2)) + 1) if m else (base, 2)
    while key(f"{stem} {n}") in taken:
        n += 1
    return f"{stem} {n}"


def slot_key(k: int) -> str:
    """What a slot is called in a message and on the page: "F3" for the
    first F_KEYS, "slot 12" after."""
    return f"F{k + 1}" if k < F_KEYS else f"slot {k + 1}"


def bank_doc(bank: list[str | None]) -> list[str | None]:
    """A bank as a show file holds it: trailing empty slots left off, never
    shorter than F_KEYS."""
    out = list(bank)
    while len(out) > F_KEYS and out[-1] is None:
        out.pop()
    return out + [None] * (F_KEYS - len(out))


def _walk(folder: Path, pattern: str = "*.json") -> list[Path]:
    """Every file matching `pattern` under `folder`, every folder down,
    sorted — less hidden folders (``.cache``, a cloud client's own) and
    never through a link to a folder."""
    return [p for _here, found in _walk_dirs(folder, pattern) for p in found]


def _walk_dirs(folder: Path, pattern: str = "*.json"):
    """The one walker (`_walk`, `Library._tree`): each folder under
    `folder` (itself first), every folder down, with its files matching
    `pattern`, sorted — less hidden folders and never through a link to a
    folder."""
    for here, dirs, _files in os.walk(folder, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        h = Path(here)
        # files only: a folder named `mix.json` is no loadable patch
        yield h, sorted(p for p in h.glob(pattern) if p.is_file())


# how long a kept walk of the loadable patches is trusted without a look at the
# disk: a folder's mtime alone misses a file added in
# the same tick on a coarse filesystem (HFS+ 1 s, SMB 2 s) or a cloud mount
WALK_TTL = 1.0
_now = time.monotonic       # (a test moves the clock)


def _mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _read_json(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise LibraryError(f"{path.name}: {e}") from e
    if not isinstance(doc, dict):
        raise LibraryError(f"{path.name}: not a JSON object")
    return doc


def _json_text(doc: dict) -> str:
    """A document as the library writes it — the one spelling, so a save
    can tell whether the file on disk already says the same."""
    return json.dumps(doc, indent=1) + "\n"


def show_text(doc: dict) -> str:
    """A show (or any library document) as `Install.write` spells it."""
    return _json_text(doc)


def install_refusal(doc: Any, where: str) -> str | None:
    """Why `doc` (the file `where`) is no install file this build reads, in
    words — None for an `INSTALL_SCHEMA` file. A show (any
    ``hyperspace.project``) or an older install names the tool that lifts
    it; a newer install says to update this build."""
    got = doc.get("schema") if isinstance(doc, dict) else None
    if got == INSTALL_SCHEMA:
        return None
    kind, _, v = got.rpartition("/") if isinstance(got, str) else ("", "", "")
    if kind == INSTALL_KIND and v.isdigit() and int(v) > INSTALL_VERSION:
        return NEWER_WORDS.format(file=where, schema=got)
    if kind in (PROJECT_KIND, INSTALL_KIND) and v.isdigit():
        return schemawords.old_words(where, got, INSTALL_SCHEMA)
    return schemawords.NOT_KIND_WORDS.format(file=where, schema=got, kind=INSTALL_SCHEMA)


def _write_json(path: Path, doc: dict) -> None:
    _write_text(path, _json_text(doc))


_tmp_ids = itertools.count(1)


def _write_text(path: Path, text: str) -> None:
    """Write `path` atomically: the text goes to a dot-named temp
    file beside it — never ``*.json``, so neither the library's globs nor a
    cloud client take it for a loadable patch — then `os.replace`s the file, so a
    synced folder never carries a half-written loadable patch."""
    _refuse_missing(path)
    tmp = path.parent / f".{path.name}.{os.getpid()}-{next(_tmp_ids)}.tmp"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "x", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise LibraryError(f"{path.name}: {e}") from e


def to_trash(path: Path, root: Path, origin: str | None = None) -> Path | None:
    """Copy `path` — a loadable patch file about to be overwritten or deleted — to
    ``<root>/trash/<origin>/<stem>.<YYYYMMDD-HHMMSS><suffix>``, `<origin>`
    the folder it came from relative to the library (``presets``,
    ``loadable/party``, ``band``…; the file's own folder name when not
    given). The library passes its **machine** home as `root`
    (`Library._to_trash`): the trash is this Mac's, never in a
    synced library. A
    name taken in the same second gets ``-2``, ``-3``, …; the copy is
    created exclusively, so nothing in the trash is ever overwritten.
    Returns the path written, or None when the copy failed (said on
    stderr): the caller decides what that means — a save goes on and
    warns, a delete is refused."""
    folder = root / TRASH / (origin or path.parent.name)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        _refuse_missing(folder)
    except LibraryError as e:
        print(f"library: {path.name} not copied to the trash ({e})", file=sys.stderr)
        return None
    try:
        data = path.read_bytes()
        folder.mkdir(parents=True, exist_ok=True)
        for n in range(1, 1000):
            dst = folder / f"{path.stem}.{stamp}{'' if n == 1 else f'-{n}'}{path.suffix}"
            try:
                with open(dst, "xb") as f:
                    f.write(data)
            except FileExistsError:
                continue
            except OSError:
                dst.unlink(missing_ok=True)       # no half-written copy left behind
                raise
            return dst
        raise OSError(f"no free name under {folder}")
    except OSError as e:
        print(f"library: {path.name} not copied to the trash ({e})", file=sys.stderr)
        return None


def thumb_path(path: Path) -> Path:
    """Where the thumbnail of the loadable patch file `path` sits: beside it,
    its stem with ``.png`` (``party/trip.json`` → ``party/trip.png``)."""
    return path.with_name(path.name.removesuffix(".json") + THUMB_SUFFIX)


def _move_file(src: Path, dst: Path) -> None:
    """Move `src` to `dst` (a path that is not there), its bytes as they
    were and never over a file: a hard link then an
    unlink; where the disk makes no links (a cloud mount), an exclusive
    copy of the bytes, then the unlink. LibraryError, and `dst` gone
    again, when either fails."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except FileExistsError as e:
        raise LibraryError(f"{dst.name}: already there — nothing moved") from e
    except OSError:
        try:
            data = src.read_bytes()
            with open(dst, "xb") as f:
                f.write(data)
            shutil.copystat(src, dst)
        except FileExistsError as e:
            raise LibraryError(f"{dst.name}: already there — nothing moved") from e
        except OSError as e:
            dst.unlink(missing_ok=True)
            raise LibraryError(f"{src.name}: not moved ({e})") from e
    try:
        src.unlink()
    except OSError as e:
        dst.unlink(missing_ok=True)
        raise LibraryError(f"{src.name}: not moved ({e})") from e


@dataclass(frozen=True)
class Trashed:
    """A file in the trash, as its view lists it."""

    path: Path          # <machine>/trash/loadable/party/trip-3.20261004-011203.json
    group: str          # its group's folder: "loadable", "installs", …
    name: str           # the name inside the file, else its stem; folder-qualified
                        # for a loadable patch from a folder ("party/TRIP")
    when: str           # "Oct 4 01:12", from the stamp in the file name ("" if none)
    folder: str = ""    # the folder under the group it came from ("party")


def _when(stamp: str) -> str:
    """``20261004-011203`` → ``Oct 4 01:12``."""
    try:
        t = time.strptime(stamp, "%Y%m%d-%H%M%S")
    except ValueError:
        return ""
    return f"{time.strftime('%b', t)} {t.tm_mday} {time.strftime('%H:%M', t)}"


def _order(path: Path) -> tuple[str, int]:
    """A trashed file's place in time: its stamp, then its ``-n``."""
    m = _TRASHED.fullmatch(path.name)
    return (m["stamp"], int(m["n"] or 1)) if m else ("", 0)


# ---- versioning: schema "<kind>/<n>"; each step lifts a doc one version ----


@dataclass(frozen=True)
class DocKind:
    """A document format that is not the library's own but lives in its
    tree and goes through its doors (the loadable patches, loadable.py). `schema` is
    the kind half of the file's ``schema`` string, `versions` the ones
    `load` can take; `load(doc, path)` applies a file (returning the ids
    it named that nothing has), `document(name)` is what a save writes,
    `signature()` is the group's state as `is_dirty` compares it."""

    schema: str
    versions: tuple[int, ...]
    load: Callable[[dict, Path | None], list[str]]
    document: Callable[[str], dict]
    signature: Callable[[], Any]
    text: Callable[[dict], str] | None = None   # the file's text, when json.dumps is not it


def _patch_spawned(*_args) -> Any:
    raise LibraryError(PATCH_SPAWNED)


def _patch_kind() -> DocKind:
    """The patches' document kind: its schema and versions, so
    `read` checks a file as it does a loadable patch's, and the doors that refuse —
    a patch is spawned (`patches.spawn`), never loaded, and what a save
    writes is `save_patch`'s document, never the live state's."""
    # (every version the one ladder reads, `patches.forward`)
    return DocKind(patchdoc.KIND, patchdoc.READS, _patch_spawned, _patch_spawned,
                   _patch_spawned)


def _playlist_landed(*_args) -> Any:
    raise LibraryError(PLAYLIST_LANDED)


def _playlist_kind() -> DocKind:
    """The playlists' document kind, as `_patch_kind`: its schema and
    versions, so `read` checks the file, and the doors that refuse. `playlist.Playing`
    reads one with `read`; `save_playlist` writes one; nothing lands one."""
    return DocKind(PLAYLIST_KIND, (PLAYLIST_VERSION,), _playlist_landed, _playlist_landed,
                   _playlist_landed)


def group_folder(group: str, kinds=()) -> str:
    """The folder a group's files sit in, relative to a library root
    — the one table, `Library.group_dir`'s and the test corpus's
    (tests/conftest.py `seed`, tools/desk_coverage.py): the loadable patches, the
    patches, the shows and any document kind (`kinds`) in their own
    ``<group>``; every other group's — a module group's patches of one
    group — in ``patches/<group>``."""
    if group in (LOADABLE, PATCHES, INSTALLS) or group in kinds:
        return group
    return f"{PATCHES}/{group}"


def forward_group(doc: dict, where: str = "") -> dict:
    """A fragment as this build reads it (`patches.forward`) — LibraryError,
    in words, for a file it cannot read (an older patch or module preset,
    the tool's to lift; another kind; a newer build's)."""
    try:
        return patchdoc.forward(doc)
    except ValueError as e:
        raise LibraryError(f"{where}{': ' if where else ''}{e}") from e


def _module_values(group: str, doc: dict) -> dict[str, Any]:
    """A group patch's values as they land — every road a group's values
    take (a strip load, an install's module list, a file re-applied, the
    group's default under `defaults`/`resolved`)."""
    return dict(doc.get("values") or {})


# ---------------------------------------------------------------- project

class Install:
    """The open show — the meta controller: its file (None until
    saved), the meta controller values, the shared meta groups' module labels, and the
    loadable patch bank, the desk's pads.

    ``session`` / ``modules`` / ``bank`` / ``startup`` are what the *file*
    holds; ``save()`` refreshes ``session`` and ``modules`` from the live
    state, ``write()`` puts the document back on disk as it is — what a
    pad save uses, so the desk persists the bank without turning the
    whole project into a snapshot of the moment.

    ``session`` is the meta controller part of the registry (params.PARTS: tempo,
    hands, the analyzer, output), landed on a project load and never
    touched by a loadable patch. The **bank** is ``SLOTS`` loadable patch names (or None):
    a slot is a pointer to a loadable patch file (loadable.py), loaded through
    ``Library.loaded_patch`` — the APC40's clip rows 1, 4 and 5 load one each,
    F<k+1> the first ``F_KEYS``, ⇧F<k+1> saves the live state as that
    loadable patch (``slot_key`` names a slot). A show file's shorter bank is
    padded in memory and the file is left as it is (``_take``,
    ``bank_doc``). ``startup`` is the loadable patch a launch and Home bring up;
    nothing on the panel sets it — the file keeps what it says.
    """

    def __init__(self, lib: Library):
        self.lib = lib
        self.name = UNTITLED
        self.note = ""
        self.path: Path | None = None
        self.session: dict[str, Any] = {}     # the meta controller part
        self.modules: dict[str, Any] = {}     # shared meta groups' module labels
        self.bank: list[str | None] = [None] * SLOTS
        self.startup: str | None = None
        self.plays: str | None = None         # the playlist a launch starts by itself
        self.active = -1          # the slot last loaded, -1 until one is
        self.bank_error = ""
        self._saved: tuple = ([None] * SLOTS, None)   # bank and startup as on disk
        # the GRAPH page's positions of the meta controller's nodes, and
        # those as on disk (`is_dirty`)
        self.layout: dict[str, list[float]] = {}
        self._saved_layout: dict[str, list[float]] = {}

    # ---- documents ----

    def _take(self, doc: dict, path: Path | None, where: str = "the install") -> None:
        refused = install_refusal(doc, where)
        if refused:
            raise LibraryError(refused)
        doc = {**doc, "session": doc.get(TUNING)}
        self.name = str(doc.get("name") or (install_stem(path.name) if path else UNTITLED))
        self.note = str(doc.get("note") or "")
        self.path = path
        # the file's own name, which a launch finds the show by (`stem`)
        self._stem = install_stem(where) if where.endswith(INSTALL_SUFFIX) else None
        self.session = dict(doc.get("session") or {})
        self.modules = dict(doc.get("modules") or {})
        bank = [str(s) if isinstance(s, str) and s else None
                for s in list(doc.get("bank") or [])[:SLOTS]]
        self.bank = bank + [None] * (SLOTS - len(bank))
        self.startup = str(doc["startup"]) if doc.get("startup") else None
        self.plays = str(doc[PLAYS]) if doc.get(PLAYS) else None
        self.active = -1
        self._saved = (list(self.bank), self.startup)
        self.layout, _ = read_layout(doc.get(LAYOUT))
        self._saved_layout = copy.deepcopy(self.layout)
        gave_layout(self)

    @property
    def stem(self) -> str:
        """The install's file name less ``.json`` — what `last_install` holds
        and `path_for` finds again, whatever `name` the file carries inside
        (a copied or hand-edited file's name can differ)."""
        if self.path is not None:
            return install_stem(self.path.name)
        return getattr(self, "_stem", None) or slug(self.name)

    def to_doc(self) -> dict:
        doc: dict[str, Any] = {"schema": INSTALL_SCHEMA, "name": self.name}
        if self.note:
            doc["note"] = self.note
        doc.update(startup=self.startup, bank=bank_doc(self.bank))
        if getattr(self, "plays", None):
            doc[PLAYS] = self.plays
        doc.update({TUNING: self.session, "modules": self.modules})
        layout = written_layout(self)
        if layout:                       # a show with none writes none
            doc[LAYOUT] = {k: list(layout[k]) for k in sorted(layout)}
        return doc

    def waiting(self) -> dict[str, Any]:
        """The open install's values of analyzers not listed yet, kept on the
        meta registry (`MetaRegistry.hold`) until each is: the open install's
        alone, since an install load or New replaces them (`_apply`) and a
        save writes them back. A registry with no such store: an empty map."""
        reg = self.lib.reg
        meta = _meta_of(reg) if reg is not None else None
        if meta is None or not hasattr(meta, "hold"):
            return {}
        return meta.__dict__.setdefault("held", {})

    def mark(self) -> tuple:
        """The show as held, opaque, for an undo to hand back (`remark`):
        name, note, path, stem, meta controller, modules, bank, startup and the
        bank and startup as on disk — copies, so a later edit of the live
        show never reaches a mark; then the GRAPH page's positions of the
        meta controller's nodes, live and as on disk; then the playlist a
        launch starts (the bus cuts are the loadable patch's: `Marks`); then
        the values waiting for an analyzer not listed yet (`waiting`); then the
        layout's serial (`gave_layout`)."""
        return (self.name, self.note, self.path, getattr(self, "_stem", None),
                copy.deepcopy(self.session), copy.deepcopy(self.modules), list(self.bank),
                self.startup, (list(self._saved[0]), self._saved[1]),
                # the GRAPH page's positions of the meta controller's nodes
                copy.deepcopy(getattr(self, "layout", {})),
                copy.deepcopy(getattr(self, "_saved_layout", {})),
                # the playlist a launch starts
                getattr(self, "plays", None),
                copy.deepcopy(self.waiting()),
                # which load the GRAPH page's arrangements are of
                getattr(self, "layout_serial", 0))

    # the mark's fixed head, and where its later parts start
    MARK_LAYOUT = 9          # the GRAPH page's layout, and as on disk
    MARK_PLAYS = 11          # the playlist a launch starts
    MARK_WAITING = 12        # the values waiting for an analyzer not listed yet
    MARK_SERIAL = 13         # the layout's serial (`gave_layout`)

    def remark(self, mark: tuple) -> None:
        """Put back what `mark()` returned: the show's own fields — no file is
        read or written, and `active` is the caller's to recompute
        (`Marks.put`). The meta values land through undo.py, but for the
        values that were waiting for an analyzer: those listed since land
        here, the rest wait again (`Library.restore`)."""
        (self.name, self.note, self.path, self._stem,
         session, modules, bank, self.startup, saved) = mark[:self.MARK_LAYOUT]
        if len(mark) > self.MARK_LAYOUT:   # the show's layout, and as on disk
            self.layout = copy.deepcopy(mark[self.MARK_LAYOUT])
            self._saved_layout = copy.deepcopy(mark[self.MARK_LAYOUT + 1])
        if len(mark) > self.MARK_SERIAL:   # which load the arrangements are of
            self.layout_serial = mark[self.MARK_SERIAL]
        if len(mark) > self.MARK_PLAYS:    # the playlist a launch starts
            self.plays = mark[self.MARK_PLAYS]
        if len(mark) > self.MARK_WAITING:  # the values waiting for an analyzer
            self.waiting().clear()
            back = copy.deepcopy(mark[self.MARK_WAITING])
            if back and self.lib.reg is not None:
                self.lib.restore(back)     # an analyzer listed since: they land on it
        self.session, self.modules = copy.deepcopy(session), copy.deepcopy(modules)
        self.bank = list(bank)
        self._saved = (list(saved[0]), saved[1])

    def ident(self) -> tuple:
        """Which show this is: its name, file and stem. (The bank and startup may
        differ: they are written to the show's file the moment they change.)"""
        return (self.name, self.path, getattr(self, "_stem", None))

    @staticmethod
    def ident_of(mark: tuple) -> tuple:
        """`ident` as of a `mark`."""
        return (mark[0], mark[2], mark[3])

    def _module_docs(self, modules: dict) -> list[tuple[str, str, dict | None, dict[str, Any]]]:
        """Each shared meta group's module of `modules`: (group, name, its
        document or None when the library no longer has it, the values its
        layout sets). A layout that won't read is a LibraryError, raised
        before anything lands."""
        lib = self.lib
        docs: list[tuple[str, str, dict | None, dict[str, Any]]] = []
        for group, ref in modules.items():
            if (group in lib._kinds or group not in SHARED_META_GROUPS
                    or group in NO_PRESETS):
                continue          # a loadable patch's, a document kind's, or no module's
            doc: dict | None
            if isinstance(ref, dict):                 # inline copy of a loadable patch
                name, doc = str(ref.get("name") or ""), dict(ref)
            else:                                     # by name in the library
                name = str(ref)
                try:
                    doc = lib.read(group, name)
                except LibraryError:                  # gone from the library: not dirty
                    doc = None
            laid = lib._laid(group, name, doc) if doc is not None else {}
            docs.append((group, name, doc, laid))
        return docs

    def check(self, doc: dict, where: str) -> None:
        """Refuse a show whose modules won't land, or whose tuning holds an
        analyzer layout that won't read (`band.<id>.layout`), in words naming
        `where` and what: the one check every road that applies a show takes
        (`load`, `Library.attach`) before anything lands."""
        try:
            self._module_docs(dict(doc.get("modules") or {}))
        except LibraryError as e:
            raise LibraryError(f"{where}: {e}") from e
        from .analyzer import layout_refusal
        for pid, text in dict(doc.get(TUNING) or {}).items():
            if not (pid.startswith("band.") and pid.endswith(".layout")):
                continue
            try:
                why = layout_refusal(json.loads(text))
            except (TypeError, ValueError) as e:
                why = f"a band layout that won't read ({e})"
            if why is not None:
                raise LibraryError(f"{where}: {pid}: {why}")

    def _apply(self) -> list[str]:
        """Push the document's meta controller into the registry; returns unknown
        ids. A module's `layout` lands first (a project saved on eight
        bands comes back with eight), then the meta controller values
        — the live state as saved, edits included — and each module is
        recorded as the group's current loadable patch, the reference its dirty
        dot compares against, the way a strip load records it. Only a
        shared meta group's module counts: a patch group's label is the
        loadable patch's (loadable.py)."""
        lib = self.lib
        # a document kind is never the project's (the loaded patch, the
        # only kind): what it has landed survives a project
        # load, and so do the patch groups' references — the loaded
        # loadable patch's, which their dirty dots compare against
        kept = {g: lib.landed(g) for g in (*lib._kinds, *PATCH_GROUPS)}
        lib._current.clear()
        lib._loaded.clear()
        lib._adopted.clear()
        for group, mark in kept.items():
            if mark[0] is not None or mark[1] is not None:
                lib.reland(group, mark)
        docs = self._module_docs(self.modules)
        self.waiting().clear()                        # the install before's are not this one's
        for group, _name, doc, _laid in docs:
            hook = lib._layout_hooks.get(group)
            if doc is not None and hook is not None and doc.get("layout") is not None:
                hook(doc["layout"])                   # its params exist before the values land
                lib._fresh_of(group)                  # …and their build values are "fresh"
        missing = lib.restore(self.session) if self.session else []
        # ids the file lacks (a param added since) take the state this load
        # left, so an untouched project is not dirty the moment it opens
        for pid, v in (lib.reg.snapshot(part="shared_meta") if lib.reg is not None else {}).items():
            self.session.setdefault(pid, v)
        for group, name, doc, laid in docs:
            vals = (lib.reg.snapshot(group) if doc is None
                    else lib.resolved(group, {**laid, **_module_values(group, doc)}))
            lib._landed(group, name, vals)
            hook = lib._load_hooks.get(group)
            if hook is not None:
                hook(name)
        # a shared meta group the show names no module preset for: clean as the
        # show left it — the section's dot compares against the show, not fresh
        # defaults
        if lib.reg is not None:
            named = {g for g, _n, _d, _l in docs}
            for group in SHARED_META_GROUPS:
                if group not in named and group not in lib._kinds:
                    lib._landed(group, None, lib.reg.snapshot(group))
        # the bank lights the slot naming the loadable patch still loaded, if any
        self.follow()
        return missing

    # ---- the bank: SLOTS pointers to loadable patch files ----

    def follow(self) -> None:
        """`active` follows the loaded patch — the one place:
        kept where it is when that slot still names it, else the
        first slot that names it, else −1; −1 when nothing is loaded."""
        lib, cur = self.lib, self.lib.current(LOADABLE)
        if cur is None:                               # nothing loaded: no slot is lit
            self.active = -1
            return
        # a slot names it when it is the same string or reads (as a pad
        # loads it, loosely) the same file: `Ac/Dc`, `Party/TRIP`;
        # one look at the library for every slot
        snap = lib._lookup(LOADABLE) if hasattr(lib, "_lookup") else None
        target = None if snap is None else lib._resolve(LOADABLE, cur, snap, loose=True)

        def names(n: str | None) -> bool:
            return n is not None and (n == cur or (
                target is not None and lib._resolve(LOADABLE, n, snap, loose=True) == target))

        if not (0 <= self.active < len(self.bank) and names(self.bank[self.active])):
            self.active = next((k for k, n in enumerate(self.bank) if names(n)), -1)

    def _loader(self):
        return getattr(self.lib, "loaded_patch", None)

    @property
    def active(self) -> int:
        """The slot lit (`load_slot`, `follow`): that of the loadable patch loaded on
        the deck this view is of, so one deck's load moves no other's light
        (`LoadedPatch.active_slot`). No loadable patches yet: this object's."""
        slot = getattr(getattr(self.lib, "loaded_patch", None), "active_slot", None)
        return slot if slot is not None else self.__dict__.get("active", -1)

    @active.setter
    def active(self, k: int) -> None:
        pre = getattr(self.lib, "loaded_patch", None)
        if getattr(pre, "active_slot", None) is not None:
            pre.active_slot = k
        else:
            self.__dict__["active"] = k

    @property
    def lit(self) -> int:
        """The slot a bank pad shows lit: `active`. `DeckInstall`'s is the deck
        off air's, the deck a press would load."""
        return self.active

    def load_slot(self, k: int) -> bool | None:
        """Slot k (F<k+1> for the first eight): the loadable patch it names,
        through the one loader. An empty slot, or a name with no file,
        loads nothing and says so. `active` is the slot that was asked
        for, so a loadable patch on two slots lights the one pressed. True when
        it loaded."""
        if not 0 <= k < len(self.bank):
            return None
        lib, name, key = self.lib, self.bank[k], slot_key(k)
        loaded_patch = self._loader()
        if name is None:
            lib.say(warning=f"{key}: an empty slot — hold its pad" + (
                f" (or ⇧{key})" if k < F_KEYS else "") + " to save the live state into it")
            return None
        if loaded_patch is None or lib.path_of(LOADABLE, name, loose=True) is None:
            lib.say(warning=f"{key}: no patch {name!r}")
            return None
        try:
            loaded_patch.load(name)
        except LibraryError as e:                     # a bad file: said, never fatal
            lib.error = f"library: {e}"
            return None
        self.active = k
        return True

    def save_slot(self, k: int) -> None:
        """⇧F<k+1>: the live state as the loadable patch slot k names — a new one,
        ``PRESET <k+1>``, for an empty slot — written over its file (the
        old text kept in the trash); the bank and the project file with
        it. A show file that cannot take
        the slot (`write`) leaves the bank as the file has it: the loadable patch
        is saved and in the list, and the footer says why."""
        loaded_patch = self._loader()
        if not 0 <= k < len(self.bank) or self.lib.reg is None:
            return
        if loaded_patch is None:
            self.bank_error = "patches: no patch loader"
            return
        was = self.bank[k]
        name = was or self._fresh_name(k)
        try:
            loaded_patch.save_as(name)
        except LibraryError as e:                     # a full disk must not stop the show
            self.bank_error = f"patches: {e}"
            return
        self.bank[k] = name
        self.active = k
        try:
            self.write()
        except (LibraryError, OSError) as e:
            self.bank[k] = was
            self.follow()                             # the light goes where the loadable patch is
            self._refused(f"saved {name} — {slot_key(k)} not changed", e)
            return
        self.bank_error = ""

    def _fresh_name(self, k: int) -> str:
        """``PRESET <k+1>``, made unique against every loadable patch there is."""
        taken = ({slug(n) for n in self.lib.list(LOADABLE)}
                 | {slug(n) for n in self.bank if n})
        base = name = f"PATCH {k + 1}"
        n = 1
        while slug(name) in taken:
            n += 1
            name = f"{base} ({n})"
        return name

    def next_empty(self) -> int | None:
        """The first empty slot, None on a full bank. The bank's own list
        is the one place its size is read."""
        return next((k for k in range(len(self.bank)) if self.bank[k] is None), None)

    def save_into(self, k: int) -> bool:
        """The desk's two-handed save (SAVE held, a
        bank pad tapped — `Param.save_into`, midi.py `_save_tap`): the live
        state as a **new** loadable patch in slot k — `save_new`'s loadable patch, its name
        (`next_name`, from the loaded one: TRIP → TRIP 2) and its show
        write, in slot k rather than the next empty one. **A filled slot
        takes the new loadable patch too**: the slot points at it, and the loadable patch
        it named keeps its file, untouched, and stays in the list, unpadded
        — exactly as "free this pad (keeps the preset)" leaves it. Nothing
        is overwritten and nothing goes to the trash. True when slot k now
        names the new loadable patch; False for a
        slot the bank does not have, a save that failed, or a show file
        that could not take the slot (the loadable patch is then saved and in the
        list, slot k is as it was, and `bank_error` and the footer say why)."""
        if not 0 <= k < len(self.bank):
            return False
        return self._save_new(k)

    def save_empty(self, k: int) -> bool:
        """An **empty** bank pad held midi.HOLD_S
        saves into its slot (`save_into`); a filled pad held only loads —
        nothing happens here and False is returned, so a long press that
        loaded a loadable patch blinks nothing (`Param.held` on `preset.select`).
        Saving onto a filled slot is the two-handed save's alone."""
        if not 0 <= k < len(self.bank) or self.bank[k] is not None:
            return False
        return self.save_into(k)

    def save_new(self) -> bool:
        """The live state as a **new** loadable patch, named from the loaded one
        (`next_name`), into the next empty slot (`preset.save_new`:
        learnable onto any button; the desk itself saves by holding an
        empty pad, `save_into`).
        It never overwrites: the name's slug is free among the loadable patch
        folder's file stems, every listed name (`_taken`) and the bank's
        names. The new loadable patch becomes the loaded one with a
        clean dot, as the panel's "as" does, so a second save counts on.
        A full bank saves to the list and says so. The show is written at
        once; no undo step — nothing live changes. True when a loadable patch was
        saved; False when none was (the reason is in `bank_error`), which
        the desk reads as "nothing to confirm" (midi.py blinks no light)."""
        return self._save_new(None)

    def save_named(self, name: str) -> bool:
        """`save_new` under a name the person gave (**save as** and
        **save to** on GRAPH's patch card): `name` is folder-qualified
        (``4-install-nov/distort/moo final``), its folder made when it is new. The
        same save as `save_new` in every other way — the new patch becomes the loaded
        one, takes the next empty pad, the show is written — and it never writes over
        a file either: a name taken (`_taken`, the bank's names) or one that could
        name no file (``../x``) is refused, with why in `bank_error` and on the
        warning line. True when it was saved."""
        name = "/".join(seg.strip() for seg in str(name).strip().split("/"))
        lib = self.lib
        key = lib._fold(LOADABLE, name) if name and not name.endswith("/") else None
        if key is None:
            return self._refuse(f"{name or 'an empty name'}: not a name a patch can have")
        taken = self._taken_now()
        if key in taken or self._on_disk(name):
            return self._refuse(f"{name}: there is a patch of that name already — "
                                "pick another, nothing is written over")
        return self._save_new(None, name)

    def _on_disk(self, name: str) -> bool:
        """Is the file a save of `name` would write already there, by the disk's own
        rules: on a Mac's disk, which folds case, ``moo.JSON`` is ``moo.json``,
        and the list (``*.json``) does not see it."""
        try:
            key = path_slug(name)
        except LibraryError:
            return False
        lib = self.lib
        folder, _, leaf = key.rpartition("/")
        if folder:
            folder = lib._folder_on_disk(folder) or folder
        return (lib.group_dir(lib.home, LOADABLE) / folder / f"{leaf}.json").exists()

    def next_save_name(self) -> str:
        """The name `save_new` would give now: the loaded patch's grown (moo → moo 2),
        in its folder; ``PATCH <n>`` at the top with nothing loaded."""
        lib = self.lib
        taken = self._taken_now()
        folder, base = lib.folder_of(LOADABLE, lib.current(LOADABLE))
        leaf = next_name(base, taken, key=lambda n: lib._fold(
            LOADABLE, f"{folder}/{n}" if folder else n))
        return f"{folder}/{leaf}" if folder else leaf

    def _taken_now(self) -> set:
        # stems as slugs: on a filesystem that folds case, `Trip-2.json`
        # is the file a save of "TRIP 2" would write over
        lib = self.lib
        return lib._taken(LOADABLE) | {lib._fold(LOADABLE, n) for n in self.bank if n}

    def _refuse(self, why: str) -> bool:
        self.bank_error = f"patches: {why}"
        self.lib.say(warning=self.bank_error)
        return False

    def _save_new(self, at: int | None, name: str | None = None) -> bool:
        """`save_new` into slot `at`, or the next empty one when None; under `name`
        (`save_named`, checked there), else the next name grown from the loaded one."""
        lib, loaded_patch = self.lib, self._loader()
        if lib.reg is None:
            return False
        if loaded_patch is None:
            self.bank_error = "patches: no patch loader"
            return False
        # the new loadable patch lands beside the loaded one — in
        # its folder, the library's root for a top-level one or none loaded
        if name is None:
            name = self.next_save_name()
        try:
            loaded_patch.save_as(name)
        except (LibraryError, OSError) as e:          # a full disk must not stop the show
            self.bank_error = f"patches: {e}"
            return False
        self.bank_error = ""
        k = self.next_empty() if at is None else at
        if k is None:
            lib.say(warning=f"saved {name} — {BANK_FULL}")
            return True
        was = self.bank[k]          # a filled slot (`save_into`): its loadable patch stays listed
        self.bank[k] = name
        self.active = k
        try:
            self.write()
        except (LibraryError, OSError) as e:
            # the loadable patch is saved and loaded, but the show could not take
            # it: the bank stays as the show's file has it, and it is said
            self.bank[k] = was
            self.active = -1
            self.bank_error = f"patches: {e}"
            lib.say(warning=f"saved {name} — the install could not be written: it is in "
                            f"the patch list ({e})")
            # `save_new` saved what it was asked to (the list has it); a
            # save into slot `at` did not land there — False, so the desk
            # blinks nothing over a slot that still names the old loadable patch
            return at is None
        self._room()
        kept = f" ({was} is still in the patch list)" if was is not None else ""
        lib.say(f"saved {name} → {slot_key(k)}{kept}")
        return True

    def put_slot(self, k: int, name: str) -> None:
        """Point slot k at a preset: the file must exist, else a warning and
        nothing changes. The show is written at once; no loadable patch file is
        written or deleted; no undo step."""
        if not 0 <= k < len(self.bank):
            return
        if self.lib.path_of(LOADABLE, name, loose=True) is None:
            self.lib.say(warning=f"{slot_key(k)}: no patch {name!r}")
            return
        self._set_slot(k, name, f"{slot_key(k)}: {name}")

    def clear_slot(self, k: int) -> None:
        """Empty slot k: the show is written at once; the loadable patch's file
        stays in the list."""
        if 0 <= k < len(self.bank) and self.bank[k] is not None:
            self._set_slot(k, None, f"{slot_key(k)}: cleared — {self.bank[k]} is still in "
                                    "the patch list")

    def _set_slot(self, k: int, name: str | None, said: str) -> None:
        """One slot's pointer, written into the show now; `active` follows
        the loaded patch to a slot that names it, or to none (`follow`).
        A show file that cannot be written leaves the slot as it was, and
        the footer says why."""
        lib, was = self.lib, self.bank[k]
        self.bank[k] = name
        try:
            self.write()
        except (LibraryError, OSError) as e:          # said, and the bank as on disk
            self.bank[k] = was
            self._refused(f"{slot_key(k)}: not changed", e)
            return
        self.bank_error = ""
        self.follow()
        self._room()
        lib.say(said)

    def _refused(self, what: str, e: Exception) -> None:
        """A bank change the show's file could not take: the reason under
        the bank (`bank_error`) and on the footer (`Library.say`)."""
        self.bank_error = f"patches: {e}"
        self.lib.say(warning=f"{what} — {e}")

    def _room(self) -> None:
        """The bank changed: an earlier "the bank is full" is no longer news."""
        if self.lib.warning.endswith(BANK_FULL):
            self.lib.warning = ""

    def cycle(self, step: int = 1) -> None:
        """Flip to the next filled slot — the APC's QUANT (`preset.next` /
        `preset.prev`). `preset.list.*` walk the list instead (`walk`)."""
        filled = [k for k, s in enumerate(self.bank) if s is not None]
        if not filled:
            return
        if self.active in filled:
            k = filled[(filled.index(self.active) + step) % len(filled)]
        else:
            k = filled[0] if step > 0 else filled[-1]
        self.load_slot(k)

    def walk(self, step: int = 1) -> str | None:
        """Load the next (step 1) or previous (−1) loadable patch of the loadable patch
        list — the list the PRESETS page shows and its ◀ ▶ step
        (`Library.list`: by name, case folded), wrapping at both ends;
        from a loadable patch not in it (none loaded) the first or the last
        (`Library.next` / `prev`). The list is read from disk each step, so a loadable patch saved
        a moment ago (`save_new`, the strip's "as") is in it. On
        `preset.list.next` / `prev`, which no factory row reaches (Learn
        puts them on a control) — not the bank,
        which the desk walks (`cycle`). A load is the drop-down's pick:
        one undo step; a bad file shows on the library's error line and
        the show runs on. Returns the name loaded, or None."""
        lib = self.lib
        if self._loader() is None:
            return None
        try:
            return lib.next(LOADABLE) if step > 0 else lib.prev(LOADABLE)
        except (LibraryError, OSError) as e:
            lib.error = f"library: {e}"
            return None

    def fade_to(self, step: int = 1) -> str | None:
        """`preset.fade.next` / `prev` where there is one deck (a headless rig, a
        test's panel): the walk alone, since there is nothing to fade into.
        `DeckInstall.fade_to` is the real verb."""
        return self.walk(step)

    def load_startup(self) -> bool | None:
        """The project's startup loadable patch, if it names one: a launch
        and a project load bring it up. A name with no file says so and
        the app keeps running on what it has. True when it loaded."""
        lib, loaded_patch, name = self.lib, self._loader(), self.startup
        if loaded_patch is None or not name:
            return None
        if lib.path_of(LOADABLE, name, loose=True) is None:
            lib.say(warning=f"startup: no patch {name!r}")
            return None
        try:
            loaded_patch.load(name)
        except LibraryError as e:
            lib.error = f"library: {e}"
            return None
        return True

    def load_launch(self) -> bool | None:
        """What a launch opens: with `Library.launch` at `LAUNCH_LATEST`, the
        newest of this Mac's recent loadable patches that loads; else, and
        where none does, the startup loadable patch (`load_startup`). The
        recent patches are left as they were: a launch's own load is not one
        a person made. True when one loaded."""
        lib, loaded_patch = self.lib, self._loader()
        held = lib.recent_held()
        try:
            if loaded_patch is not None and getattr(lib, "launch", None) == LAUNCH_LATEST:
                for name in lib.recent():
                    try:
                        loaded_patch.load(name)
                    except LibraryError as e:
                        lib.error = f"library: {e}"
                        continue
                    lib.error = ""
                    return True
            return self.load_startup()
        finally:
            lib.keep_recent(held)

    def home(self) -> bool | None:
        """Home: load the show's startup loadable patch
        — the `preset.home` trigger, on the Home key and the desk's
        OVERDUB. It is a load like any other, and one undo step under
        its own label: the push inside `LoadedPatch.load_doc` is the same
        frame's and is ignored (undo.py). A show that names no startup
        loadable patch says so and loads nothing; so does a name with no file, in
        `load_startup`'s words (neither opens a step). True when it loaded."""
        lib, name = self.lib, self.startup
        if not name:
            lib.say(warning=HOME_UNSET)
            return None
        if lib.warning == HOME_UNSET:                 # it names one now
            lib.warning = ""
        if self._loader() is not None and lib.path_of(LOADABLE, name, loose=True) is not None:
            undo.push_on(lib.reg, f"home → {name}", load=True)
        return self.load_startup()

    # ---- API ----

    def list(self) -> list[str]:
        """Every install by file stem."""
        return sorted(install_stem(p.name) for p in installs(self.lib.home))

    def path_for(self, name: str) -> Path:
        """The file an install of this name is in: ``installs/<slug>.json``."""
        return self.lib.home / INSTALLS / f"{slug(name)}{INSTALL_SUFFIX}"

    def play_at_launch(self, name: str | None) -> None:
        """The playlist a launch starts by itself, written into the install at once as
        the bank is; None for none. A file that cannot take it leaves it as it was, said."""
        if getattr(self, "path", None) is None:
            self.lib.say(warning="save the install first: then it can start a playlist at launch")
            return
        was = getattr(self, "plays", None)
        self.plays = name
        try:
            self.write()
        except (LibraryError, OSError) as e:
            self.plays = was
            self.lib.say(warning=f"the install could not be written: {e}")

    def load(self, name: str | Path, *, startup: bool = True) -> list[str]:
        """Open a show by name or path; returns unknown ids. Its startup
        loadable patch comes up with it unless `startup` is off (the file watch
        re-reading an edited project). A schema-1 file is refused
        (`_take`)."""
        lib = self.lib
        if isinstance(name, Path) or str(name).endswith(INSTALL_SUFFIX):
            path = Path(name)
        else:
            path = self.path_for(name)
        doc = _read_json(path)
        self.check(doc, path.name)
        # the file is read, nothing replaced yet: one step on the meta controller's
        # stack for the show; the startup loadable patch it brings up is a load, a step
        # on its deck's (undo.py)
        undo.push_meta(f"install {doc.get('name') or install_stem(path.name)}", load=True)
        self._take(doc, path, path.name)
        missing = self._apply()
        lib.report(missing, path.name)
        lib.say(f"install: {self.name}")
        lib.remember(self.stem)
        if startup:
            self.load_startup()
        return missing

    def new(self, name: str = UNTITLED) -> None:
        """A fresh show: default state, an empty bank, no file yet (not
        remembered until it is saved)."""
        lib = self.lib
        # one step on the meta controller's stack, and one on the deck's: a new
        # show puts every group's fresh values on both (undo.py)
        undo.push_meta("new install", load=True)
        undo.push_on(lib.reg, "new install", load=True)
        self._take({"schema": INSTALL_SCHEMA, "name": name}, None)
        self.name = name
        lib._fresh_layouts()                          # the layout the app started with…
        lib.restore(lib._fresh_all())                 # …and every group's fresh values
        self._apply()
        lib.say(f"install: new {name}")
        self.load_startup()

    def save(self, name: str | None = None) -> Path:
        """The meta controller into the project file (as `name` if given), with the
        bank and startup as held."""
        lib = self.lib
        held = (self.name, self.path, self.session, self.modules)
        if name:
            self.name = name
            self.path = self.path_for(name)
        # an analyzer this environment does not list keeps its values
        self.session = {**self.waiting(), **lib.reg.snapshot(part="shared_meta")}
        self.modules = {}
        for group, cur in lib._current.items():
            if (cur is None or group in lib._kinds or group not in SHARED_META_GROUPS
                    or group in NO_PRESETS):
                continue                              # a loadable patch's label, or a kind's
            if lib.path_of(group, cur) is not None:
                self.modules[group] = cur
            else:                                     # not in any library: keep a copy
                doc = lib.document(group, cur)
                self.modules[group] = {k: v for k, v in doc.items()
                                       if k not in ("schema", "group")}
        try:
            path = self.write()
        except (LibraryError, OSError):
            # nothing was written (a backup that could not be made, a full
            # disk): the show is still the one it was, under its own name
            self.name, self.path, self.session, self.modules = held
            raise
        lib.say(f"install: saved {self.name}")
        lib.remember(self.stem)
        return path

    def write(self) -> Path:
        """Write the document as held — the bank's autosave. A show never
        written has no file yet, so it never takes another's: when its name's
        file is there it is written under the next free name (`next_name`:
        ``untitled`` → ``untitled 2``) and renamed to it. A show from
        before install files (a ``hyperspace.project``) or an older install
        in the file's place is never written over: LibraryError, in words
        naming the tool that lifts it; nor is a newer install."""
        self.lib.writable()
        path, name = self.path, self.name
        if path is None:
            path = self.path_for(name)
            taken = {slug(n) for n in self.list()}
            while path.exists():   # the listing, and the volume's own lookup (its case rules)
                taken.add(slug(name))
                name = next_name(name, taken)
                path = self.path_for(name)
        try:
            old = json.loads(path.read_text()) if path.is_file() else None
        except (OSError, ValueError):
            old = None
        doc = self.to_doc()
        # an old show or install in the file's place is the tool's to lift, and a
        # newer install a newer build's: never written over
        refused = (install_refusal(old, path.name) if isinstance(old, dict)
                   and str(old.get("schema") or "").startswith(
                       (f"{PROJECT_KIND}/", f"{INSTALL_KIND}/")) else None)
        if refused:
            raise LibraryError(f"not written: {refused}")
        if name != self.name:
            self.name = doc["name"] = name
        self.path = path
        _write_json(self.path, doc)
        self.lib._sync(self.path)
        self._saved = (list(self.bank), self.startup)
        self._saved_layout = doc.get(LAYOUT) or {}
        return self.path

    def is_dirty(self) -> bool:
        """Does the live state differ from the file — the meta controller values,
        the bank or the startup loadable patch? Never saved counts as dirty."""
        reg = self.lib.reg
        if reg is None:
            return False
        return (self.path is None
                or not undo.alike(self.session, reg.snapshot(part="shared_meta"))
                or (self.bank, self.startup) != self._saved
                or written_layout(self) != getattr(self, "_saved_layout", {}))

def listed(index: dict[str, Path]) -> list[str]:
    """A group's names in list order: case folded, and two names that differ
    only in case by their files' paths, so the order never rests on the
    folder's. `index`: listed name → its file."""
    return sorted(index, key=lambda name: (name.lower(), str(index[name])))



def _and(items: list[str]) -> str:
    """``F6``, ``F6 and the startup preset``, ``F2, F6 and slot 9``."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------- marks

class _Landings:
    """One stack's share of what has landed in the library: the groups it answers
    for (`_mine`), read and put back. The two marks' common part."""

    def __init__(self, lib: Library):
        self.lib = lib

    def _mine(self, group: str, kinds) -> bool:
        raise NotImplementedError

    def _groups(self) -> set[str]:
        lib = self.lib
        kinds = lib._kinds
        return {g for g in lib.landed_groups() if self._mine(g, kinds)}

    def lands(self) -> dict:
        """{group: landed} — each of this stack's groups' name, reference and
        re-apply road, by reference: cheap enough to read every frame."""
        lib = self.lib
        return {g: lib.landed(g) for g in self._groups()}

    def mend(self, pre: dict, lands: dict) -> None:
        """After the restore of a step that is not a load: a group whose
        landed state the restore itself moved (`pre` is `lands()` from
        just before it) gets the step's own back, so the strip names what it named before
        the step. A group the restore left alone is left alone: a slider
        undone after a save-as stays on the new name."""
        lib = self.lib
        now = self.lands()
        for group in {*pre, *now}:
            if now.get(group) != pre.get(group):
                lib.reland(group, lands.get(group, (None, None, None)))

    def _reland(self, landed: dict) -> None:
        """Every one of this stack's groups as `landed` has it: a group that had
        no landing then has none now (`Library.reland`)."""
        lib = self.lib
        for group in self._groups() - set(landed):
            lib.reland(group, (None, None, None))
        for group, was in landed.items():
            lib.reland(group, was)


class Marks(_Landings):
    """What is loaded on one `Deck`, for an undo step that undoes a load (undo.py;
    per deck, scoped to the loadable patch): that deck's landed names and clean
    references, and the loaded patch's
    note. Opaque to undo.py, which only calls `take`, `before` and `put` — so
    after undoing a load the library says the earlier loadable patch is loaded
    again, and Save cannot write the earlier look over the later file.

    The meta controller's half is `MetaMarks`, on its own stack: the show, the
    shared meta groups' labels, each group's layout. So a deck's undo never relands
    the one strip the meta controller has."""

    def _mine(self, group: str, kinds) -> bool:
        return group in kinds or group not in SHARED_META_GROUPS

    def _show(self) -> tuple:
        """Which show this is, and the GRAPH page's positions of its fixture nodes:
        a tidy on a deck moves them, and undoing it puts them back
        while the show is the same one."""
        pr = self.lib.install
        return (pr.ident(), copy.deepcopy(getattr(pr, "layout", {})))

    def take(self) -> tuple:
        """(`_show`, {group: landed}, the loaded patch's note and the notes
        its load left for the panel, the loaded patch's graph —
        `loadable.GraphSection.mark`, None with no loadable patches), the
        loaded patch's GRAPH page layout (`LoadedPatch.layout`),
        the media channels' bins (`LoadedPatch.media`), the GRAPH
        page's groups (`LoadedPatch.groups`) and the floor under
        their numbers (`LoadedPatch.group_high`), the loadable patch's bus
        cuts (`LoadedPatch.bus`), its node mode
        (`LoadedPatch.node_mode`) and whether it was opened from no file
        (`LoadedPatch.unsaved`: undoing New hands back a patch that has one,
        and Save writes that file as it always did), and its layout's serial
        (`gave_layout`: an undone load hands every panel its arrangement back)."""
        pre = self.lib.loaded_patch
        gs = getattr(pre, "graph", None)
        return (self._show(), self.lands(),
                (getattr(pre, "note", ""), list(getattr(pre, "notes", ())),
                 list(getattr(pre, "desk_notes", ()))),
                gs.mark() if gs is not None else None,
                copy.deepcopy(getattr(pre, "layout", None) or {}),
                self._bins(pre),
                copy.deepcopy(getattr(pre, "groups", None) or []),
                getattr(pre, "group_high", 0),
                getattr(pre, "bus", None),
                getattr(pre, "node_mode", None),
                bool(getattr(pre, "unsaved", False)),
                getattr(pre, "layout_serial", 0))

    @staticmethod
    def _bins(pre):
        """The media channels' bins, None without them."""
        media = getattr(pre, "media", None)
        return media.to_json() if media is not None else None

    def equal(self, mark: tuple) -> bool:
        """Would `put(mark)` change nothing now? So not by another show's name: the
        show is `MetaMarks`', and across a change of show `put` leaves it be."""
        now = self.take()
        if mark[1:] != now[1:]:
            return False
        return mark[0][0] != now[0][0] or mark[0][1] == now[0][1]

    def before(self, mark: tuple) -> None:
        """First in a restore: the loaded patch's graph goes back first of all:
        an effect instance's params (`acid.2.*`) exist before
        their values land."""
        gs = getattr(self.lib.loaded_patch, "graph", None)
        if mark[3] is not None and gs is not None:
            gs.put(mark[3])

    def put(self, mark: tuple) -> None:
        """Last in a restore: each of the deck's groups' name, reference and
        re-apply road as they were (`Library.reland`; a group that had none then
        has none now), the loaded patch's note and its load's notes for the
        panel, and the bank's lit slot. While the show is the same one its GRAPH
        page positions go back too (the undo of a tidy; they are not in its file
        until it is saved). The rest of the show is `MetaMarks`'."""
        lib, pr = self.lib, self.lib.install
        (show, landed, note, _graph, layout, bins, groups, group_high, bus) = mark[:9]
        # (a step from before a hot reload has no node mode and no unsaved flag)
        mode = mark[9] if len(mark) > 9 else None
        unsaved = mark[10] if len(mark) > 10 else None
        if show[0] == pr.ident():
            pr.layout = copy.deepcopy(show[1])
        self._reland(landed)
        # the loaded patch is duck-typed here: this module never imports
        # `loadable` (that import runs the other way)
        pre: Any = lib.loaded_patch
        if pre is not None:
            pre.note, pre.notes, pre.desk_notes = note[0], list(note[1]), list(note[2])
            pre.layout = copy.deepcopy(layout)   # the GRAPH page's positions
            if len(mark) > 11:                   # which load the arrangements are of
                pre.layout_serial = mark[11]
            media = getattr(pre, "media", None)
            if bins is not None and media is not None:
                media.from_json(bins)            # the bins
            pre.groups = copy.deepcopy(groups)   # the GRAPH page's groups
            pre.group_high = max(pre.group_high, group_high)   # …and their floor
            if bus is not None:                  # the bus cuts
                pre.bus = bus
            if mode is not None:                 # the node mode
                pre.node_mode = mode
            if unsaved is not None:              # opened from a file, or from none
                pre.unsaved = unsaved
        pr.follow()


class MetaMarks(_Landings):
    """What is loaded on the meta controller, for its stack: the
    show's own fields, the shared meta groups' landed names and clean references (the
    one strip the meta controller has) and each group's layout. `lib` is the one
    library. **The show's mark is here and on no deck's stack:** a show is what is
    set for a performance, so undoing a show load is ⌘Z in a meta section, and the
    startup loadable patch it brought up is a load on its deck's stack."""

    def _mine(self, group: str, kinds) -> bool:
        return group in SHARED_META_GROUPS and group not in kinds

    def take(self) -> tuple:
        """(the show's mark, {group: landed}, {group: its `extra` hook's dict —
        the band layout})."""
        lib = self.lib
        return (lib.install.mark(), self.lands(),
                {g: copy.deepcopy(hook()) for g, hook in lib._extra_hooks.items()})

    def before(self, mark: tuple) -> None:
        """First in a restore: a group whose layout differs from the mark's gets
        it back through its own `on_layout` hook, so its params exist before their
        values land — the order `_apply_doc` keeps."""
        lib = self.lib
        for group, extra in mark[2].items():
            hook, now = lib._layout_hooks.get(group), lib._extra_hooks.get(group)
            if hook is None or now is None or not extra or extra.get("layout") is None:
                continue
            if now() != extra:
                hook(extra["layout"])
                lib._fresh_of(group)

    def put(self, mark: tuple) -> None:
        """Last in a restore: the shared meta groups' names, references and re-apply
        roads as they were. The show's own fields go back (`Install.remark`) only
        when the show itself differs — the undo of a show load. Otherwise the bank
        and startup are left as they are: they are in the show's file the moment
        they change, and reverting them in memory would make the show's dirty dot
        lie. `last_install` is never rewritten."""
        pr = self.lib.install
        show, landed, _extras = mark
        if Install.ident_of(show) != pr.ident():
            pr.remark(show)
        self._reland(landed)
        pr.follow()


# ---------------------------------------------------------------- library

class Library:
    """Module presets, loadable patches and projects over one registry.

    Built before the registry (the loadable patch bank's params need the
    project's bank), bound to it with ``attach(reg)``, which also captures
    the fresh-object values and applies the show a launch opens. `home` is
    the library tree — the one tier; tests pass a tmp_path and never touch
    ~/Hyperspace. A document kind (`kind`; loadable.py's `LoadedPatch`) adds a
    group whose files the library keeps and someone else applies;
    ``presets`` is the `LoadedPatch` the bank loads through (None until app.py
    builds it after the router).
    """

    # the panel's deck's, once pointed; one deck's own: `DeckLibrary`
    reg = Through("reg")
    loaded_patch = Through("loaded_patch")

    def __init__(self, home_dir: Path | None = None, *, machine: Path | None = None,
                 period: float = 0.5):
        # `home` is the library root — loadable patches, installs, patches, the
        # trash; `machine` the home for this machine's own files (the machine
        # store here; config, bindings, logs in app.py). The same folder
        # unless [library] path points elsewhere
        self.home = ensure_home(home_dir) if home_dir is None else Path(home_dir)
        self.machine = self.home if machine is None else Path(machine)
        # a named shared library that is not there: never created,
        # nothing written into it, nothing listed — said once here and in
        # red on the SYSTEM page for as long as it runs
        self.missing: Path | None = None
        if (home_dir is not None and self.machine != self.home
                and not self.home.is_dir()):
            self.missing = self.home
            _missing.add(self.home)
        else:
            _missing.discard(self.home)
            (self.home / INSTALLS).mkdir(parents=True, exist_ok=True)
        self.period = period
        self.reg = None            # (`reg`, below: the panel's deck's, once pointed)
        self.status = ""
        self.error = ""
        self.warning = ""
        # how many times `say` set each of `status` and `warning`: a line
        # said again in the same words shows again (the footer, ui.py).
        # Every line is set through `say`; only a clear ("") is assigned
        self.said: dict[str, int] = {}
        self._fresh: dict[str, Any] = {}
        self._current: dict[str, str | None] = {}     # group → loaded patch name
        self._loaded: dict[str, Any] = {}             # group → what that load produced
        self._layout_hooks: dict[str, Any] = {}
        self._layout_values: dict[str, Any] = {}
        self._extra_hooks: dict[str, Any] = {}    # group → what a save adds beside values
        self._fresh_hooks: dict[str, Any] = {}    # group → the built-with values of late ids
        self._load_hooks: dict[str, Any] = {}     # group → told the name after a load
        self._adopted: dict[str, Any] = {}        # group → how to re-apply an adopted loadable patch
        self._kinds: dict[str, DocKind] = {}      # group → a document kind of its own
        self._kinds[PATCHES] = _patch_kind()      # spawned, never loaded
        self._kinds[PLAYLISTS] = _playlist_kind()  # played, never landed
        self._fresh_extra: dict[str, dict] = {}   # group → its extra (layout) at attach
        self._defaults: dict[str, dict[str, Any]] = {}   # defaults(group), until a file moves
        self._docs: dict[Path, tuple[float, dict]] = {}   # parsed files, by mtime
        self._mtimes: dict[Path, float] = {}
        self._next = 0.0
        self.loaded_patch = None        # loadable.LoadedPatch, set by its constructor (`presets`, below)
        self.launch = self._read_launch()   # what a launch opens here (`Install.load_launch`)
        self.install = Install(self)
        if self.missing is not None:
            text = missing_text(self.missing)
            print(f"library: {text}", file=sys.stderr)
            self.say(warning=text)
        self._open_default()
        self._mtimes = self._scan()

    def writable(self) -> None:
        """Raise LibraryError when the shared library is missing:
        every write into the library asks first."""
        missing = self.__dict__.get("missing")      # (a Library from before a hot reload)
        if missing is not None:
            raise LibraryError(missing_text(missing))

    def say(self, status: str | None = None, *, warning: str | None = None) -> None:
        """Set `status` or `warning` and count it in `said`, so the footer
        shows the line again even when its words are the ones it showed
        last (two loadable patches put into slots one after the other,
        a slot cleared twice). Every line that reports something that just
        happened goes through here (an empty F-key pressed
        twice, home with no startup loadable patch pressed twice); a plain assignment
        is for clearing a line, and is not counted — so nothing that
        assigned the same words every frame could hold the footer open."""
        said = self.__dict__.setdefault("said", {})   # (a Library from before a hot reload)
        if status is not None:
            self.status = status
            said["status"] = said.get("status", 0) + 1
        if warning is not None:
            self.warning = warning
            said["warning"] = said.get("warning", 0) + 1

    # ---- which deck: this object is the panel's view ----

    @property
    def base(self) -> Library:
        """The one library, whichever view this is (`DeckLibrary`)."""
        return self

    def on_deck(self, loaded_patch=None) -> DeckLibrary:
        """The library as one deck sees it (`DeckLibrary`), for `presets`; None:
        they are not built yet, and the `LoadedPatch` handed it says so."""
        return DeckLibrary(self, loaded_patch)

    def attach(self, reg: Registry) -> list[str]:
        """Bind the registry; its state right now is what "default" means.
        A group registered later is adopted the first time it is asked
        about (`_fresh_of`), so ``reset`` and ``is_dirty`` work for it too."""
        self.reg = reg
        self._fresh = reg.snapshot()
        # what a group's `extra` hook says now — the analyzer's layout as the
        # app started — is the fresh layout `Install.new` goes back to
        self._fresh_extra = {g: hook() for g, hook in self._extra_hooks.items()}
        self._defaults.clear()
        pr = self.install
        try:                       # the remembered show, read before its hooks were here
            pr.check({"modules": pr.modules, TUNING: pr.session},
                     pr.path.name if pr.path else pr.name)
        except LibraryError as e:  # launch on an untitled show; the file stays as it is
            self.error = f"library: {e}"
            pr._take({"schema": INSTALL_SCHEMA, "name": UNTITLED}, None)
        missing = pr._apply()
        self.report(missing, pr.name)
        return missing

    def _fresh_layouts(self) -> None:
        """Every group with a layout hook back to the layout it started with."""
        for group, extra in self._fresh_extra.items():
            hook = self._layout_hooks.get(group)
            if hook is not None and extra and extra.get("layout") is not None:
                hook(extra["layout"])
                self._fresh_of(group)

    def _fresh_of(self, group: str) -> dict[str, Any]:
        """The values a group's objects were built with — captured at
        attach(), or, for a param registered after it (a band a layout
        made), the first time anyone asks about its group; a
        newly adopted id drops the group's cached defaults."""
        reg = self.reg
        if reg is not None:
            new = [k for k in reg.snapshot(group) if k not in self._fresh]
            if new:
                snap = reg.snapshot(group)
                hook = self._fresh_hooks.get(group)
                built = hook(new) if hook is not None else {}
                self._fresh.update((k, built.get(k, snap[k])) for k in new)
                self._defaults.pop(group, None)
        return {k: v for k, v in self._fresh.items() if reg is not None and k in reg
                and in_group(reg[k], group)}       # (a shared meta key of the group left out)

    def _fresh_all(self) -> dict[str, Any]:
        for g in {p.group for p in (self.reg or []) if p.persist and p.group}:
            self._fresh_of(g)
        return dict(self._fresh)

    def kind(self, group: str, schema: str, *, load, document, signature,
             versions: tuple[int, ...] = (1,), text=None) -> None:
        """Register a document kind for `group` (see DocKind): its files
        live under ``<root>/<group>/`` like any loadable patch's, the strip drives
        them, and the hooks apply and produce them."""
        self._kinds[group] = DocKind(schema, tuple(versions), load, document, signature, text)

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(self._kinds)

    def on_layout(self, group: str, hook, values=None) -> None:
        """Register who rebuilds a group's params from a loadable patch's `layout`,
        and, as `values`, who reads the {id: value} a layout sets (a band's
        centre, Q and curve) without applying it (`_laid`)."""
        self._layout_hooks[group] = hook
        if values is None:
            self._layout_values.pop(group, None)
        else:
            self._layout_values[group] = values

    def _laid(self, group: str, name: str, doc: dict) -> dict[str, Any]:
        """The values `doc`'s layout sets, read without applying it: a patch's
        own, under any its ``values`` name and over the group's defaults.
        A layout the reader can't read is a LibraryError, the file named."""
        read = self._layout_values.get(group)
        layout = doc.get("layout")
        if read is None or layout is None:
            return {}
        try:
            return dict(read(layout))
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            raise LibraryError(f"{group_word(group)}/{name}: layout: {e!r}") from e

    def fresh_from(self, group: str, hook) -> None:
        """Register where a param of `group` registered after `attach` gets
        its fresh value: ``hook(ids)`` returns {id: value} for those it knows
        (a bank voice's knobs, as a fresh voice holds them); the rest are
        adopted at the value they hold when first asked about."""
        self._fresh_hooks[group] = hook

    def extra(self, group: str, hook) -> None:
        """Register what a save of this group writes beside its values — the
        analyzer's ``{"layout": …}`` — so a loadable patch saved from the strip
        carries it without the caller knowing.
        Registered after attach(), what it says now is the group's fresh extra."""
        self._extra_hooks[group] = hook
        if self.reg is not None and group not in self._fresh_extra:
            self._fresh_extra[group] = hook()

    def on_apply(self, group: str, hook) -> None:
        """Register who is handed a module preset of this group as it lands
        — ``hook(name, doc)``, after its values, inside its undo step (no
        group registers one). A load through the strip, a step
        or a file watch: not a rename, not a show."""
        self.__dict__.setdefault("_apply_hooks", {})[group] = hook

    def on_load(self, group: str, hook) -> None:
        """Register who is told the name a load of this group landed."""
        self._load_hooks[group] = hook

    def _kept(self) -> dict:
        """This Mac's memory as the machine store holds it: the keys
        `LAST_INSTALL`, `RECENT` and `LAUNCH`, those it has."""
        return machinestore.read(self._machine(), machinestore.LIBRARY)

    def last_install(self) -> str | None:
        """The install opened last (the machine store's `LAST_INSTALL`), or
        None: two machines sharing a library each open their own."""
        name = self._kept().get(LAST_INSTALL)
        return name.strip() or None if isinstance(name, str) else None

    def remember(self, name: str) -> None:
        """Note `name` — an install's file name less ``.json``
        (`Install.stem`) — as the install a launch opens; a
        write that fails costs only the memory."""
        machinestore.keep(self._machine(), machinestore.LIBRARY, {LAST_INSTALL: name})

    def _machine(self) -> Path:
        return self.__dict__.get("machine") or self.home   # (one from before a hot reload)

    def _read_launch(self) -> str:
        """What the machine store's `LAUNCH` says a launch opens; the startup
        patch for no key or words that are none of `LAUNCH_OPENS`."""
        said = self._kept().get(LAUNCH)
        return said if isinstance(said, str) and said in LAUNCH_OPENS else LAUNCH_STARTUP

    def set_launch(self, opens: str) -> str:
        """Keep `opens`, one of `LAUNCH_OPENS`, as what a launch opens on
        this Mac, from the next launch on. LibraryError, nothing changed, for
        other words or a store that cannot be written."""
        if opens not in LAUNCH_OPENS:
            raise LibraryError(f"a launch opens one of {', '.join(LAUNCH_OPENS)}, not {opens!r}")
        try:
            machinestore.write(self._machine(), machinestore.LIBRARY, {LAUNCH: opens})
        except machinestore.StoreError as e:
            raise LibraryError(str(e)) from e
        self.launch = opens
        return opens

    def recent_held(self) -> list[str]:
        """The names the machine store's `RECENT` holds, the newest first,
        whether or not each is still a loadable patch; [] for none."""
        names = self._kept().get(RECENT)
        if not isinstance(names, list):
            return []
        return [n for n in dict.fromkeys(names) if isinstance(n, str) and n][:RECENT_KEPT]

    def keep_recent(self, names: list[str]) -> None:
        """Write `names` as the recent loadable patches, the newest first; a
        write that fails costs only the memory."""
        names = list(dict.fromkeys(names))[:RECENT_KEPT]
        machinestore.keep(self._machine(), machinestore.LIBRARY, {RECENT: names})

    def note_recent(self, name: str | None) -> None:
        """Loadable patch `name` was loaded or saved now: the newest of the recent ones."""
        if name:
            self.keep_recent([name, *self.recent_held()])

    def recent(self, *, fill: bool = False) -> list[str]:
        """This Mac's recent loadable patches by listed name, the newest
        first: those of `recent_held` the library lists now. With `fill`,
        where they are fewer than `RECENT_KEPT` (a Mac that has loaded
        nothing yet, a library another Mac filled), the rest of the library
        follows them, the file written last first, up to that many."""
        held = self.recent_held()
        if not held and not fill:
            return []
        index = self._index(LOADABLE)
        out = [n for n in held if n in index]
        if not fill or len(out) >= RECENT_KEPT:
            return out

        def written(name: str) -> float:
            try:
                return index[name].stat().st_mtime
            except OSError:
                return 0.0
        rest = sorted((n for n in listed(index) if n not in out), key=written, reverse=True)
        return [*out, *rest][:RECENT_KEPT]

    def _open_default(self) -> None:
        """The install a launch opens: the one opened last
        (`last_install`), if its file is there and reads. Otherwise — no
        last install, a remembered one that is gone or will not open (the
        reason in `error`) — an unsaved install called
        ``untitled`` with an empty bank, which a save writes into the
        library."""
        name = self.last_install()
        if name:
            user = self.install.path_for(name)
            if user.is_file():
                try:
                    self.install._take(_read_json(user), user, user.name)
                    return
                except LibraryError as e:
                    self.error = f"library: {e}"
        self.install._take({"schema": INSTALL_SCHEMA, "name": UNTITLED}, None)

    # ---- the tree ----

    def _roots(self):
        """The library's one root — none while a named shared library is
        missing (nothing listed, nothing written)."""
        if self.__dict__.get("missing") is None:
            yield self.home

    def groups(self) -> list[str]:
        """Every group with a persisted param, a document kind or a folder of
        patches of one group (``patches/<group>/``) — less ``macro``: a macro's
        meaning is its subscribers, which live in the loadable patch, so it gets
        no module-preset strip; and less the groups with no module presets
        (`NO_PRESETS`)."""
        out = {p.group for p in (self.reg or [])
               if p.persist and p.group and p.group != "macro"}
        out.update(self._kinds)
        for root in self._roots():
            if (root / PATCHES).is_dir():
                out.update(d.name for d in (root / PATCHES).iterdir()
                           if d.is_dir() and not d.name.startswith("."))
        return sorted(out - set(NO_PRESETS))

    def group_dir(self, root: Path, group: str) -> Path:
        """Where `group`'s files live under `root`: a document
        kind's — the loadable patches, the patches — in ``<root>/<group>/``; every
        other group's, its patches of one group (what module presets
        were), in ``<root>/patches/<group>/`` (`group_folder`, the one table)."""
        return root / group_folder(group, self._kinds)

    def _files(self, group: str) -> dict[str, Path]:
        """file key → path, every file of the group's folder (`group_dir`):
        the stem, and for the loadable patches the path under
        ``loadable/`` less ``.json`` — ``party/deep/c`` — every folder down,
        less hidden ones (``.cache``)."""
        out: dict[str, Path] = {}
        for root in self._roots():
            d = self.group_dir(root, group)
            if not d.is_dir():
                continue
            if group != LOADABLE:
                out.update((p.name[:-5], p) for p in d.glob("*.json"))
                continue
            for p in self._tree(d)[0]:
                out[p.relative_to(d).as_posix()[:-5]] = p
        return out

    def _tree(self, d: Path) -> tuple[list[Path], list[str]]:
        """The loadable patches' folder walked (`_walk_dirs`): its ``*.json`` files
        and its folders (``party``, ``party/deep``)."""
        hit = self._walked(d)
        return hit["files"], hit["folders"]

    def _walked(self, d: Path) -> dict:
        """`_tree`'s walk, kept until a folder's mtime
        moves (a file or folder made, removed or renamed in it), the
        library writes (`_sync`) or WALK_TTL passes (a coarse or cloud
        filesystem's mtime may not move) — as `_doc` keeps a parse: the
        panel asks for the list every frame. Beside it, built on first ask,
        the files by `fold` (`byfold`, `path_of`'s miss)."""
        walks = self.__dict__.setdefault("_walks", {})   # (a Library from before a reload)
        hit = walks.get(d)
        now = _now()
        if (hit is not None and now - hit["at"] < WALK_TTL
                and all(_mtime(p) == m for p, m in hit["stamps"].items())):
            return hit
        stamps: dict[Path, int | None] = {}
        files: list[Path] = []
        folders: list[str] = []
        for h, found in _walk_dirs(d):
            stamps[h] = _mtime(h)
            files.extend(found)
            if h != d:
                folders.append(h.relative_to(d).as_posix())
        walks[d] = hit = {"at": now, "stamps": stamps, "files": files, "folders": folders}
        return hit

    def _byfold(self) -> dict[str | None, list[Path]]:
        """Every loadable patch file by `fold` of its key (``party/trip``), kept
        with the walk — a list per key: two files may fold to one
        (`_resolve` refuses to pick)."""
        out: dict[str | None, list[Path]] = {}
        for root in self._roots():
            d = root / LOADABLE
            if not d.is_dir():
                continue
            hit = self._walked(d)
            if "byfold" not in hit:
                byfold: dict[str | None, list[Path]] = {}
                for p in sorted(hit["files"]):
                    byfold.setdefault(fold(p.relative_to(d).as_posix()[:-5]), []).append(p)
                hit["byfold"] = byfold
            for k, ps in hit["byfold"].items():
                out.setdefault(k, []).extend(ps)
        return out

    def _folder_on_disk(self, folder: str) -> str | None:
        """The folder under ``loadable/`` that `folder` names, spelled as it
        is on disk (``Party`` for ``party``: APFS folds case, so both are
        one folder and the list says it one way) — None when there is none."""
        want = fold_folder(folder)
        if want is None:
            return None
        if want == "":
            return ""
        for root in self._roots():
            d = root / LOADABLE
            if d.is_dir():
                for f in self._tree(d)[1]:
                    if fold_folder(f) == want:
                        return f
        return None

    def _prefix(self, group: str, path: Path | None) -> str:
        """The folder a loadable patch file sits in under ``loadable/``, ending in
        ``/`` (``party/``) — ``""`` at the top, for any other group, or a
        path outside the library."""
        if group != LOADABLE or path is None:
            return ""
        try:
            rel = path.parent.relative_to(self.home / group).as_posix()
        except ValueError:
            return ""
        return "" if rel == "." else f"{rel}/"

    def _fold(self, group: str, name: str) -> str | None:
        """What a name is compared by — case and spacing folded: its slug,
        and for a loadable patch its folder too (``party/trip-2``, `path_slug`
        lowered); None for a loadable patch name that could not name a file
        (``../x``)."""
        return slug(name) if group != LOADABLE else fold(name)

    def folder_of(self, group: str, name: str | None) -> tuple[str, str]:
        """(folder, leaf) of a loadable patch name — one rule: a
        ``/`` in a listed name always means a folder (a file's own ``/`` is
        listed as ``" - "``, `harmless`), so the name is split at its last
        ``/``; ``""`` is the top. Any other group has no folders."""
        if not name:
            return "", name or ""
        return split_name(name) if group == LOADABLE else ("", name)

    def _leaf(self, group: str, path: Path) -> str:
        """The name a file is listed by, less its folder: its own ``name``
        (else its stem), for a loadable patch with any ``/`` made harmless."""
        return self._shown(group, self._name_of(path))

    @staticmethod
    def _shown(group: str, name: str) -> str:
        return harmless(name) if group == LOADABLE else name

    def _doc(self, path: Path) -> dict:
        """The parsed file, re-read only when its mtime moved (UI polls per frame)."""
        try:
            mtime = path.stat().st_mtime
        except OSError as e:
            raise LibraryError(f"{path.name}: {e}") from e
        hit = self._docs.get(path)
        if hit is None or hit[0] != mtime:
            self._docs[path] = hit = (mtime, _read_json(path))
        return hit[1]

    def _name_of(self, path: Path) -> str:
        try:
            return str(self._doc(path).get("name") or path.name[:-5])
        except LibraryError:
            return path.name[:-5]

    def _index(self, group: str, files: dict[str, Path] | None = None) -> dict[str, Path]:
        """display name → path; a name is also reachable by its slug.

        Two files of one folder with the same name inside — a cloud
        client's conflict copy, ``hi-frek (Dan's conflicted copy …).json``
        beside ``hi-frek.json`` — are both listed: the file whose
        stem is the name's slug keeps the name (else the lower stem), and
        the other is listed under its file stem, to be loaded, renamed or
        deleted.

        A loadable patch in a folder under ``loadable/`` is listed by its
        **folder-qualified** name: ``party/TRIP`` for
        ``loadable/party/trip.json`` whose own ``name`` is ``TRIP`` — the
        file keeps the leaf, the folder is the path. A top-level loadable patch's
        name is bare, as before, so the rule above holds per folder. A
        file's own ``/`` is listed as ``" - "`` (`harmless`): a ``/`` in a
        listed name is always a folder."""
        out: dict[str, Path] = {}
        for p in (self._files(group) if files is None else files).values():
            pre = self._prefix(group, p)
            leaf = self._leaf(group, p)
            name = pre + leaf
            prev = out.get(name)
            if prev is not None:
                want = slug(leaf)
                keep, other = ((prev, p) if prev.name[:-5] == want
                               else (p, prev) if p.name[:-5] == want
                               else tuple(sorted((prev, p), key=lambda q: q.name)))
                out[name] = keep
                out.setdefault(self._prefix(group, other) + other.name[:-5], other)
                continue
            out[name] = p
        return out

    def path_of(self, group: str, name: str, *, loose: bool = False) -> Path | None:
        """The file a name resolves to: a listed name; else a file key —
        the slug, and for a loadable patch its folder and slug compared by `fold`
        (``Party/Trip`` finds ``loadable/party/trip.json``, as APFS does).
        With `loose` — a **read** only: a load, a pad, the startup loadable patch,
        what a show still names — a loadable patch name whose folder is not on
        disk also tries its `slug` among the top-level files, an old show's
        ``Ac/Dc`` for the top-level ``ac-dc.json``; and, its
        folder gone (renamed or removed in Finder while the app was shut),
        the one patch with that leaf in any other folder. A patch moved while
        the app runs is followed by `poll` (`_hand_moves`). A
        writer (`save_as`, `delete`, `rename`) never takes that road:
        ``party/TRIP`` typed with no ``party/`` is a new file in a new
        folder, never the top-level ``party-trip.json``. None for none, and
        for a loadable patch name that could not name a file inside ``loadable/``
        (``../x``, ``/etc/x``). Two files that answer to one spelling
        (``trip_2.json`` and ``trip-2.json``) resolve to neither by a fold:
        the file key spelled as on disk finds its own, any other spelling
        neither (a loose read says which two)."""
        say = (lambda text: self.say(warning=text)) if loose else None
        return self._resolve(group, name, self._lookup(group), loose=loose, say=say)

    def _lookup(self, group: str) -> tuple:
        """What `_resolve` reads, taken once per operation (a rename or a
        frame's ask lists the folder once): the index, the
        file keys, and for the loadable patches the files by `fold` and the folders
        on disk folded."""
        files = self._files(group)
        idx = self._index(group, files)
        if group != LOADABLE:
            return idx, files, {}, set()
        folders: set[str | None] = set()
        for root in self._roots():
            if (root / LOADABLE).is_dir():
                hit = self._walked(root / LOADABLE)
                if "folded" not in hit:                 # kept with the walk, as byfold
                    hit["folded"] = {fold_folder(f) for f in hit["folders"]}
                folders |= hit["folded"]
        return idx, files, self._byfold(), folders

    @staticmethod
    def _resolve(group: str, name: str, snap: tuple, *, loose: bool,
                 say=None, elsewhere: bool = True) -> Path | None:
        """`path_of` over a `_lookup` snapshot. A fold that two files answer
        to (``trip_2`` / ``trip-2``; ``Trip`` / ``trip`` on a case-sensitive
        disk) is never settled by sort order: a name that is a file key as
        on disk (``trip_2``) finds that file, any other spelling neither,
        and `say` (a loose read's) is told which two. `elsewhere` off: a
        loose read less its last road, the patch moved by hand — for a
        caller asking what a name is, not what a slot meant by it."""
        idx, files, byfold, folders = snap
        hit = idx.get(name)
        if hit is not None:
            return hit
        if group != LOADABLE:
            return files.get(slug(name))
        key = fold(name)
        if key is None:
            return None
        hit = files.get(name)                       # a file key, as it is on disk
        if hit is not None:
            return hit

        def one(k: str | None) -> Path | None:
            found = byfold.get(k) or []
            if len(found) == 1:
                return found[0]
            if found and say is not None:
                say(f"{name}: two patches answer to that name — "
                    f"{found[0].name} and {found[1].name}; rename one")
            return None

        if byfold.get(key) or not loose:
            return one(key)
        folder, leaf = split_name(name)
        if folder and fold_folder(folder) not in folders:
            hit = one(slug(name))                   # a top-level key has no "/"
            if hit is not None:
                return hit
        # a file moved to another folder by hand (Finder), which no install
        # was told of: the one patch anywhere with that leaf — by its listed
        # name or its file's stem. Two of them: neither, and `say` which
        # (a folder still on disk means the file was deleted or moved
        # out of it, and a leaf alone cannot tell which — so no guess)
        if not elsewhere or not folder or fold_folder(folder) in folders:
            return None
        want = slug(leaf)
        found = sorted({p for n, p in idx.items() if slug(split_name(n)[1]) == want}
                       | {p for k, p in files.items() if slug(k.rpartition("/")[2]) == want})
        if len(found) == 1:
            return found[0]
        if found and say is not None:
            say(f"{name}: not where it was, and two patches have that name — "
                f"{found[0].parent.name}/{found[0].name} and "
                f"{found[1].parent.name}/{found[1].name}")
        return None

    def name_at(self, path: Path, group: str = LOADABLE) -> str | None:
        """The name the file at `path` is listed by — a file picked in a
        file dialog (ui_browse) — or None for a file that is no patch of
        the group in this library.

        The **path itself** is answered before a file that resolves to it, so a
        symlink beside the patch it points at is its own listed name and not the
        target's: a pick is the file the dialog named, and which of the two the
        index holds first cannot decide it. Resolving is the second road, for the
        same file reached by another path (``/var`` for ``/private/var``, a
        symlinked folder above it)."""
        path = Path(path)
        for name, p in self._index(group).items():
            if p == path:
                return name
        try:
            want = path.resolve()
        except OSError:
            return None
        for name, p in self._index(group).items():
            try:
                if p.resolve() == want:
                    return name
            except OSError:
                continue
        return None

    def list(self, group: str) -> list[str]:
        """Every loadable patch of the group by name, case folded — the PRESETS
        page's list, the strip's arrows, the pad's walk."""
        return listed(self._index(group))

    def _taken(self, group: str) -> set[str]:
        """The slugs a new file of the group may not take: every file stem
        in the folder and every listed name — on a filesystem that folds
        case `Trip-2.json` is the file a save of "TRIP 2" would write over
        (`save_new`, `rename`). For the loadable patches each is folded with its
        folder (`_fold`: ``party/trip-2``), so a name is taken only in its
        own folder."""
        if group != LOADABLE:
            return ({slug(s) for s in self._files(group)}
                    | {slug(n) for n in self.list(group)})
        out = {self._fold(group, s) for s in self._files(group)}
        out |= {self._fold(group, n) for n in self.list(group)}
        out.discard(None)
        return out  # type: ignore[return-value]

    def still_named(self, name: str, path: Path | None = None) -> list[str]:
        """What in the open show still names the loadable patch `name` (or, given,
        the file at `path`): its slots (``F6``, ``slot 12``) and its
        ``startup``."""
        pr, key = self.install, self._fold(LOADABLE, name)
        snap = self._lookup(LOADABLE)                   # one look for every slot
        # (the name asked about is not followed to another folder: a bare
        # ``C`` is a top-level patch, never ``party/deep/C``)
        target = path or self._resolve(LOADABLE, name, snap, loose=True, elsewhere=False)

        def names(n: str | None) -> bool:
            return bool(n) and (n == name or (key is not None and self._fold(LOADABLE, n) == key)
                                or (target is not None
                                    and self._resolve(LOADABLE, n, snap, loose=True) == target))
        out = [slot_key(k) for k, n in enumerate(pr.bank) if names(n)]
        if names(pr.startup):
            out.append("the startup patch")
        return out

    def read(self, group: str, name: str) -> dict:
        path = self.path_of(group, name, loose=True)
        if path is None:
            raise LibraryError(f"{group_word(group)}: no patch {name!r}")
        doc = copy.deepcopy(self._doc(path))
        kind = self._kinds.get(group)
        if kind is not None:                       # its own format: checked, not lifted
            if group == LOADABLE:
                refused = schemawords.refusal(doc, where=path.name)
                if refused:
                    raise LibraryError(refused)
                return doc
            schema = str(doc.get("schema") or "")
            k, _, v = schema.rpartition("/")
            if k == kind.schema and v.isdigit() and int(v) > max(kind.versions):
                raise LibraryError(NEWER_WORDS.format(file=path.name, schema=schema))
            if k == kind.schema and v.isdigit() and int(v) < min(kind.versions):
                raise LibraryError(schemawords.old_words(
                    path.name, schema, f"{kind.schema}/{max(kind.versions)}"))
            if k != kind.schema or not v.isdigit() or int(v) not in kind.versions:
                raise LibraryError(f"{path.name}: schema {schema!r} is not a {kind.schema}")
            return doc
        # a patch of one param group (a module preset from before is refused
        # by `forward_group`, naming the tool). Anything else in a
        # group's folder — a whole loadable patch, a canvas patch, another group's —
        # is refused, the mismatch named
        if not isinstance(doc, dict):
            raise LibraryError(f"{path.name}: not a JSON object")
        if doc.get("schema") == f"{patchdoc.MODULE_KIND}/{patchdoc.MODULE_VERSION}":
            forward_group(doc, path.name)
        if patchdoc.GROUP_KEY not in doc:
            what = ("a whole loadable patch" if patchdoc.reading_of(doc) == patchdoc.LOADABLE_READING
                    else "a canvas patch" if str(doc.get("schema", "")).startswith(
                        f"{patchdoc.KIND}/") else f"schema {doc.get('schema')!r}")
            raise LibraryError(NOT_GROUP_WORDS.format(file=path.name, what=what,
                                                      group=group_word(group)))
        doc = forward_group(doc, path.name)
        refused = patchdoc.check(doc)
        if refused:
            raise LibraryError(f"{path.name}: " + "; ".join(refused))
        if doc[patchdoc.GROUP_KEY] != group:
            raise LibraryError(NOT_GROUP_WORDS.format(
                file=path.name,
                what=f"a patch of the {group_word(doc[patchdoc.GROUP_KEY])} group",
                group=group_word(group)))
        return doc

    # ---- patches ----

    def read_patch(self, name: str) -> dict:
        """The patch `name`: its file under ``<root>/patches/``, checked —
        the schema (`read`, `patches.forward`: an older patch is refused, the
        tool's to lift) and the shape (`patches.check`).
        A patch that is not there, that check refuses, or that is one
        group's (spawned from that group's strip), raises LibraryError with
        the reasons in words."""
        doc = forward_group(self.read(PATCHES, name), name)
        if patchdoc.names_group(doc):
            raise LibraryError(GROUP_PATCH_WORDS.format(
                name=name, group=group_word(doc[patchdoc.GROUP_KEY])))
        refused = patchdoc.check(doc)      # (an empty `group`: one line, review fix 6)
        if refused:
            path = self.path_of(PATCHES, name)
            raise LibraryError(f"{path.name if path else name}: " + "; ".join(refused))
        return doc

    def save_patch(self, doc: dict) -> Path:
        """Write patch `doc` as ``<home>/patches/<slug of its name>.json``
        — atomically (`_write_text`), a different text already there copied
        to the trash first, as `save_as` does — and nothing else: no loadable patch,
        show or binding is touched. A document `patches.check` refuses is
        not written (LibraryError)."""
        self.writable()
        refused = patchdoc.check(doc)
        name = str(doc.get("name") or "").strip() if isinstance(doc, dict) else ""
        if not name:
            refused = ["a patch needs a name", *refused]
        if refused:
            raise LibraryError("patch not saved: " + "; ".join(refused))
        return self._write_kind(PATCHES, name, doc)

    def save_playlist(self, doc: dict, key: str | None = None) -> Path:
        """Write playlist `doc`, as `save_as` does: over the file `key` (else its name)
        resolves to, so a save never leaves a second file of one name, else a new
        ``<home>/playlists/<slug>.json``. `playlist.Playlist.to_doc` is what makes one, and
        a nameless one is refused."""
        self.writable()
        name = str(doc.get("name") or "").strip()
        if not name:
            raise LibraryError("playlist not saved: a playlist needs a name")
        return self._write_kind(PLAYLISTS, name, doc, self.path_of(PLAYLISTS, key or name))

    def _write_kind(self, group: str, name: str, doc: dict, path: Path | None = None) -> Path:
        """`doc` at `path`, by default ``<home>/<group>/<slug of name>.json``: atomically, a
        different text already there copied to the trash first."""
        path = path if path is not None else self.home / group / f"{slug(name)}.json"
        text = _json_text(doc)
        if path.is_file():
            try:
                old = path.read_text()
            except (OSError, ValueError):
                old = None                               # unreadable as text: keep it anyway
            if old != text and self._to_trash(path) is None:
                self.say(warning=f"{group}/{path.name}: overwritten — the old file could "
                                 "not be kept in the trash")
        _write_text(path, text)
        self._sync(path)
        self.say(f"{group}: saved {name}")
        return path

    # ---- defaults & values ----

    def default_name(self, group: str) -> str | None:
        if group in NO_PRESETS:
            return None
        name = DEFAULT_NAME
        return name if self.path_of(group, name) is not None else None

    def defaults(self, group: str) -> dict[str, Any]:
        """What reset(group) produces: the default loadable patch (its layout's
        values, then its own) over the fresh values.
        Cached until a file in the tree moves (_sync, poll) or attach()."""
        if group in self._kinds:                   # no values of its own to fall back on
            return {}
        out = self._fresh_of(group)
        hit = self._defaults.get(group)
        if hit is not None and hit.keys() == out.keys():   # a layout can change the ids
            return dict(hit)
        name = self.default_name(group)
        if name is not None:
            try:
                doc = self.read(group, name)
            except LibraryError as e:
                self.error = f"library: {e}"
                return out                             # not cached: the file may be fixed
            try:
                # its layout's values for the ids the group has now: a
                # default of another band count reshapes nothing
                laid = self._laid(group, name, doc)
            except LibraryError as e:
                self.error = f"library: {e}"
                laid = None                            # its own values still count
            out.update((k, v) for k, v in (laid or {}).items() if k in out)
            out.update(_module_values(group, doc))
            if laid is None:
                return out                             # not cached: the file may be fixed
        self._defaults[group] = dict(out)
        return out

    def resolved(self, group: str, values: dict[str, Any]) -> dict[str, Any]:
        """A loadable patch's values over the group's defaults, ids this registry
        has — the one fill-in for a partial file, whichever road applies it."""
        out = self.defaults(group)
        out.update(values)
        return {k: v for k, v in out.items() if k in self.reg and in_group(self.reg[k], group)}

    def _landed(self, group: str, name: str | None, loaded: dict[str, Any] | None,
                reapply=None) -> None:
        """One place for what "the group's current preset" means: its name,
        the values it produced (what is_dirty compares against) and, for a
        loadable patch someone else applied, how to apply it again when its file
        changes on disk. The loadable patches' is their own (`_owner`)."""
        owner = self._owner(group)
        if owner is not None:
            owner.landing = (name, loaded, reapply)
            return
        labels = self._labels(group)
        if labels is not None:
            labels[group] = (name, loaded, reapply)
            return
        self._current[group] = name
        if loaded is None:
            self._loaded.pop(group, None)
        else:
            self._loaded[group] = loaded
        if reapply is None:
            self._adopted.pop(group, None)
        else:
            self._adopted[group] = reapply

    def label(self, group: str, name: str | None) -> None:
        """Record `name` as the group's current module preset, the group's
        state as it now stands being what "clean" means — a loadable patch's
        module label: the strip shows the name and a clean
        dot, and nothing is loaded. None: no module preset, but the state
        as it stands is still what "clean" means — a loadable patch that names no
        module for the group landed it, and the section's dot compares against
        that, not fresh defaults."""
        loaded = self.reg.snapshot(group) if self.reg is not None else None
        self._landed(group, name, loaded)

    def landed(self, group: str) -> tuple:
        """The group's landed state, opaque, for an undo to hand back."""
        owner = self._owner(group)
        if owner is not None:
            return tuple(owner.landing)
        labels = self._labels(group)
        if labels is not None:
            return labels.get(group, (None, None, None))
        return (self._current.get(group), self._loaded.get(group), self._adopted.get(group))

    def _owner(self, group: str):
        """Who keeps `group`'s landing when it is not the library:
        the loadable patches kind's `LoadedPatch` — its `landing`, (current, what
        its load produced, how to re-apply) — so a deck's dirty dot is its
        own; None for every other group."""
        pre = self.loaded_patch
        if group == LOADABLE and pre is not None and hasattr(type(pre), "landing"):
            return pre
        return None

    def _labels(self, group: str) -> dict | None:
        """Where a patch group's landing is kept: on the deck's loadable patches
        (`LoadedPatch.labels`), since what a section's dot compares
        against is that deck's. None: a shared meta group, or no loadable patches yet,
        kept here, the one strip the meta controller has."""
        if group not in PATCH_GROUPS:
            return None
        return getattr(self.loaded_patch, "labels", None)

    def landed_groups(self) -> set[str]:
        """Every group with a landing: the library's and the loadable patches'."""
        out = {*self._current, *self._loaded, *self._adopted}
        if self._owner(LOADABLE) is not None:
            out.add(LOADABLE)
        out.update(getattr(self.loaded_patch, "labels", ()))
        return out

    def reland(self, group: str, mark: tuple) -> None:
        """Put back what landed() returned — an undo's."""
        self._landed(group, *mark)

    def restore(self, values: dict[str, Any]) -> list[str]:
        """restore() in registry order, whatever order the file had. A value
        whose param a value landed before it made — an analyzer device's
        band, built when its layout landed — lands on a second pass. A value
        of an analyzer not listed yet is held until it is
        (`MetaRegistry.hold`); returns the ids neither landed nor held."""
        reg = self._need_reg()
        ordered = {p.id: values[p.id] for p in reg if p.id in values}
        reg.restore(ordered)
        later = {p.id: values[p.id] for p in reg if p.id in values and p.id not in ordered}
        if later:
            reg.restore(later)
        missing = [k for k in values if k not in reg]
        hold = getattr(_meta_of(reg), "hold", None)
        return hold({k: values[k] for k in missing}) if hold is not None else missing

    def _need_reg(self) -> Registry:
        if self.reg is None:
            raise LibraryError("library not attached to a registry")
        return self.reg

    def report(self, missing: list[str], where: str) -> None:
        """Say the ids a file named that nothing has, but for the retired
        ones (`schema.RETIRED_IDS`), which go quietly."""
        missing = [k for k in missing if k not in schemawords.RETIRED_IDS]
        if missing:
            shown = ", ".join(missing[:4]) + ("…" if len(missing) > 4 else "")
            self.say(warning=f"{where}: {len(missing)} unknown id(s): {shown}")
            print(f"library: {self.warning}", file=sys.stderr)

    # ---- presets: the surface the strip draws ----

    def current(self, group: str) -> str | None:
        owner = self._owner(group)
        if owner is not None:
            return owner.landing[0]
        return self.landed(group)[0]

    def load(self, group: str, name: str) -> list[str]:
        """Apply a loadable patch; returns the ids it names that this registry lacks."""
        if group not in self._kinds:
            self._need_reg()
        doc = self.read(group, name)
        missing = self._apply_doc(group, name, doc, path=self.path_of(group, name, loose=True))
        if group == LOADABLE:
            self.note_recent(self.current(group))
        return missing

    def _apply_doc(self, group: str, name: str, doc: dict, *, path: Path | None = None,
                   quiet: bool = False) -> list[str]:
        """One road in for a loadable patch document, wherever it came from — the
        strip, the project's module list, a file edited on disk: a kind's
        loader, or the layout hook first and then the values over the
        group's defaults. `quiet` (a project load) leaves `status` alone."""
        kind = self._kinds.get(group)
        if kind is not None:
            try:
                missing = list(kind.load(doc, path) or [])
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
                raise LibraryError(f"{group_word(group)}/{name}: {e}") from e
            if path is not None:
                self._sync(path)                       # a migrated user file, rewritten once
            # its listed name: the file's own, under its folder —
            # or, for a conflict copy listed under its stem, the name it was
            # loaded by, so the list's ◀ ▶ step on from it
            shown = (self._prefix(group, path) + self._shown(group, str(doc["name"]))
                     if path is not None and doc.get("name") else None)
            if shown is None or (shown != name and self.path_of(group, shown) != path):
                shown = name if path is not None else (doc.get("name") or name)
            self._landed(group, shown, kind.signature())
        else:
            # a module preset load, step or file-watch re-apply: one undo
            # step, the layout it may rebuild included (undo.py)
            laid = self._laid(group, name, doc)        # refused before anything lands
            self._push(group, f"{group_word(group)}: {doc.get('name') or name}")
            hook = self._layout_hooks.get(group)
            if hook is not None and doc.get("layout") is not None:
                hook(doc["layout"])                    # rebuild params first
                self._fresh_of(group)                  # …and their build values are "fresh"
            # a patch of one group replaces that group's values —
            # what `patches.spawn` of it says (`Landing.replaces`; nothing can
            # collide, so no sheet). Landed here directly: the
            # spawn would only hand its values back, at a full read's cost.
            # The values its layout set are its own, never the group default's
            values = {**laid, **_module_values(group, doc)}
            missing = [k for k in values if k not in self.reg]
            resolved = self.resolved(group, values)
            self.restore(resolved)
            # (getattr: a Library from before a hot reload has no apply hooks)
            apply = getattr(self, "_apply_hooks", {}).get(group)
            if apply is not None:
                apply(name, doc)
                # a hook that lands a graph declares params (an
                # fx module's effects exist once its run names them): their
                # values land now, and are no longer missing
                late = self.resolved(group, values)
                if late != resolved:
                    self.restore(late)
                    resolved = late
                missing = [k for k in values if k not in self.reg]
            self._landed(group, doc.get("name") or name, resolved)
        self.report(missing, f"{group_word(group)}/{name}")
        if not quiet:
            self.say(f"{group_word(group)}: {self.current(group)}")
        hook = self._load_hooks.get(group)
        if hook is not None:
            hook(self.current(group))
        return missing

    def land_unsaved(self, group: str, name: str, doc: dict) -> list[str]:
        """Apply `doc` as the group's current loadable patch `name` that no file
        holds (`LoadedPatch.new`): the one road in (`_apply_doc`,
        no path), then nothing to be clean against — dirty until it is saved,
        the Install's own rule for a show never saved. Returns the unknown
        ids."""
        missing = self._apply_doc(group, name, doc)
        self._landed(group, name, ())
        return missing

    def neighbour(self, group: str, cur: str | None, n: int) -> str | None:
        """The name `n` steps from `cur` in the group's list (read from disk now),
        wrapping at both ends; from a name not in it, the first (n > 0) or the last.
        None when the list is empty. It loads nothing: `_step` walks from this
        library's own loaded name, and the fade walks from another deck's
        (`Install.fade_to`)."""
        names = self.list(group)
        if not names:
            return None
        k = (names.index(cur) + n) % len(names) if cur in names else (0 if n > 0 else -1)
        return names[k]

    def _step(self, group: str, n: int) -> str | None:
        name = self.neighbour(group, self.current(group), n)
        if name is None:
            return None
        self.load(group, name)
        return name

    def next(self, group: str) -> str | None:
        return self._step(group, 1)

    def prev(self, group: str) -> str | None:
        return self._step(group, -1)

    def save_as(self, group: str, name: str, *, extra: dict | None = None) -> Path:
        """Write the group's bases as a loadable patch and make it current — over
        the file the name already resolves to (`path_of`: the one the list
        found it by, whatever its stem: a save never
        leaves a second file of the same name beside the first), else a new
        ``<slug>.json``. A file already there whose text differs is copied
        to the trash first (`to_trash`); a save that changes nothing trashes
        nothing, and a copy that fails does not stop the save — `warning`
        says the old file was not kept."""
        self.writable()
        doc = self.document(group, name, extra=extra)
        path = self.path_of(group, name)
        renamed = None
        if group == LOADABLE:
            # a folder-qualified name is written in its
            # folder (made if need be); the file holds the leaf, and the
            # name is spelled as the list will spell it — the folder as it is
            # on disk (`Party/NEW` into an existing `party/`)
            folder, leaf = self.folder_of(group, name)
            if not leaf.strip():                        # "party/", "party/   "
                raise LibraryError("a patch needs a name")
            if path is not None:
                raw = self._name_of(path)
                if raw != harmless(raw):
                    renamed = raw                       # its own "/" goes (the ruling)
                folder = self._prefix(group, path)[:-1]  # as on disk
            else:
                key = path_slug(name)              # LibraryError on ../ or /abs
                folder = key.rpartition("/")[0]
                folder = self._folder_on_disk(folder) or folder
                leaf = leaf.strip()
                # in the folder the list reads (`group_dir`)
                path = (self.group_dir(self.home, group) / (f"{folder}/" if folder else "")
                        / f"{slug(leaf)}.json")
            doc["name"] = leaf
            name = f"{folder}/{leaf}" if folder else leaf
        elif path is None:
            path = self.group_dir(self.home, group) / f"{slug(name)}.json"
        kind = self._kinds.get(group)
        text = (kind.text(doc) if kind is not None and kind.text is not None
                else _json_text(doc))
        if path.is_file():
            try:
                old = path.read_text()
            except (OSError, ValueError):
                old = None                               # unreadable as text: keep it anyway
            if old != text and self._to_trash(path) is None:
                self.say(warning=f"{group}/{path.name}: overwritten — the old file could "
                                 "not be kept in the trash")
        _write_text(path, text)
        self._sync(path)
        self._landed(group, name, kind.signature() if kind is not None
                     else self.resolved(group, doc["values"]))
        # a file's own "/" written as " - " is said, once —
        # the next save finds the name it now holds
        self.say(f"{group_word(group)}: saved {name}"
                 + (f" (was {renamed})" if renamed else ""))
        hook = self._load_hooks.get(group)
        if kind is not None and hook is not None:   # a kind's current moved: say so
            hook(name)                               # (the bank's light, loadable.py)
        if group == LOADABLE:
            self.want_thumb(path)
            self.note_recent(self.current(group))
        return path

    def save_band(self, name: str, values: dict[str, Any], layout: dict) -> Path:
        """Write band preset `name` — a patch of the group `band`, an
        analyzer's strips (``band.<i>.<key>``) and layout, no analyzer named
        (`control.Control.save_preset`) — over the file the name resolves
        to, else a new ``<slug>.json``; a file whose text differs is copied
        to the trash first, as `save_as` does."""
        self.writable()
        group = "band"
        if not name.strip():
            raise LibraryError("a patch needs a name")
        doc = patchdoc.group_doc(group, name.strip(), values, extra={"layout": layout})
        path = (self.path_of(group, name)
                or self.group_dir(self.home, group) / f"{slug(name)}.json")
        text = _json_text(doc)
        if path.is_file():
            try:
                old = path.read_text()
            except (OSError, ValueError):
                old = None
            if old != text and self._to_trash(path) is None:
                self.say(warning=f"{group}/{path.name}: overwritten — the old file could "
                                 "not be kept in the trash")
        _write_text(path, text)
        self._sync(path)
        self.say(f"{group_word(group)}: saved {name.strip()}")
        return path

    def document(self, group: str, name: str, *, extra: dict | None = None) -> dict:
        """The group's bases as a loadable patch document — with whatever the
        group's `extra` hook adds beside the values (the analyzer's layout),
        unless the caller brought its own. Every band document the library
        writes is built here: a file, or a project's inline module copy. A
        document kind's is its own hook's. A group's document is a
        patch of one param group (`patches.group_doc`, the current patch schema)."""
        kind = self._kinds.get(group)
        if kind is not None:
            return kind.document(name)
        reg = self._need_reg()
        if extra is None and group in self._extra_hooks:
            extra = self._extra_hooks[group]()
        beside = dict(extra or {})
        return patchdoc.group_doc(group, name, reg.snapshot(group), extra=beside)

    def overwrite(self, group: str, *, extra: dict | None = None) -> Path | None:
        """Save over the current loadable patch (its old text kept in the trash)."""
        cur = self.current(group)
        return None if cur is None else self.save_as(group, cur, extra=extra)

    def delete(self, group: str, name: str) -> bool:
        """Remove a loadable patch. The file is copied to the trash first
        (`to_trash`), and a copy that fails **refuses the delete**
        (`LibraryError`): a full disk cannot make a delete unrecoverable.
        A loadable patch's thumbnail goes to the trash beside the copy
        (`_move_thumb`). False when there is no such loadable patch."""
        self.writable()
        path = self.path_of(group, name)
        if path is None:
            return False
        # its listed name (what a restore matches the
        # warning by) and, while the file is there to resolve to, what in
        # the open show still names it — not cleared for the owner, so a
        # restore to the old name makes them work again
        shown = (name if self._index(group).get(name) == path
                 else self._prefix(group, path) + self._leaf(group, path))
        still = self.still_named(shown, path) if group == LOADABLE else []
        kept = self._to_trash(path)
        if kept is None:
            raise LibraryError(f"{path.name}: not deleted — it could not be kept in the "
                               f"trash ({self._trash_dir()})")
        try:
            path.unlink()
        except OSError as e:
            raise LibraryError(f"{path.name}: {e}") from e
        if group == LOADABLE:
            self._move_thumb(thumb_path(path), thumb_path(kept))
        self._sync(path)
        if self.current(group) in (name, shown) and self.path_of(group, shown) is None:
            self._landed(group, None, None)
        if group == LOADABLE:
            if still:
                self.say(warning=f"{shown} is in the trash — {_and(still)} still "
                                 f"name{'s' if len(still) == 1 else ''} it; restore it from "
                                 "the trash, or clear the slot")
            else:
                self.say(f"{shown} is in the trash — the PATCHES section's trash can restore it")
        return True

    def rename(self, group: str, old: str, new: str) -> Path:
        """Rename a loadable patch: the file, the name inside it, and
        every show in the home that names it. Raises LibraryError and
        changes nothing when `old` is not a loadable patch of the loadable patches' group
        (or a patch), `new` is empty or taken, or the old file cannot be
        kept in the trash. No undo step: the nets are the old file in
        ``trash/loadable/``, each rewritten install in ``trash/installs/``, and
        renaming it back.

        In order, so that a stop at any point loses nothing:

        1. refuse — an empty name, a name whose slug is taken (`_taken`: a
           file stem in the folder or a listed name, less this loadable patch's
           own). A new name with the old file's slug (case or spacing)
           keeps the file's stem: the file is rewritten in place, its old
           text kept in the trash first;
        2. the new file ``loadable/<slug(new)>.json`` is written, created
           exclusively — the old document with only ``name`` changed, in the
           kind's own text. *Stopped here: two files, one look; nothing lost*;
        3. the old file is copied to the trash (`to_trash`) — a copy that
           fails removes the new file and raises — and then removed.
           *Stopped after the copy: both files and the copy. After the
           removal: the new file and the copy; the shows still name the old
           name (a slot says "no preset", the trash holds it)*;
        4. both paths are synced (our own writes: the watcher sees no
           edit); the loaded patch keeps its clean reference under the new
           name, so an unsaved edit stays one, and the load hook is told;
        5. every ``hyperspace.project/2`` show in ``<home>/projects`` whose
           bank or startup names the old loadable patch is copied to the trash,
           then written with the new name — the open show through its
           `Install` (its dot and the bank's light stay right). A show whose
           copy or write fails is left as it is; a schema-1 show is left
           alone; both are named in the warning. *Stopped mid-way: the
           shows done name the new name and their old files are in the
           trash; the rest name the old one*;
        6. `Install.follow()`; the status says how many shows changed.

        A loadable patch's thumbnail takes the new stem with it, after step 3
        (`_move_thumb`)."""
        self.writable()
        # a patch renames the same way, less step 5 (no show
        # names a patch; a group's provenance slug is the loadable patch's to keep)
        if group not in RENAMABLE:
            raise LibraryError(f"{group_word(group)}: only a loadable patch can be renamed (or a patch)")
        snap = self._lookup(group)                 # one look for the whole rename
        idx, files = snap[0], snap[1]
        path = self._resolve(group, old, snap, loose=False)
        if path is None:
            raise LibraryError(f"no patch {old!r}")
        new = (new or "").strip()
        # a rename keeps the folder — `new` is the leaf
        # (the folder may be spelled in front of it, as the list spells it);
        # moving a loadable patch between folders is `move` (stage 2)
        pre = self._prefix(group, path)
        leaf = new[len(pre):].strip() if pre and new.startswith(pre) else new
        if group == LOADABLE and "/" in leaf:
            raise LibraryError(f"{new}: a rename keeps the folder — a name has no '/' "
                               "(the row's right-click: move to ▸)")
        if not leaf:
            raise LibraryError("a patch needs a name")
        new = pre + leaf
        stem = path.name[:-5]
        if new == old:
            return path
        doc = _read_json(path)
        # (`snap`, taken above, is the library as it was before: steps 4–6,
        # `_follow_many`, read what named the file from it)
        in_place = slug(leaf) == stem
        # `_taken` less this loadable patch's own stem and name — in its own folder
        taken = ({self._fold(group, s) for s, p in files.items() if p != path}
                 | {self._fold(group, n) for n, p in idx.items() if p != path})
        if self._fold(group, new) in taken:
            raise LibraryError(f"{leaf}: that name is taken — pick another")
        kind = self._kinds.get(group)
        doc["name"] = leaf
        text = (kind.text(doc) if kind is not None and kind.text is not None
                else _json_text(doc))
        dst = path if in_place else path.parent / f"{slug(leaf)}.json"
        if in_place:
            # 2–3 in one: keep the old text, then write over it
            if self._to_trash(path) is None:
                raise LibraryError(f"{path.name}: not renamed — it could not be kept in the "
                                   f"trash ({self._trash_dir()})")
            _write_text(path, text)
        else:
            try:
                with open(dst, "x") as f:                  # 2. never over a file
                    f.write(text)
            except FileExistsError as e:
                raise LibraryError(f"{new}: that name is taken — pick another") from e
            except OSError as e:
                dst.unlink(missing_ok=True)
                raise LibraryError(f"{dst.name}: {e}") from e
            if self._to_trash(path) is None:          # 3.
                dst.unlink(missing_ok=True)
                raise LibraryError(f"{path.name}: not renamed — it could not be kept in the "
                                   f"trash ({self._trash_dir()})")
            try:
                path.unlink()
            except OSError as e:
                dst.unlink(missing_ok=True)
                raise LibraryError(f"{path.name}: not renamed ({e})") from e
            if group == LOADABLE:
                self._move_thumb(thumb_path(path), thumb_path(dst))
        self._sync(path, dst)                              # 4.
        self._follow_many({path: new}, snap, "renamed", f"{old} → {new}",  # 4–6.
                          group=group)
        return dst

    def _repoint_by(self, to) -> tuple[int, list[str]]:
        """Step 5 of `rename` (and of a move, a folder's rename —
        many loadable patches at once): `to(n)` is the name a slot or the
        startup naming `n` takes now, None to leave it. Every user show with
        a hit is copied to the trash once, then written; the open show
        through its `Install` (its dot and the bank's light stay right).
        Returns (shows written, shows left as they were with why)."""

        def hit(n) -> bool:
            return isinstance(n, str) and bool(n) and to(n) is not None

        def moved(n):
            return to(n) if hit(n) else n

        pr, done, left = self.install, 0, []
        for show in installs(self.home):
            label = install_stem(show.name)
            if pr.path is not None and show == pr.path:
                if not (any(hit(n) for n in pr.bank) or hit(pr.startup)):
                    continue
                if self._to_trash(show) is None:
                    left.append(f"{label} (it could not be kept in the trash)")
                    continue
                was = (list(pr.bank), pr.startup)
                pr.bank = [moved(n) for n in pr.bank]
                pr.startup = moved(pr.startup)
                try:
                    pr.write()
                except (LibraryError, OSError) as e:
                    pr.bank, pr.startup = was
                    left.append(f"{label} ({e})")
                    continue
                done += 1
                continue
            try:
                doc = _read_json(show)
            except LibraryError as e:
                left.append(f"{label} (would not read: {e})")
                continue
            bank = doc.get("bank") if isinstance(doc.get("bank"), list) else []
            if not (any(hit(n) for n in bank) or hit(doc.get("startup"))):
                continue
            if doc.get("schema") != INSTALL_SCHEMA:
                left.append(f"{label} (a {doc.get('schema')} show: the migration owns it)")
                continue
            if self._to_trash(show) is None:
                left.append(f"{label} (it could not be kept in the trash)")
                continue
            doc["bank"] = [moved(n) for n in bank]
            if hit(doc.get("startup")):
                doc["startup"] = moved(doc.get("startup"))
            try:
                _write_json(show, doc)
            except LibraryError as e:
                left.append(f"{label} ({e})")
                continue
            self._sync(show)
            done += 1
        # the open show with no file yet (a new show): its bank in memory
        if pr.path is None and (any(hit(n) for n in pr.bank) or hit(pr.startup)):
            pr.bank = [moved(n) for n in pr.bank]
            pr.startup = moved(pr.startup)
        return done, left

    # ---- folders: move, make, rename, remove ----

    def folders(self) -> list[str]:
        """Every folder under ``loadable/``, every folder down, spelled as on
        disk (``party``, ``party/deep``) — empty ones too, less hidden
        ones; sorted case folded."""
        out: set[str] = set()
        for root in self._roots():
            d = root / LOADABLE
            if d.is_dir():
                out.update(self._tree(d)[1])
        return sorted(out, key=str.lower)

    def _owned(self, path: Path, snap: tuple, group: str = LOADABLE) -> set[str]:
        """What names the file `path`, folded: its listed names and its file
        key (and, at the top, its raw stem)."""
        idx, files = snap[0], snap[1]
        mine = {self._fold(group, n) for n, p in idx.items() if p == path}
        mine |= {self._fold(group, s) for s, p in files.items() if p == path}
        if not self._prefix(group, path):
            mine.add(path.name[:-5])
        mine -= {None, ""}
        return mine  # type: ignore[return-value]

    def _shown_name(self, path: Path, snap: tuple) -> str:
        """The name the list gave the file at `path` in `snap`."""
        for n, p in snap[0].items():
            if p == path:
                return n
        return self._prefix(LOADABLE, path) + self._leaf(LOADABLE, path)

    def _follow_many(self, moves: dict[Path, str], snap: tuple, verb: str, what: str,
                     *, group: str = LOADABLE) -> tuple[int, list[str]]:
        """After files were renamed or moved (`moves`: each old path → the
        name it is listed by now; `snap` the library as it was before) —
        `rename`'s steps 4–6, and a move's and a folder rename's: the loaded
        loadable patch's name follows (its clean reference kept, the load hook
        told); then, for the loadable patches, every show's slots and startup
        (`_repoint_by`: a slot naming a file by any spelling that found it
        before — its name, its file key, a loose read) and
        `Install.follow()`. The status says how many shows (a patch: none
        names one)."""
        byfold: dict[str, str] = {}
        for p, now in moves.items():
            for k in self._owned(p, snap, group):
                byfold[k] = now
        listed = {n: moves[p] for n, p in snap[0].items() if p in moves}

        def to(n) -> str | None:
            if not isinstance(n, str) or not n:
                return None
            if n in listed:
                return listed[n]
            k = self._fold(group, n)
            if k is not None and k in byfold:
                return byfold[k]
            target = self._resolve(group, n, snap, loose=True)
            return moves.get(target) if target is not None else None

        cur = self.current(group)          # (the loadable patches' own)
        now = to(cur) if cur is not None else None
        if now is not None and now != cur:
            self._landed(group, now, self.landed(group)[1])
            hook = self._load_hooks.get(group)
            if hook is not None:
                hook(now)
        if group != LOADABLE:
            self.say(f"{verb} {what}")
            return 0, []
        done, left = self._repoint_by(to)
        held = self.recent_held()
        self.keep_recent([to(n) or n for n in held])
        self.install.follow()
        self.say(f"{verb} {what} ({done} install{'' if done == 1 else 's'} updated)")
        if left:
            self.say(warning=f"{verb} {what}; not updated: {', '.join(left)}")
        return done, left

    @staticmethod
    def _folder_name(name: str) -> str:
        """One segment of a folder's name, as typed, stripped; LibraryError
        for an empty one, one with a ``/``, a hidden one (``.cache``), one
        ending ``.json`` (it would read as a loadable patch's file) or one with a
        control character (a pasted NUL)."""
        name = (name or "").strip()
        if not name:
            raise LibraryError("a folder needs a name")
        if any(ord(c) < 32 or ord(c) == 127 for c in name):
            raise LibraryError("a folder's name may not hold a control character")
        if name.lower().endswith(".json"):
            raise LibraryError(f"{name}: a folder's name may not end in '.json' "
                               "(it would read as a patch)")
        if "/" in name:
            raise LibraryError(f"{name}: a folder's name has no '/' — make it inside "
                               "the folder it belongs in")
        if name.startswith("."):
            raise LibraryError(f"{name}: a folder's name may not start with '.' "
                               "(the list skips hidden folders)")
        return name

    def _existing_folder(self, folder: str) -> str:
        """`folder` spelled as it is on disk; ``""`` for the top;
        LibraryError for a folder that is not there."""
        folder = (folder or "").strip().strip("/")
        on_disk = self._folder_on_disk(folder)
        if on_disk is None:
            raise LibraryError(f"no folder {folder!r} under loadable/")
        return on_disk

    def move(self, name: str, folder: str) -> Path:
        """Move the loadable patch `name` into `folder` (``""``: the top; else a
        folder on disk). The file moves whole, its bytes
        as they were (`_move_file`), its stem and inner ``name`` kept, so it
        is listed as ``<folder>/<leaf>``, and its thumbnail with it
        (`_move_thumb`). Then, as a rename does
        (`_follow_many`): the loaded patch's name follows if it is the one
        moved, and every show in the home that names it — the open show's
        bank and startup too, written as a rename writes it — names it by
        the new name, each show copied to the trash first. No undo step
        (a rename has none): moving it back is the net. Refused, nothing
        moved, for no such loadable patch, no such folder, or a folder that already
        has a loadable patch of that name or that file. Returns the new path."""
        self.writable()
        snap = self._lookup(LOADABLE)
        path = self._resolve(LOADABLE, name, snap, loose=False)
        if path is None:
            raise LibraryError(f"no patch {name!r}")
        folder = self._existing_folder(folder)
        if fold_folder(self._prefix(LOADABLE, path)[:-1]) == fold_folder(folder):
            return path
        leaf = self._leaf(LOADABLE, path)
        new = f"{folder}/{leaf}" if folder else leaf
        base = self.home / LOADABLE
        dst = (base / folder if folder else base) / path.name
        idx, files = snap[0], snap[1]
        taken = ({self._fold(LOADABLE, s) for s, p in files.items() if p != path}
                 | {self._fold(LOADABLE, n) for n, p in idx.items() if p != path})
        if self._fold(LOADABLE, new) in taken or dst.exists():
            raise LibraryError(f"{leaf}: {folder or 'the top level'} already has a patch "
                               "by that name — rename one first")
        _move_file(path, dst)
        self._move_thumb(thumb_path(path), thumb_path(dst))
        self._sync(path, dst)
        self._follow_many({path: new}, snap, "moved",
                          f"{self._shown_name(path, snap)} → {new}")
        return dst

    def make_folder(self, parent: str, name: str) -> str:
        """Make the folder `name` inside `parent` (``""``: the top) under
        ``loadable/`` and return it (``party/deep``). Refused when `parent`
        is not on disk, `name` is empty, holds a ``/`` or is hidden, or a
        folder of that name (case folded) is there already."""
        self.writable()
        parent = self._existing_folder(parent)
        name = self._folder_name(name)
        full = f"{parent}/{name}" if parent else name
        if self._folder_on_disk(full) is not None:
            raise LibraryError(f"{full}: that folder is already there")
        try:
            (self.home / LOADABLE / full).mkdir(parents=True, exist_ok=False)
        except FileExistsError as e:
            raise LibraryError(f"{full}: that name is taken (by a file)") from e
        except (OSError, ValueError) as e:
            raise LibraryError(f"{full}: {e}") from e
        self._sync()
        self.say(f"made the folder {full}")
        return full

    def rename_folder(self, folder: str, name: str) -> str:
        """Rename the folder `folder` (``party/deep``) to `name` in the same
        parent and return it. Every loadable patch inside, every folder down, keeps
        its file and its leaf — ``party/deep/C`` becomes ``party/deeper/C``
        — and the loaded patch and every show's slots follow, as a move
        does (`_follow_many`). One step on disk (the folder's own rename),
        never over another folder. Refused for no such folder, the top, or
        a name taken in the parent."""
        self.writable()
        if not (folder or "").strip().strip("/"):
            raise LibraryError("the top level is not a folder to rename")
        folder = self._existing_folder(folder)
        name = self._folder_name(name)
        parent = folder.rpartition("/")[0]
        full = f"{parent}/{name}" if parent else name
        if full == folder:
            return folder
        base = self.home / LOADABLE
        src, dst = base / folder, base / full
        # taken unless `dst` is this very folder (a change of
        # case on a disk that folds case) — asked of the disk, not of a fold:
        # on a case-sensitive volume `Party` beside `party` is another folder
        try:
            itself = dst.exists() and src.samefile(dst)
        except (OSError, ValueError):
            itself = False
        if os.path.lexists(dst) and not itself:
            raise LibraryError(f"{full}: that name is taken — pick another")
        if (not itself and fold_folder(full) != fold_folder(folder)
                and self._folder_on_disk(full) is not None):
            raise LibraryError(f"{full}: that name is taken — pick another")
        snap = self._lookup(LOADABLE)
        moves: dict[Path, str] = {}
        for p in snap[1].values():
            if not p.is_relative_to(src):
                continue
            sub = p.parent.relative_to(src).as_posix()
            pre = full if sub == "." else f"{full}/{sub}"
            moves[p] = f"{pre}/{self._leaf(LOADABLE, p)}"
        try:
            src.rename(dst)
        except (OSError, ValueError) as e:
            raise LibraryError(f"{folder}: not renamed ({e})") from e
        self._sync(*moves, *(dst / p.relative_to(src) for p in moves))
        self._follow_many(moves, snap, "renamed the folder", f"{folder} → {full}")
        return full

    HELD_SAID = 3       # entries `held` names before "and n more"

    def held(self, folder: str) -> list[str]:
        """What keeps the folder `folder` under ``loadable/`` from being
        removed: every entry in it but a Finder
        ``.DS_Store`` — loadable patches, folders, hidden files, anything — by name
        (a folder with a ``/``), the first HELD_SAID then ``n more``; [] for
        an empty folder, and for one that is not there."""
        folder = (folder or "").strip().strip("/")
        on_disk = self._folder_on_disk(folder) if folder else None
        if not on_disk:
            return []
        try:
            got = sorted((p.name + "/" if p.is_dir() else p.name)
                         for p in (self.home / LOADABLE / on_disk).iterdir()
                         if p.name != ".DS_Store")
        except OSError as e:
            return [f"(unreadable: {e})"]
        if len(got) > self.HELD_SAID:
            got = [*got[: self.HELD_SAID], f"{len(got) - self.HELD_SAID} more"]
        return got

    def remove_folder(self, folder: str) -> None:
        """Remove an empty folder under ``loadable/`` (a Finder
        ``.DS_Store`` goes with it). Refused when it holds anything else —
        a loadable patch, a folder, any file, hidden or not: a remove never deletes
        what the trash could not give back."""
        self.writable()
        if not (folder or "").strip().strip("/"):
            raise LibraryError("the top level is not a folder to remove")
        folder = self._existing_folder(folder)
        d = self.home / LOADABLE / folder
        held = self.held(folder)
        if held:
            raise LibraryError(f"{folder}: not empty — it holds {_and(held)}; move or "
                               "trash what is in it first")
        try:
            (d / ".DS_Store").unlink(missing_ok=True)
            d.rmdir()
        except OSError as e:
            raise LibraryError(f"{folder}: not removed ({e})") from e
        self._sync()
        self.say(f"removed the folder {folder}")

    # ---- thumbnails: the picture beside a loadable patch ----

    def thumb_of(self, name: str) -> Path | None:
        """Where loadable patch `name`'s thumbnail sits (`thumb_path`), whether
        or not one is there; None for no such patch."""
        path = self.path_of(LOADABLE, name)
        return None if path is None else thumb_path(path)

    def thumbs(self) -> dict[str, Path]:
        """Where every loadable patch's thumbnail sits (`thumb_path`), by the
        name the patch is listed by, whether or not one is there: the whole
        listing for one look at the folder, where `thumb_of` looks once a name."""
        return {name: thumb_path(path) for name, path in self._index(LOADABLE).items()}

    def want_thumb(self, path: Path) -> None:
        """Ask for a thumbnail of this view's deck's picture, for the loadable
        patch file `path`: every save of a loadable patch asks (`save_as`), and
        `retake`. The library makes no picture: the asks wait here, the newest
        `THUMB_WANTS` of them, for whoever draws the decks
        (`take_thumb_wants`). Never raises."""
        wants = self.__dict__.setdefault("_thumb_wants", {})
        wants.pop(path, None)
        wants[path] = getattr(self, "loaded_patch", None)
        while len(wants) > THUMB_WANTS:
            wants.pop(next(iter(wants)))

    def take_thumb_wants(self) -> list[tuple[Path, Any]]:
        """The thumbnails asked for since the last take, oldest first: each the
        patch's file and the `LoadedPatch` of the deck whose picture it is."""
        wants = self.__dict__.get("_thumb_wants")
        if not wants:
            return []
        out = list(wants.items())
        wants.clear()
        return out

    def retake(self) -> Path:
        """Ask for a new thumbnail of this view's deck's loaded patch, the file
        as it is: nothing is saved. Refused when the patch has no file. Returns
        the patch's file."""
        self.writable()
        cur = self.current(LOADABLE)
        path = (None if cur is None or self.unsaved(LOADABLE)
                else self.path_of(LOADABLE, cur))
        if path is None:
            raise LibraryError("no thumbnail taken: this patch has no file yet — save it first")
        self.want_thumb(path)
        self.say(f"{cur}: thumbnail retaken")
        return path

    # DEBT: thumbnail-not-trashed-on-overwrite
    def write_thumb(self, path: Path, png: bytes) -> bool:
        """Write `png` as the thumbnail of the loadable patch file `path`,
        atomically (a dot-named temp file beside it, then `os.replace`). Called
        off the frame thread and touches nothing of the library's state. False,
        nothing written, when the patch's file is no longer there (deleted,
        renamed or moved since the picture was taken), the library is missing,
        or the disk refuses; never raises."""
        dst = thumb_path(path)
        tmp = dst.parent / f".{dst.name}.{os.getpid()}-{next(_tmp_ids)}.tmp"
        try:
            self.writable()
            if not path.is_file():
                return False
            with open(tmp, "xb") as f:
                f.write(png)
            os.replace(tmp, dst)
        except (LibraryError, OSError) as e:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            print(f"library: {dst.name} not written ({e})", file=sys.stderr)
            return False
        return True

    @staticmethod
    def _move_thumb(src: Path, dst: Path) -> None:
        """A patch's thumbnail goes where its patch went: `src` moved to `dst`,
        never over a file. A thumbnail that is not there, a place already
        taken or a disk that refuses changes nothing and is not said: the
        patch's own move has been made, and a thumbnail left behind is a
        picture nothing lists."""
        try:
            if src != dst and src.is_file() and not os.path.lexists(dst):
                _move_file(src, dst)
        except (LibraryError, OSError):
            pass

    # ---- the trash: a view of it, restore, empty ----

    def _trash_dir(self) -> Path:
        """``<machine>/trash`` — this Mac's trash: what
        a save overwrote, a delete removed or a rename replaced, never in
        a synced library, so one Mac's deletes do not fill the other's."""
        return self._machine() / TRASH

    def _to_trash(self, path: Path) -> Path | None:
        """`to_trash` into this Mac's trash, under the folder `path` came
        from relative to the library (``loadable/party``), so a restore puts
        it back there."""
        try:
            origin = path.parent.relative_to(self.home).as_posix()
        except ValueError:
            origin = path.parent.name
        return to_trash(path, self._machine(), origin)

    def _trash_roots(self) -> list[tuple[Path, Path]]:
        """(root, root resolved) for this Mac's trash, resolved once; none when
        it does not resolve."""
        root = self._trash_dir()
        try:
            return [(root, root.resolve())]
        except OSError:
            return []

    @staticmethod
    def _under(path: Path, roots) -> tuple[Path, str, str] | None:
        """Where a trashed file lies among `roots` (`_trash_roots`) — its
        symlinks and any ``..`` resolved: (the trash root, its group, the
        folder under the group), or None when it lies in none at least one
        folder down."""
        try:
            real = path.resolve()
        except OSError:
            return None
        for root, resolved in roots:
            try:
                parts = real.parent.relative_to(resolved).parts
            except ValueError:
                continue
            if parts and not any(p.startswith(".") for p in parts):
                return root, parts[0], "/".join(parts[1:])
        return None

    def _trash_of(self, path: Path) -> tuple[Path, str, str] | None:
        """`_under` the trash: the guard on every file the trash's view
        restores or deletes."""
        return self._under(path, self._trash_roots())

    def trash(self) -> list[Trashed]:
        """Every file under this Mac's ``<machine>/trash/<group>/…`` (a
        loadable patch from a folder one folder down per folder), newest
        first — what "empty" removes, and nothing else: what you see is
        what goes. A loadable patch's thumbnail lies beside its copy and is
        no row: it is restored and emptied with it."""
        out = []
        roots = self._trash_roots()
        for root, _resolved in roots:
            if not root.is_dir():
                continue
            for group in sorted(root.iterdir()):
                if not group.is_dir() or group.name.startswith("."):
                    continue
                for path in _walk(group, "*"):
                    # only what `to_trash` writes: <stem>.<stamp>[-n]<suffix>, never a
                    # dotfile — a Finder `.DS_Store` is not the owner's, and a restore
                    # would make it a loadable patch
                    m = _TRASHED.fullmatch(path.name)
                    if (m is None or path.name.startswith(".")
                            or not (path.is_file() or path.is_symlink())):
                        continue
                    if m["suffix"] == THUMB_SUFFIX:     # a patch's thumbnail: no row of its own
                        continue
                    stem = m["stem"]
                    shown_group = group.name
                    name = stem
                    if path.is_file() and self._under(path, roots) is not None:
                        try:
                            name = self._shown(shown_group,
                                               str(_read_json(path).get("name") or stem))
                        except LibraryError:
                            pass
                    folder = path.parent.relative_to(group).as_posix()
                    folder = "" if folder == "." else folder
                    if folder and shown_group == LOADABLE:
                        name = f"{folder}/{name}"
                    out.append(Trashed(path, shown_group, name,
                                       _when(m["stamp"]) if m else "", folder))
        return sorted(out, key=lambda t: (_order(t.path), t.path.name), reverse=True)

    def restore_trash(self, item: Trashed) -> str:
        """Put a trashed file back as ``<home>/<group>/<stem><suffix>`` —
        never over a file: the target is created exclusively. When the stem
        is taken (a file of that stem in the group's folder), or for a
        loadable patch the name inside is taken by another listed one, it is
        restored under the next free name (`next_name`) with that name
        written inside, and the status says so. Only after the write
        succeeds is the trash copy removed. A restored show is listed, not
        opened; a restore loads nothing. A loadable patch's thumbnail comes
        back beside it, under the stem it now has. Returns the name it now has."""
        self.writable()
        path = item.path
        where = self._trash_of(path) if path.is_file() else None
        if where is None:
            raise LibraryError(f"{path.name}: not in the trash ({self._trash_dir()})")
        m = _TRASHED.fullmatch(path.name)
        if m is None or path.name.startswith("."):
            raise LibraryError(f"{path.name}: not restored — not a file the trash kept")
        # the group and the folder it came from are where it lies in the
        # trash (``trash/loadable/party/`` → ``loadable/party/``)
        _root, group, sub = where
        if sub and group == LOADABLE:
            # the folder as it is on disk now (APFS folds
            # case), so what is taken there is read from the right place
            sub = self._folder_on_disk(sub) or sub
        filename = f"{m['stem']}{m['suffix']}"
        show = group == INSTALLS
        stem = install_stem(filename) if show else filename.removesuffix(".json")
        suffix = ".json"
        # ``trash/patches/<group>/`` is a patch of one group — it
        # goes back among that group's (`group_dir`)
        if group == PATCHES and sub and "/" not in sub:
            group, sub = sub, ""
        # only the loadable patches have folders: a file a non-preset group
        # kept deeper goes back where that group lists it
        sub = sub if group == LOADABLE else ""
        folder = (self.home / INSTALLS if show else
                  self.group_dir(self.home, group) / sub if sub else
                  self.group_dir(self.home, group))
        pre = f"{sub}/" if sub and group == LOADABLE else ""
        data = path.read_bytes()
        try:
            doc = json.loads(data)
            doc = doc if isinstance(doc, dict) else None
        except ValueError:
            doc = None
        name = str((doc or {}).get("name") or stem)
        if show:
            stems = {install_stem(p.name) for root in self._roots()
                     for p in installs(root)}
            names = {slug(s) for s in stems}
        else:
            # what is taken in the folder it goes back to
            stems = {p.name[:-5] for p in self._files(group).values() if p.parent == folder}
            names = ({slug(n[len(pre):]) for n, p in self._index(group).items()
                      if p.parent == folder} if group == LOADABLE else set())
        taken = {slug(s) for s in stems} | names
        renamed = slug(stem) in {slug(s) for s in stems} or (
            group == LOADABLE and slug(name) in names)
        if renamed:
            if doc is None:
                raise LibraryError(f"{path.name}: not restored — {stem} is taken and the file "
                                   "would not read, so it cannot be renamed")
            new = next_name(name, taken)
            doc["name"] = new
            stem = slug(new)
            kind = self._kinds.get(group)
            text = (kind.text(doc) if kind is not None and kind.text is not None
                    else _json_text(doc))
            data = text.encode()
        dst = folder / f"{stem}{suffix}"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with open(dst, "xb") as f:                     # never over a file
                f.write(data)
        except FileExistsError as e:
            raise LibraryError(f"{dst.name}: not restored — a file is there") from e
        except OSError as e:
            dst.unlink(missing_ok=True)
            raise LibraryError(f"{dst.name}: not restored ({e})") from e
        self._sync(dst)
        if group == LOADABLE:
            self._move_thumb(thumb_path(path), thumb_path(dst))
        if group == LOADABLE and self.warning.startswith(f"{pre}{self._shown(group, name)} is in the trash"):
            self.warning = ""                              # what × said is no longer so
        now = pre + self._shown(group, str(doc["name"]) if renamed else name)
        what = f"install {now}" if show else now
        if renamed:
            self.say(f"restored as {what} — {pre}{name} is taken")
        else:
            self.say(f"restored {what}" + (" — it is in the install list" if show else ""))
        try:
            path.unlink()                                  # only after the write
        except OSError as e:
            self.say(warning=f"restored {now}; its copy stays in the trash ({e})")
        return now

    def empty_trash(self) -> int:
        """Delete every file `trash()` lists, and then the trash's folders
        left empty — the one delete in the app that keeps no copy (the
        panel asks twice). A path that does not resolve under ``<machine>/trash/`` (a
        symlink out, a ``..``) is refused and left, and said. Returns how
        many files went, less the thumbnails that went with their patches."""
        self.writable()
        gone, refused, roots = 0, [], self._trash_roots()
        for item in self.trash():
            path = item.path
            where = None if path.is_symlink() else self._under(path, roots)
            if where is None:
                refused.append(path.name)
                continue
            try:
                path.unlink()
                gone += 1
            except OSError as e:
                refused.append(f"{path.name} ({e})")
        root = self._trash_dir()
        if root.is_dir():
            # a thumbnail whose patch has gone from the trash goes too
            for png in _walk(root, f"*{THUMB_SUFFIX}"):
                if (_TRASHED.fullmatch(png.name) and not png.is_symlink()
                        and self._under(png, roots) is not None
                        and not png.with_suffix(".json").exists()):
                    try:
                        png.unlink()
                    except OSError:
                        pass
            # the folders left empty, deepest first (`os.walk` bottom-up
            # never goes through a link)
            for here, dirs, _files in os.walk(root, topdown=False, followlinks=False):
                for d in dirs:
                    folder = Path(here) / d
                    if not folder.is_symlink():
                        try:
                            folder.rmdir()                 # only when it is empty
                        except OSError:
                            pass
        if refused:
            self.say(warning=f"trash: emptied {gone}; left {', '.join(refused[:4])}"
                             + (f" (+{len(refused) - 4} more)" if len(refused) > 4 else "")
                             + " — not in the trash folder")
        else:
            self.say(f"trash: {gone} file{'' if gone == 1 else 's'} deleted for good")
        return gone

    def _push(self, group: str, label: str) -> None:
        """A load of one group's values: one step on the stack that watches them,
        the meta controller's for a shared meta group, else the deck's."""
        if group in SHARED_META_GROUPS:
            undo.push_meta(label, load=True)
        else:
            undo.push_on(self.reg, label, load=True)

    def is_dirty(self, group: str) -> bool:
        """Have the group's bases moved off the loaded (or default) loadable patch?
        For a document kind: has its signature moved since the last load or
        save (nothing loaded yet is never dirty). Floats compare within
        undo's tolerance (`undo.alike`): the last bits a
        performer leaves in a base it took light no dot."""
        owner = self._owner(group)
        if owner is not None:                # the loadable patches' own dot
            return owner.is_dirty()
        kind = self._kinds.get(group)
        ref = self.landed(group)[1]
        if kind is not None:
            return ref is not None and not undo.alike(kind.signature(), ref)
        reg = self._need_reg()
        if ref is None:
            ref = self.resolved(group, {})
        snap = reg.snapshot(group)
        return any(not undo.alike(snap.get(k), v) for k, v in ref.items())

    def unsaved(self, group: str) -> bool:
        """Was the group's loaded patch never opened from a file: `new`'s blank
        one or the launch's default (`LoadedPatch.unsaved`), or a name with no
        file behind it? Its save is then a save-as, so a look nobody opened
        from disk never writes over the file that happens to share its name (a
        library with a patch called `untitled` or `hypercube` keeps it). The
        flag is the landing's, carried by the undo marks (`Marks`), so undoing
        New hands back a patch with a file and its save writes that file.
        Only the loadable patches can be unsaved."""
        loaded = getattr(self, "loaded_patch", None) if group == LOADABLE else None
        if loaded is None:
            return False
        cur = self.current(group)
        return bool(getattr(loaded, "unsaved", False)) or (
            cur == UNTITLED_PATCH and self.path_of(group, cur) is None)

    def reset(self, group: str) -> str | None:
        """Back to the group's default loadable patch (or its fresh values)."""
        name = self.default_name(group)
        if name is not None:
            self.load(group, name)
            return name
        if group in self._kinds:
            return None
        self._need_reg()
        # (the other branch pushes in `load`)
        self._push(group, f"reset {group_word(group)}")
        self.restore(self.resolved(group, {}))
        self._landed(group, None, None)
        return None

    # ---- watching: an editor save shows up in the running app ----

    def _scan(self) -> dict[Path, float]:
        out: dict[Path, float] = {}
        for root in self._roots():
            if not root.is_dir():
                continue
            for d in root.iterdir():
                if d.is_dir() and not d.name.startswith("."):
                    # the loadable patches every folder down, as `_files` lists them
                    # (and the patches of one group, a folder down)
                    for f in (self._tree(d)[0] if d.name == LOADABLE else
                              [*d.glob("*.json"), *d.glob("*/*.json")] if d.name == PATCHES
                              else d.glob("*.json")):
                        try:
                            out[f] = f.stat().st_mtime
                        except OSError:
                            pass
        return out

    def _sync(self, *paths: Path) -> None:
        """Our own writes are not edits: bring the mtime table up to date."""
        for p in paths:
            try:
                self._mtimes[p] = p.stat().st_mtime
            except OSError:
                self._mtimes.pop(p, None)
            self._docs.pop(p, None)
        self.__dict__.get("_walks", {}).clear()     # our own write: walk again
        self._defaults.clear()

    def _hand_moves(self, was: dict[Path, float], seen: dict[Path, float]) -> set[Path]:
        """Loadable patches moved between folders by hand since the last
        scan — in Finder, a folder's rename there too — followed as
        `move` follows its own (`_follow_many`): the loaded patch's name and
        every install's slots take the new folder, so a pad still loads its
        patch and a save lands on the file where it now is. A move is a
        file gone from one folder and one of the same file name new in
        another (two candidates: the one whose mtime did not move, as a
        Finder move leaves it; else none — the loose read still finds a
        patch with a name of its own, `_resolve`). Returns where the moved
        files are now whose mtime did not move: `poll` re-applies none of
        those, and does re-apply one edited as well as moved. A thumbnail the
        hand left in the old folder goes after its patch (`_move_thumb`)."""
        base = self.home / LOADABLE
        gone = [p for p in was if p not in seen and p.is_relative_to(base)]
        if not gone:
            return set()
        new: dict[str, list[Path]] = {}
        for p in seen:
            if p not in was and p.is_relative_to(base):
                new.setdefault(p.name, []).append(p)
        lost: dict[str, list[Path]] = {}
        for p in gone:
            lost.setdefault(p.name, []).append(p)
        pairs: dict[Path, Path] = {}
        for old in gone:
            cands = [p for p in new.get(old.name, []) if p.parent != old.parent]
            if len(cands) > 1 or len(lost[old.name]) > 1:
                cands = [p for p in cands if seen[p] == was[old]
                         and sum(was[o] == was[old] for o in lost[old.name]) == 1]
            if len(cands) == 1 and cands[0] not in pairs.values():
                pairs[old] = cands[0]
        if not pairs:
            return set()
        for old, dst in pairs.items():      # a thumbnail left behind goes after its patch
            self._move_thumb(thumb_path(old), thumb_path(dst))
        # the library as it was before: what is listed now, each moved file
        # back at its old path under its old folder
        idx, files, _byfold, folders = self._lookup(LOADABLE)
        back: dict[Path, Path] = {dst: old for old, dst in pairs.items()}
        moves: dict[Path, str] = {}
        named: dict[Path, str] = {}         # old path → the name it was listed by
        idx0: dict[str, Path] = {}
        for n, p in idx.items():
            if p in back:
                moves[back[p]] = n
                n = named[back[p]] = self._prefix(LOADABLE, back[p]) + split_name(n)[1]
            idx0.setdefault(n, back[p] if p in back else p)  # noqa: SIM401 — typed, as .get is not
        files0: dict[str, Path] = {}
        for k, p in files.items():
            old = back[p] if p in back else p  # noqa: SIM401
            files0[old.relative_to(base).as_posix()[:-5] if p in back else k] = old
        byfold0: dict[str | None, list[Path]] = {}
        for k, p in sorted(files0.items()):
            byfold0.setdefault(fold(k), []).append(p)
        folders0 = folders | {fold_folder(self._prefix(LOADABLE, old)[:-1]) for old in pairs}
        if not moves:
            return set()
        first = next(iter(moves))
        what = (f"{named[first]} → {moves[first]}" if len(moves) == 1
                else f"{len(moves)} patches")
        try:
            self._follow_many(moves, (idx0, files0, byfold0, folders0),
                              "moved in the folder:", what)
        except (LibraryError, OSError) as e:        # an install that would not write
            self.say(warning=f"moved in the folder: {what}; installs not updated ({e})")
        # only the ones whose bytes are as they were: a file edited and then moved
        # before this scan is re-applied by `poll`, under its new name
        return {pairs[old] for old in moves if seen[pairs[old]] == was[old]}

    def poll(self, now: float | None = None) -> bool:
        """Re-apply whatever is loaded from a file that changed on disk, and
        follow a patch moved between folders by hand (`_hand_moves`)."""
        now = time.monotonic() if now is None else now
        if now < self._next:
            return False
        self._next = now + self.period
        seen = self._scan()
        changed = {p for p in seen.keys() | self._mtimes.keys()
                   if seen.get(p) != self._mtimes.get(p)}
        was, self._mtimes = self._mtimes, seen
        if not changed:
            return False
        for p in changed:
            self._docs.pop(p, None)
        self._defaults.clear()
        changed -= self._hand_moves(was, seen)
        if self.reg is None:
            return True
        hit = []
        try:
            for group in sorted(self.landed_groups()):
                name, _loaded, reapply = self.landed(group)
                if name is not None and self.path_of(group, name, loose=True) in changed:
                    if reapply is not None:            # by the road it came in
                        reapply()
                    else:
                        self.load(group, name)
                    hit.append(f"{group_word(group)}/{name}")
            if self.install.path in changed:
                self.install.load(self.install.path, startup=False)
                hit.append(f"install {self.install.name}")
            self.error = ""
        except LibraryError as e:                     # a half-saved file: keep running
            self.error = f"library: {e}"
            return False
        if hit:
            self.say(f"library: {', '.join(hit)} · {time.strftime('%H:%M:%S')}")
        return True


# ------------------------------------------------- one deck's view

class DeckInstall(DeckInstallSlots, Install):
    """The one show as one deck sees it: every field is the show's (it shares
    the show's `__dict__`), but `lib` is that deck's `DeckLibrary`, so a bank
    verb this object does (a pad on that deck's table) loads, saves and lights
    on that deck. What a deck's `preset.*` params close over, so what a row reaches.

    A load is a meta controller verb, the
    named exception to "a row acts only on the `Deck` its player is on": `load_slot`,
    `cycle`, `walk` and `home`, whichever deck's param was pressed, land on the deck
    off air and step from what it holds; nothing on air changes. `meta` (the
    `MetaController`) says where (`row_load`), or why not. No patch can press any
    `preset.*`: `routing.meta_refusal` refuses a patch's row on one at every door. A
    person's save does not change the picture, so it stays on its own deck, as does the panel's load,
    which is the plain `Install`'s and the intentional one. `meta` None (no second
    deck): a load lands on this deck. Its own two fields can't be in the shared `__dict__`,
    so they are slots, held on a cold base: `DeckInstallSlots` says why."""

    lib: DeckLibrary
    meta: Any

    def __init__(self, lib: DeckLibrary):        # never `Install.__init__`: nothing is new
        self.__dict__ = lib.base.install.__dict__
        self.lib = lib
        self.meta = None

    def _landing(self, what: str) -> Install | None:
        """The view a row's load lands on; None when it may not, and that is said."""
        if self.meta is None:
            return self
        where, why = self.meta.row_load()
        if why is None and where is None:     # never this deck: it may be on air
            why = "not loaded: there is no deck off air to load"
        if why is not None:
            self.lib.say(warning=f"{what}: {why}")
            return None
        return where

    def _say_loaded(self, where: Install) -> None:
        name = getattr(where._loader(), "current", None)    # the look's own name
        if self.meta is not None and name:
            where.lib.say(status=self.meta.loaded_words(name))

    @property
    def lit(self) -> int:
        # (a press lands off air, so that is the deck a bank pad's light is about)
        where = self.meta.off_air_project() if self.meta is not None else None
        return self.active if where is None else where.active

    def load_slot(self, k: int) -> bool | None:
        if not (0 <= k < len(self.bank) and self.bank[k] is not None):
            return Install.load_slot(self, k)   # loads nothing: it says how to fill it
        where = self._landing(slot_key(k))
        if where is None:
            return None
        done = Install.load_slot(where, k)
        if done:
            self._say_loaded(where)
        return done

    def cycle(self, step: int = 1) -> None:
        where = self._landing("the pads")
        if where is not None:
            Install.cycle(where, step)        # (its `load_slot` says what loaded)

    def load_named(self, name: str) -> str | None:
        """The loadable patch `name`, by the meta controller's road (a pad's): onto
        the deck off air, never the room; refused, said, while the crossfader is
        between its ends. The **open** chip's pick on GRAPH (ui_browse). Returns
        the name loaded, None when it was not."""
        where = self._landing(name)
        if where is None:
            return None
        loaded_patch = where._loader()
        if loaded_patch is None:
            return None
        try:
            loaded_patch.load(name)
        except LibraryError as e:                     # a bad file: said, never fatal
            where.lib.error = f"library: {e}"
            return None
        self._say_loaded(where)
        return name

    def walk(self, step: int = 1) -> str | None:
        where = self._landing("the patch list")
        if where is None:
            return None
        name = Install.walk(where, step)
        if name:
            self._say_loaded(where)
        return name

    def fade_to(self, step: int = 1) -> str | None:
        """Walk the patch list and **fade the room into it** (the Edge's D-pad): the patch one step from the one **on air** loads onto the deck off
        air, by a pad's own road (`_landing`: refused, said, while the crossfader is
        between its ends), and the crossfader then runs across on its own, over
        `output.xfade_s`, as soon as that deck has had its warm draw
        (`MetaController.fade_when_warm`). The step is from what is on air, not from
        what the deck off air holds, so a press after a fade goes on through the list
        rather than back to where it came from. Returns the name loaded, None when
        none was."""
        if self.meta is None:                 # one deck: nothing to fade into
            return Install.walk(self, step)
        where = self._landing("the patch list")
        if where is None:
            return None
        loaded_patch = where._loader()
        if loaded_patch is None:
            return None
        on_air = getattr(getattr(self.meta.on_air, "loaded_patch", None), "current", None)
        name = where.lib.neighbour(LOADABLE, on_air, step)
        if name is None:
            where.lib.say(warning="the patch list: it has nothing in it")
            return None
        try:
            loaded_patch.load(name)
        except LibraryError as e:                     # a bad file: said, never fatal
            where.lib.error = f"library: {e}"
            return None
        self.meta.fade_when_warm()
        where.lib.say(status=self.meta.fading_words(name))
        return name

    def home(self) -> bool | None:
        if not self.startup:
            return Install.home(self)           # loads nothing: it says so
        where = self._landing("home")
        if where is None:
            return None
        done = Install.home(where)
        if done:
            self._say_loaded(where)
        return done


class DeckLibrary(DeckLibrarySlots, Library):
    """The library as one deck sees it: every file, hook and meta controller label is
    the one library's (it shares its `__dict__`), but `presets` and `reg` are
    this deck's, always, with nothing to remember to say. `LoadedPatch.lib` is one,
    so its load, save, new and marks cannot reach another deck, whichever the
    panel is on; the plain `Library` is the panel's view of the same state
    (`Library.pointer`). The loadable patches kind's and load hooks are this deck's too.
    Its own three fields are slots on a cold base, as `DeckInstall`'s are."""

    _project: DeckInstall
    base: Library
    own: Any

    def __init__(self, base: Library, loaded_patch=None):   # never `Library.__init__`: nothing is new
        self.__dict__ = base.__dict__
        self.base, self.own = base, loaded_patch
        self._project = DeckInstall(self)

    def on_deck(self, loaded_patch=None) -> DeckLibrary:
        """This view, for its first `LoadedPatch` (`Deck.build` makes it before them,
        for the deck's bank params); another's is a view of its own."""
        if loaded_patch is None or self.own is loaded_patch:
            return self
        if self.own is None:
            self.own = loaded_patch
            return self
        return DeckLibrary(self.base, loaded_patch)

    @property
    def loaded_patch(self):
        return self.own if self.own is not None else self.base.loaded_patch

    @property
    def reg(self):
        return self.own.reg if self.own is not None else self.base.reg

    @property
    def install(self) -> DeckInstall:
        return self._project

    @property
    def _kinds(self) -> dict[str, DocKind]:
        kinds = self.__dict__["_kinds"]
        return kinds if self.own is None else {**kinds, LOADABLE: self.own.doc_kind}

    @property
    def _load_hooks(self) -> dict[str, Any]:
        hooks = self.__dict__["_load_hooks"]
        return hooks if self.own is None else {**hooks, LOADABLE: self.own._landed}
