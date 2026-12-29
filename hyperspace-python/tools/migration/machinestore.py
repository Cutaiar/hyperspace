"""This Mac's one-purpose files into its store, ``<home>/machine.json``
(`hyperspace.machinestore`), for `tools/migrate_library.py`.

The app reads only the store. Each file an older build kept beside it
becomes keys of one owner's namespace there, and is then removed:

- ``last_install`` (else ``last_show``, its name before): one line, the
  ``library`` namespace's ``last_install``;
- ``recent_patches``: a name a line, ``library``'s ``recent_patches`` as a
  list, the order kept, a name said twice kept once;
- ``launch_opens``: one line, ``library``'s ``launch_opens`` where it is one
  of the words a launch knows (others meant the startup patch, as no key does);
- ``ui.json``: its keys, ``panel``'s, less ``pane`` (folds no build reads);
- ``windows.json`` (``hyperspace.windows/1``): its ``control``, ``render`` and
  ``displays``, ``windows``'s;
- ``publish.here.json``: its ``ndi`` (output number → NDI sender name),
  ``publish``'s ``ndi``.

``config.toml`` is lifted beside them (`_config_spaces`) and **kept**, not
removed: each of `config.SECTIONS` the file sets becomes that namespace's
keys, so ``[library] path`` — the library root, without which nothing is
listed — reaches the store the app reads. `machine.config_text` lifts the
file's own text in place for a build older than the store.

A key the store already holds wins over the old file's. A file that does not
read as its form carries nothing and is still removed: the app read it as
empty. Every old file is copied into the backup folder before the store is
written, and removed only once it is.

**The meta controller** (`meta_plan`, `meta_write`), once the library's shows
are install files: the install this Mac opened last (``last_install``, else
the library's one install) becomes the store's ``meta`` namespace — its
``tuning`` as ``values``, and its ``modules``, ``bank``, ``startup``,
``plays`` and ``layout`` — and ``last_install`` leaves the ``library``
namespace. A store that already holds a meta controller keeps it. The install
files stay in the library for the step that backs them up.

Nothing here is imported under `hyperspace/`.
"""

from __future__ import annotations

import json
import shutil
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from hyperspace import config as hconfig
from hyperspace import library as hlibrary
from hyperspace import libraryspec, machinestore

LAST_INSTALL, LAST_SHOW = "last_install", "last_show"
RECENT, LAUNCH = "recent_patches", "launch_opens"
UI, WINDOWS = "ui.json", "windows.json"
PUBLISH = "publish.here.json"
WINDOWS_SCHEMA = "hyperspace.windows/1"
WINDOW_KEYS = ("control", "render", "displays")
UI_DROPPED = ("pane",)
OLD_FILES = (LAST_INSTALL, LAST_SHOW, RECENT, LAUNCH, UI, WINDOWS, PUBLISH)
CONFIG = hconfig.FILE.name      # config.toml: lifted, and left where it is (`_config_spaces`)
BACKUP_PREFIX = "machine-backup-"


@dataclass
class Lift:
    """The old files found, and the store's text with them in it."""

    home: Path
    files: list[Path]
    text: str
    notes: list[str] = field(default_factory=list)


def _lines(path: Path) -> list[str] | None:
    try:
        return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, ValueError):
        return None


def _object(path: Path) -> dict | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return doc if isinstance(doc, dict) else None


def last_install(home: Path) -> str:
    """The install this Mac opened last, by the store, else by the files an
    older build kept (``last_install``, then ``last_show``); "" for none."""
    kept = machinestore.read(home, machinestore.LIBRARY).get(LAST_INSTALL)
    if isinstance(kept, str) and kept.strip():
        return kept.strip()
    for name in (LAST_INSTALL, LAST_SHOW):
        got = _lines(home / name)
        if got:
            return got[0]
    return ""


def _said_only(said: object, got: object) -> object:
    """`got`, the checked and resolved value, cut back to the keys `said` — the
    file's own value — holds: a screen's keys the file leaves out are the
    app's defaults, and writing today's into the store would freeze them."""
    if isinstance(said, dict) and isinstance(got, dict):
        return {k: _said_only(v, got[k]) for k, v in said.items() if k in got}
    if isinstance(said, list) and isinstance(got, list) and len(said) == len(got):
        return [_said_only(a, b) for a, b in zip(said, got)]
    return got


def _config_spaces(home: Path) -> tuple[dict[str, dict], list[str], list[str]]:
    """``config.toml``'s sections as the store's namespaces (`config.SECTIONS`),
    for a build that reads the store alone: only what the file itself sets
    is carried — a section it does not hold has no keys here, so the
    defaults stay the app's and not the store's — with the values
    `config.read_toml` checked and resolved (``library.path`` made
    absolute). ``library`` carries only `config.LIBRARY_KEYS`: its other
    keys are this Mac's state, lifted by `_lifted` from the files that
    held them. ``[[output.screens]]``, a list in TOML, becomes the store's
    output-number → keys.

    The file is **not** removed with the old files: `machine.config_text`
    lifts its text in place, and only a build older than the store reads it.
    """
    path = home / CONFIG
    if not path.is_file():
        return {}, [], []
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as e:
        return {}, [], [f"{path}: not read as TOML ({e}): its sections are not lifted"]
    older = hconfig.older_form(raw)
    if older:
        # `machine.config_text` rewrites it in this same run, and only then does it
        # read: the sections come over on the next, as its own text does
        return {}, [(f"{CONFIG}: {older} — the earlier step lifts it: run the tool "
                     "again to carry its sections into the store")], []
    cfg = hconfig.read_toml(path)
    if cfg.get("error"):
        return {}, [], [f"{path}: {cfg['error']}: its sections are not lifted"]
    out: dict[str, dict] = {}
    notes: list[str] = []
    for section in hconfig.SECTIONS:
        said, got = raw.get(section), cfg.get(section)
        if not isinstance(said, dict) or not isinstance(got, dict):
            continue
        keys = [k for k in said if k in got]
        if section == "library":
            keys = [k for k in keys if k in hconfig.LIBRARY_KEYS]
        space = {k: _said_only(said[k], got[k]) for k in keys}
        if section == "output" and isinstance(space.get("screens"), list):
            space["screens"] = {str(n): v for n, v in enumerate(space["screens"], 1)}
        if section == "library" and space.get("path") == "":
            del space["path"]       # "" is no library, which no key says
        if space:
            out[section] = space
            notes.append(f"{CONFIG} [{section}]: {', '.join(sorted(space))}")
    return out, notes, []


def _lifted(home: Path) -> tuple[dict[str, dict], list[str], list[str]]:
    """(what the old files say, by namespace; a note per file; what could not be
    read and so is not lifted, in words)."""
    library: dict = {}
    panel: dict = {}
    windows: dict = {}
    published: dict = {}
    notes: list[str] = []
    for name in (LAST_INSTALL, LAST_SHOW):
        got = _lines(home / name) if (home / name).is_file() else None
        if got and LAST_INSTALL not in library:
            library[LAST_INSTALL] = got[0]
            notes.append(f"{name}: the install opened last, {got[0]}")
        elif (home / name).is_file():
            notes.append(f"{name}: nothing kept (empty, or another says)")
    if (home / RECENT).is_file():
        names = list(dict.fromkeys(_lines(home / RECENT) or []))
        library[RECENT] = names
        notes.append(f"{RECENT}: {len(names)} recent patch(es)")
    if (home / LAUNCH).is_file():
        said = (_lines(home / LAUNCH) or [""])[0]
        if said in libraryspec.LAUNCH_OPENS:
            library[LAUNCH] = said
            notes.append(f"{LAUNCH}: a launch opens {said}")
        else:
            notes.append(f"{LAUNCH}: {said!r} is no choice a launch knows: the startup patch, "
                         "as with none kept")
    if (home / UI).is_file():
        doc = _object(home / UI)
        if doc is None:
            notes.append(f"{UI}: not read as an object: nothing kept")
        else:
            panel = {k: v for k, v in doc.items() if k not in UI_DROPPED}
            gone = [k for k in UI_DROPPED if k in doc]
            notes.append(f"{UI}: the panel's settings ({', '.join(sorted(panel)) or 'none'})"
                         + (f"; {', '.join(gone)} dropped, which no build reads" if gone else ""))
    if (home / WINDOWS).is_file():
        doc = _object(home / WINDOWS)
        if doc is None or doc.get("schema") != WINDOWS_SCHEMA:
            notes.append(f"{WINDOWS}: not {WINDOWS_SCHEMA}: nothing kept")
        else:
            windows = {k: doc[k] for k in WINDOW_KEYS if k in doc}
            notes.append(f"{WINDOWS}: the windows' places")
    if (home / PUBLISH).is_file():
        doc = _object(home / PUBLISH)
        ndi = doc.get("ndi") if doc is not None else None
        if not isinstance(ndi, dict):
            notes.append(f"{PUBLISH}: no ndi object: nothing kept")
        else:
            published = {"ndi": {str(k): v for k, v in ndi.items()
                                 if str(k).isdigit() and isinstance(v, str)}}
            notes.append(f"{PUBLISH}: each output's NDI sender as this Mac chose it")
    spaces = {machinestore.LIBRARY: library, machinestore.PANEL: panel,
              machinestore.WINDOWS: windows, machinestore.PUBLISH: published}
    # config.toml's sections under them: a key the one-purpose files kept
    # (`library`'s `last_install` and the rest) is this Mac's state and wins
    config_spaces, config_notes, troubles = _config_spaces(home)
    for owner, space in config_spaces.items():
        spaces[owner] = {**space, **spaces.get(owner, {})}
    return spaces, notes + config_notes, troubles


def plan(home: Path) -> tuple[Lift | None, list[str]]:
    """(the lift, or None with no old file there; what stops it, in words). A
    store of another schema, or one that does not read, is left as it is and
    the old files with it."""
    files = [home / name for name in OLD_FILES if (home / name).is_file()]
    # config.toml is lifted too, and is not one of `files`: it stays where it is
    if not files and not (home / CONFIG).is_file():
        return None, []
    store = home / machinestore.FILE
    doc: dict = {"schema": machinestore.SCHEMA}
    if store.exists():
        had = _object(store)
        if had is None or had.get("schema") != machinestore.SCHEMA:
            left = ", ".join(p.name for p in files)
            return None, [f"{store}: not {machinestore.SCHEMA}, so {left} not lifted into it"]
        doc = had
    lifted, notes, troubles = _lifted(home)
    for owner in machinestore.OWNERS:
        had = doc.get(owner)
        space = {**lifted.get(owner, {}), **(had if isinstance(had, dict) else {})}
        if space or owner in doc:
            doc[owner] = space
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    was = (store.read_text(encoding="utf-8") if store.exists()
           else json.dumps({"schema": machinestore.SCHEMA}, indent=1, ensure_ascii=False) + "\n")
    if not files and text == was:
        return None, troubles   # config.toml alone, and the store already says what it says
    return Lift(home, files, text, notes), troubles


def said(lift: Lift | None) -> list[str]:
    return [] if lift is None else [f"{machinestore.FILE} (home): " + "; ".join(lift.notes)]


def write(lift: Lift, kept: Path | None = None) -> tuple[Path, list[str]]:
    """Each old file copied into ``<kept>/home/`` (`kept`: a backup folder
    this run already made, else a new ``<home>/machine-backup-<stamp>/``), the
    store written whole, then the old files removed; (the backup folder, a line
    per failure). A copy or the store's write that fails leaves every old
    file where it was."""
    home = lift.home
    if kept is None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        kept, k = home / f"{BACKUP_PREFIX}{stamp}", 2
        while kept.exists():
            kept, k = home / f"{BACKUP_PREFIX}{stamp}-{k}", k + 1
    store = home / machinestore.FILE
    tmp = store.with_name(store.name + ".migrate.tmp")
    try:
        (kept / "home").mkdir(parents=True, exist_ok=True)
        for path in [*lift.files, *([store] if store.exists() else [])]:
            shutil.copy2(path, kept / "home" / path.name)
        tmp.write_text(lift.text, encoding="utf-8")
        tmp.replace(store)
    except OSError as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        left = ", ".join(p.name for p in lift.files)
        return kept, [f"{store}: not written ({e}); {left} left as they are"]
    problems = []
    for path in lift.files:
        try:
            path.unlink()
        except OSError as e:
            problems.append(f"{path}: lifted into {store.name} but not removed ({e})")
    return kept, problems


def _install(library: Path, name: str) -> tuple[dict | None, str]:
    """(install `name` of `library`, or None; why not)."""
    path = library / libraryspec.INSTALLS / f"{name}.json"
    if not path.exists():           # the other Mac's run moved it (`devicesmeta.MOVED`)
        path = library / ".migrated" / libraryspec.INSTALLS / f"{name}.json"
    doc = _object(path)
    if doc is None:
        return None, f"{path}: not there, or not read"
    if doc.get("schema") != hlibrary.INSTALL_SCHEMA:
        return None, f"{path}: not {hlibrary.INSTALL_SCHEMA}"
    return doc, ""


def meta_plan(home: Path, library: Path) -> tuple[dict | None, list[str]]:
    """(the ``meta`` namespace this Mac's last install makes, or None; what
    is said). None when the store holds a meta controller already, or no
    install is this Mac's."""
    if machinestore.read(home, machinestore.META):
        return None, []
    name = last_install(home)
    if not name:
        folder = library / libraryspec.INSTALLS
        folder = folder if folder.is_dir() else library / ".migrated" / libraryspec.INSTALLS
        stems = sorted(p.stem for p in folder.glob("*.json") if not p.name.startswith("."))
        if len(stems) != 1:
            return None, []
        name = stems[0]
    doc, why = _install(library, name)
    if doc is None:
        return None, [f"the meta controller: install {name} not folded in ({why})"]
    state = {"values": dict(doc.get("tuning") or {}), "modules": dict(doc.get("modules") or {}),
             "bank": list(doc.get("bank") or []), "startup": doc.get("startup") or None,
             "plays": doc.get("plays") or None, "layout": dict(doc.get("layout") or {})}
    return state, [f"the meta controller: from install {name}"]


def meta_write(home: Path, state: dict) -> list[str]:
    """`state` as the store's ``meta``, and ``last_install`` out of ``library``;
    a line per failure."""
    try:
        machinestore.write(home, machinestore.META, state)
    except machinestore.StoreError as e:
        return [f"{home / machinestore.FILE}: the meta controller not written ({e})"]
    doc = _object(home / machinestore.FILE)
    space = doc.get(machinestore.LIBRARY) if doc is not None else None
    if isinstance(space, dict) and LAST_INSTALL in space:
        del space[LAST_INSTALL]
        tmp = home / f"{machinestore.FILE}.migrate.tmp"
        try:
            tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp.replace(home / machinestore.FILE)
        except OSError as e:
            return [f"{home / machinestore.FILE}: last_install not removed ({e})"]
    return []
