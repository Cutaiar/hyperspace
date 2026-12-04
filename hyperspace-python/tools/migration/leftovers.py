"""What an older build left in a library and in a Mac's home that no build
reads now, for `tools/migrate_library.py`.

- every install file (``installs/*.json``) in today's ids
  (`shows.install_tidy`): the stick spring's old ids renamed, the ids no
  save writes dropped (``ghost.<n>.mirror`` among them), the retired module
  groups and the camera node left out;
- the Mac's ``last_show`` as its ``last_install``;
- the Mac's trash under its old folder names: ``trash/presets/`` into
  ``trash/loadable/`` (never over a file), ``trash/projects/`` (old shows,
  each already an install file) deleted;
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

from hyperspace.library import INSTALLS, LAST_INSTALL, LOADABLE, TRASH, _json_text

from .shows import RETIRED_GROUPS, install_tidy

LAST_SHOW = "last_show"           # <home>/last_show: the install opened last, as it was named
OLD_TRASH = {"presets": LOADABLE}  # a trash folder's old name → its group now
OLD_SHOWS_TRASH = "projects"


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


def install_steps(library: Path) -> list[Step]:
    """Each install file whose content `shows.install_tidy` changes."""
    out = []
    folder = library / INSTALLS
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if path.name.startswith("."):
            continue
        new = install_tidy(_read(path))
        if new is not None:
            data = _json_text(new).encode()
            out.append(Step(f"install {path.name}: tuning, modules and layout in today's ids",
                            lambda p=path, d=data: _write(p, d)))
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
            for f in sorted(p for p in src.rglob("*") if p.is_file()):
                to = dest / f.relative_to(src)
                if to.exists():
                    continue
                to.parent.mkdir(parents=True, exist_ok=True)
                f.rename(to)
            if not any(p.is_file() for p in src.rglob("*")):
                shutil.rmtree(src)
        out.append(Step(f"trash: {old}/ into {group}/ in {trash}", merge))
    shows = trash / OLD_SHOWS_TRASH
    if shows.is_dir():
        out.append(Step(f"trash: delete {OLD_SHOWS_TRASH}/ in {trash} (old shows)",
                        lambda: _delete(shows)))
    return out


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
    return [*retired_steps(library), *install_steps(library), *trash_steps(home),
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
