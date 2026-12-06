"""What an older build left in a library and in a Mac's home that no build
reads now, for `tools/migrate_library.py`.

- every install file (``installs/*.json``, and this Mac's trashed ones) as
  ``hyperspace.install/2`` in today's ids
  (`shows.install_tidy`): the stick spring's old ids renamed, the ids no
  save writes dropped (``ghost.<n>.mirror`` among them), the retired module
  groups and the camera node left out;
- the Mac's ``last_show`` as its ``last_install``;
- the Mac's trash under its old folder names: ``trash/presets/`` into
  ``trash/loadable/`` (never over a file), and each old show in
  ``trash/projects/`` written as an install file into ``trash/installs/``
  (`shows.install_doc`), so a restore brings back an install; a trashed
  current loadable patch's bitmap ids as the media's (`loadables.bitmap_ids`);
- the retired module groups' folders (``<library>/<group>/`` and
  ``<library>/patches/<group>/`` for `shows.RETIRED_GROUPS`) deleted.

`plan` works out what would change and says it, one line each; `apply`
does it. Nothing here is read by the app.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from hyperspace.library import (
    _TRASHED,
    INSTALLS,
    LAST_INSTALL,
    LOADABLE,
    TRASH,
    LibraryError,
    _json_text,
)

from . import NOTHING_FILES, analyzerids
from .loadables import bitmap_ids, is_current
from .shows import RETIRED_GROUPS, install_doc, install_tidy

LAST_SHOW = "last_show"           # <home>/last_show: the install opened last, as it was named
OLD_TRASH = {"presets": LOADABLE}  # a trash folder's old name → its group now
OLD_SHOWS_TRASH = "projects"
TRASH_BACKUP = "trash-backup"     # <home>/trash-backup/: a trashed file as it was before a rewrite
SHOW_STEM = ".hyp"                 # a trashed show's stem: <name>.hyp.<stamp>.json


@dataclass
class Step:
    """One change: what it says, and how it is done (`apply`)."""

    said: str
    do: Callable[[], None]


def _read(path: Path) -> dict | None:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _write(path: Path, data: bytes) -> None:
    tmp = path.parent / f".{path.name}.leftover.tmp"
    tmp.write_bytes(data)
    tmp.replace(path)


def _delete(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _kept_write(path: Path, data: bytes, keep: Path) -> None:
    """`path` copied into the folder `keep` (under the next free name), then
    written; a copy that fails raises and nothing is written."""
    keep.mkdir(parents=True, exist_ok=True)
    kept, k = keep / path.name, 2
    while kept.exists():
        kept = keep / f"{path.stem}-{k}{path.suffix}"
        k += 1
    shutil.copy2(path, kept)
    _write(path, data)


def install_steps(library: Path, home: Path | None = None) -> list[Step]:
    """Each install file whose content `shows.install_tidy` changes: the
    library's (the library's backup holds its old bytes), then those in this
    Mac's trash under `home`, each first copied into
    ``<home>/{TRASH_BACKUP}/installs/``."""
    out = []
    layouts = analyzerids.band_layouts(library)
    folders = [library / INSTALLS, *([home / TRASH / INSTALLS] if home is not None else [])]
    for path in [p for f in folders if f.is_dir() for p in sorted(f.glob("*.json"))]:
        if path.name.startswith("."):
            continue
        new = install_tidy(_read(path), layouts)
        if new is not None:
            data = _json_text(new).encode()
            keep = (None if path.is_relative_to(library) or home is None
                    else home / TRASH_BACKUP / INSTALLS)
            out.append(Step(f"install {path.name}: tuning, modules and layout in today's ids",
                            (lambda p=path, d=data: _write(p, d)) if keep is None
                            else (lambda p=path, d=data, k=keep: _kept_write(p, d, k))))
    return out


def last_install_steps(home: Path) -> list[Step]:
    """``<home>/last_show`` as ``<home>/last_install`` (one there already wins),
    then removed."""
    old, new = home / LAST_SHOW, home / LAST_INSTALL
    if not old.is_file():
        return []

    def move() -> None:
        if not new.exists():
            new.write_text(old.read_text())
        old.unlink()
    return [Step(f"{LAST_SHOW} → {LAST_INSTALL} in {home}", move)]


def trash_steps(home: Path) -> list[Step]:
    """This Mac's trash under its old folder names (`OLD_TRASH`, `OLD_SHOWS_TRASH`)."""
    trash = home / TRASH
    out = []
    for old, group in OLD_TRASH.items():
        src = trash / old
        if not src.is_dir():
            continue

        def merge(src=src, dest=trash / group) -> None:
            for f in _files(src):
                to = dest / f.relative_to(src)
                if to.exists():
                    continue
                to.parent.mkdir(parents=True, exist_ok=True)
                f.rename(to)
            if not _files(src):
                shutil.rmtree(src)
        out.append(Step(f"trash: {old}/ into {group}/ in {trash}", merge))
    shows = trash / OLD_SHOWS_TRASH
    if shows.is_dir():
        out.append(Step(f"trash: the old shows in {OLD_SHOWS_TRASH}/ as install files in "
                        f"{INSTALLS}/ in {trash}", lambda: _shows_as_installs(shows, trash / INSTALLS)))
    loadables = [trash / LOADABLE, *(trash / old for old in OLD_TRASH)]
    if any(_bitmapped(f) is not None for d in loadables if d.is_dir() for f in d.rglob("*.json")):
        out.append(Step(f"trash: bitmap ids of trashed loadable patches in {trash}",
                        lambda: _rewrite_bitmaps(trash / LOADABLE)))
    return out


def _files(folder: Path) -> list[Path]:
    """The files under `folder` that hold someone's data: all but `NOTHING_FILES`."""
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.name not in NOTHING_FILES)


def _bitmapped(path: Path) -> bytes | None:
    """A trashed current loadable patch's bytes with its bitmap ids as the
    media's (`loadables.bitmap_ids`); None when it has none, or is no such file."""
    from hyperspace import loadable

    doc = _read(path)
    if not is_current(doc):
        return None
    new, _ = bitmap_ids(doc)
    return None if new is doc else loadable.dumps(new).encode()


def _rewrite_bitmaps(folder: Path) -> None:
    for f in sorted(folder.rglob("*.json")) if folder.is_dir() else []:
        data = _bitmapped(f)
        if data is not None:
            _write(f, data)


def _shows_as_installs(shows: Path, dest: Path) -> None:
    """Each trashed show (``<name>.hyp.<stamp>.json``) written as its install file
    (``<name>.<stamp>.json``) under `dest`, never over a file, then removed; one
    that does not read or lift stays where it is, and is said (OSError)."""
    left = []
    for f in _files(shows):
        m = _TRASHED.fullmatch(f.name)
        doc = _read(f)
        if m is None or doc is None:
            left.append(f.name)
            continue
        try:
            new = install_doc(doc)
        except (LibraryError, ValueError, TypeError, KeyError):
            left.append(f.name)
            continue
        stem = m["stem"].removesuffix(SHOW_STEM)
        n = f"-{m['n']}" if m["n"] else ""
        to = dest / f"{stem}.{m['stamp']}{n}{m['suffix']}"
        if to.exists():
            left.append(f.name)
            continue
        dest.mkdir(parents=True, exist_ok=True)
        to.write_bytes(_json_text(new).encode())
        f.unlink()
    if not _files(shows):
        shutil.rmtree(shows)
    if left:
        raise OSError(f"{', '.join(left)} left in {shows}: not a show this tool lifts, or its install is there")


def retired_steps(library: Path) -> list[Step]:
    """The retired module groups' folders, deleted."""
    out = []
    for group in RETIRED_GROUPS:
        for d in (library / group, library / "patches" / group):
            if d.is_dir():
                out.append(Step(f"delete: {d.relative_to(library)}/ (a retired group's)",
                                lambda d=d: _delete(d)))
    return out


def plan(library: Path, home: Path) -> list[Step]:
    """Every step, in the order `apply` runs them."""
    return [*retired_steps(library), *install_steps(library, home), *trash_steps(home),
            *last_install_steps(home)]


def apply(steps: list[Step]) -> list[str]:
    """Run each step; what fails is said, and the rest go on."""
    said = []
    for step in steps:
        try:
            step.do()
        except OSError as e:
            said.append(f"{step.said}: not done — {e}")
    return said
