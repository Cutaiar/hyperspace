"""What this Mac remembers and prefers: one file in the machine home.

``<machine>/machine.json`` (`FILE`; the machine home is `Library.machine`,
``~/Hyperspace``) holds a namespace per owner (`OWNERS`), each a JSON object
of that owner's keys::

    {"schema": "hyperspace.machine/1",
     "library": {"recent_patches": ["a", "b"], "launch_opens": "latest"},
     "meta": {"values": {"tempo.bpm": 124.0}, "bank": ["kinect-mirror", null]},
     "panel": {"graph": {"side_w": 300.0, "side_open": true}},
     "windows": {"control": {...}, "render": [...], "displays": {...}}}

A new preference is a key in its owner's namespace: the owner reads it with
`read` and writes it with `write` or `keep`, and nothing here changes. A new
owner is a name in `OWNERS`. What each owner's keys mean is the owner's to
say (`library.py`, `metastore.py`, `config.py`, `ui_pane.py`, `placement.py`).

**One reader.** `read` is lenient and never raises: no file, one that does
not parse, one that is not an object or one of another schema is an empty
namespace, as is a namespace that is not an object.

**One writer.** `write` merges keys into one owner's namespace and leaves
every other namespace as the file has it. The file is read, changed and
written under a lock (`_lock` for this process's threads, a lock on the
folder for another instance sharing the home), so two owners writing at once
both land. The machine home is never made here: with no such folder the
write fails. The text goes to a dot-named temporary file beside it, which then
takes the file's place: a reader sees the old file or the new one, never
half. A file of another schema is never written over (`StoreError`, naming
`tools/migrate_library.py`); one that does not parse holds nothing to keep
and is replaced. `keep` is `write` for a memory whose loss costs only the
memory: a failure is said on stderr and not raised.

Nothing is cached: each read opens the file, so a hand edit, or the other
instance's write, is what the next read returns. Callers read at a launch or
at an edit, never every frame.

A leaf: the standard library alone, nothing of the package and no engine
object, so the library and the panel both import it.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

FILE = "machine.json"
SCHEMA = "hyperspace.machine/1"
LIBRARY, PANEL, WINDOWS, META, DEVICES = "library", "panel", "windows", "meta", "devices"
# this Mac's config sections (`config.SECTIONS`, the library's `path` in `LIBRARY`)
OUTPUT, RECORD = "output", "record"
COMPUTERS = "computers"     # the other computers paired with this one (`computers`)
PUBLISH = "publish"     # each output's NDI sender as this Mac last chose it (`media.publish`)
LIGHTS = "lights"       # the lighting rig wired to this Mac (`lights.rig`)
CONFIG = (OUTPUT, RECORD, "dream", "style", "transfer", "trackpad", "totem", "segment", "poi")
OWNERS = (LIBRARY, PANEL, WINDOWS, META, DEVICES, COMPUTERS, PUBLISH, LIGHTS, *CONFIG)
MIGRATE = "tools/migrate_library.py"

# kept across a hot reload, which re-executes this module over the same globals: one
# lock for every writer, and no temporary file's name comes round again
_lock: Any = globals().get("_lock") or threading.RLock()
_tmp_ids: Any = globals().get("_tmp_ids") or itertools.count(1)


class StoreError(OSError):
    """The store was not written: the reason in words."""


def _owner(owner: str) -> str:
    if owner not in OWNERS:
        raise ValueError(f"{FILE} has no namespace {owner!r} (one of {', '.join(OWNERS)})")
    return owner


def stamp(machine) -> int | None:
    """When the file last changed (ns); None with no file. A stat, cheap enough
    to ask every second."""
    try:
        return os.stat(Path(machine) / FILE).st_mtime_ns
    except OSError:
        return None


def _load(machine) -> tuple[dict, str]:
    """(the file as a dict, why it must not be written over). ({}, "") for no
    file and for one that holds nothing readable; ({}, the reason) for a file
    of another schema."""
    try:
        doc = json.loads((Path(machine) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, RecursionError):
        return {}, ""
    if not isinstance(doc, dict):
        return {}, ""
    if doc.get("schema") != SCHEMA:
        return {}, (f"{FILE} is {doc.get('schema')!r}, not {SCHEMA}: "
                    f"run {MIGRATE}, or a build that reads it")
    return doc, ""


def read(machine, owner: str) -> dict:
    """`owner`'s namespace as a dict of its keys; {} where the file or the
    namespace holds none (the module's words). Never raises for what is on
    disk. The dict is the caller's own."""
    got = _load(machine)[0].get(_owner(owner))
    return got if isinstance(got, dict) else {}


@contextlib.contextmanager
def _held(folder: Path) -> Iterator[None]:
    """One writer at a time: this process's threads, and any other process
    that takes the same lock on `folder`. A file system with no such lock
    still has the process's own."""
    with _lock:
        fd = None
        try:
            import fcntl
            fd = os.open(folder, os.O_RDONLY)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)     # (closing it lets the lock go)


def write(machine, owner: str, values: dict) -> bool:
    """Set each key of `values` in `owner`'s namespace, the namespace's other
    keys and every other namespace as they were. True when the file was
    written, False when it already said so. `StoreError`, nothing changed, when
    the file is of another schema, `values` is not JSON, or the write fails."""
    _owner(owner)
    folder = Path(machine)
    path = folder / FILE
    tmp = None
    try:
        with _held(folder):
            doc, refused = _load(folder)
            if refused:
                raise StoreError(refused)
            had = doc.get(owner)
            space = {**(had if isinstance(had, dict) else {}), **values}
            if space == had:
                return False
            text = json.dumps({"schema": SCHEMA, **doc, owner: space}, indent=1,
                              ensure_ascii=False) + "\n"
            tmp = folder / f".{FILE}.{os.getpid()}-{next(_tmp_ids)}.tmp"
            with open(tmp, "x", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
            return True
    except (OSError, TypeError, ValueError) as e:
        try:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        except OSError:
            pass
        if isinstance(e, StoreError):
            raise
        raise StoreError(f"{FILE} not written ({e})") from e


def keep(machine, owner: str, values: dict) -> bool:
    """`write`, for a memory: a write that fails is said on stderr as
    `owner`'s and costs only the memory. True when the file was written."""
    try:
        return write(machine, owner, values)
    except StoreError as e:
        print(f"{owner}: {e}", file=sys.stderr)
        return False
