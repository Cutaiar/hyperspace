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
  ``displays``, ``windows``'s.

A key the store already holds wins over the old file's. A file that does not
read as its form carries nothing and is still removed: the app read it as
empty. Every old file is copied into the backup folder before the store is
written, and removed only once it is.

Nothing here is imported under `hyperspace/`.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from hyperspace import libraryspec, machinestore

LAST_INSTALL, LAST_SHOW = "last_install", "last_show"
RECENT, LAUNCH = "recent_patches", "launch_opens"
UI, WINDOWS = "ui.json", "windows.json"
WINDOWS_SCHEMA = "hyperspace.windows/1"
WINDOW_KEYS = ("control", "render", "displays")
UI_DROPPED = ("pane",)
OLD_FILES = (LAST_INSTALL, LAST_SHOW, RECENT, LAUNCH, UI, WINDOWS)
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


def _lifted(home: Path) -> tuple[dict[str, dict], list[str]]:
    """(what the old files say, by namespace; a note per file)."""
    library: dict = {}
    panel: dict = {}
    windows: dict = {}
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
    return {machinestore.LIBRARY: library, machinestore.PANEL: panel,
            machinestore.WINDOWS: windows}, notes


def plan(home: Path) -> tuple[Lift | None, list[str]]:
    """(the lift, or None with no old file there; what stops it, in words). A
    store of another schema, or one that does not read, is left as it is and
    the old files with it."""
    files = [home / name for name in OLD_FILES if (home / name).is_file()]
    if not files:
        return None, []
    store = home / machinestore.FILE
    doc: dict = {"schema": machinestore.SCHEMA}
    if store.exists():
        had = _object(store)
        if had is None or had.get("schema") != machinestore.SCHEMA:
            left = ", ".join(p.name for p in files)
            return None, [f"{store}: not {machinestore.SCHEMA}, so {left} not lifted into it"]
        doc = had
    lifted, notes = _lifted(home)
    for owner in machinestore.OWNERS:
        had = doc.get(owner)
        space = {**lifted[owner], **(had if isinstance(had, dict) else {})}
        if space or owner in doc:
            doc[owner] = space
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    return Lift(home, files, text, notes), []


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
