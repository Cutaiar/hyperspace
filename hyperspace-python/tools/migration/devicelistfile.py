"""An older build's device list, as `tools/migrate_library.py` reads it: the
shared ``<library>/devices.json`` (``devices/1``), this Mac's copy of it
(``devices.last.json``) and its on and off (``devices.here.json``). The app
reads none of them: what is plugged in is detected, and what is not hardware
is the meta controller's. Nothing here is imported under `hyperspace/`.
"""

from __future__ import annotations

import json
from pathlib import Path

FILE = "devices.json"
COPY = "devices.last.json"      # in the home
HERE = "devices.here.json"      # …and what was on, on this Mac
SCHEMA = "devices/1"
HERE_SCHEMA = "devices.here/1"
# the list an older build opened with no `[[devices]]` in its config
DEFAULTS: tuple[dict, ...] = (
    {"role": "pad", "kind": "gamepad"},
    {"role": "apc40", "kind": "midi"},
    {"role": "leap", "kind": "hands", "enabled": False},
    {"role": "bridge", "kind": "bridge", "enabled": False},
    {"role": "analyzer", "kind": "analyzer", "source": "audio"},
)


def parse(data: bytes) -> tuple[list[dict], dict]:
    """(the list, the whole document). Whatever is in the file, a ValueError at the worst."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except RecursionError as e:
        raise ValueError("nested too deep") from e
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"schema {doc.get('schema')!r}" if isinstance(doc, dict) else "not a table")
    raw = doc.get("devices")
    if not isinstance(raw, list) or not all(isinstance(e, dict) for e in raw):
        raise ValueError("devices is not a list of tables")
    return raw, doc


def text(raw: list[dict], **more) -> str:
    """A list as the file holds it."""
    return json.dumps({"schema": SCHEMA, "devices": raw, **more}, indent=2, default=str) + "\n"


def library_root(path: str, hold: bool, copy: Path, home: Path, file: str) -> tuple[Path, bool]:
    """(the library, whether to stay off it), as an older build found it: `path`, the
    config's library path; with none and a config that read (`hold` false), the home; else
    where this Mac's copy says the library last was, and with no copy that says and no `file`
    in the home, the home and stay off it."""
    if path:
        return Path(path), False
    if not hold:
        return home, False
    try:
        doc = json.loads(copy.read_bytes().decode("utf-8"))
        known = doc.get("library") if isinstance(doc, dict) else None
    except (OSError, ValueError, RecursionError):
        known = None
    if isinstance(known, str) and known:
        return Path(known), False
    return home, not (home / file).exists()
