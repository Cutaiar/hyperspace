"""This Mac's device settings: facts about one physical unit here, the
``devices`` namespace of the machine store (`machinestore.DEVICES`), keyed
by role::

    "devices": {
      "leap":       {"calibration": {"schema": "hyperspace.hands/3", "axes": {…},
                                     "box": {…}, "units": {…}, "room": {…}}},
      "kinect-360": {"serial": "A00366A17971042A"}
    }

**A unit's settings are its model's `defaults` with this Mac's entry laid
over them, key by key** (`settings`). `keep` writes only what differs from
the default, so a setting put back to its default leaves the store.

**A document kept in a setting** (`Place`): the Leap's calibration is a
whole document under ``devices.leap.calibration``. A `Place` reads and
writes it as a file would be read and written (`exists`, `read_text`,
`write_text`, `name`), so a reader written for a file reads it unchanged.

Never needed to make a device work: with no entry, a unit runs on its
model's defaults. Read at an open or an edit, never every frame.

A leaf but for `machinestore` and `devicecatalog`, themselves leaves.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from . import devicecatalog, machinestore

LEAP = "leap"
CALIBRATION = "calibration"


def defaults(role: str) -> dict[str, Any]:
    """The settings a unit of `role` has with no override: its model's
    `defaults` (a seat, ``<role>-2``, its first unit's); {} for a role no
    model has."""
    base = role
    head, dash, n = role.rpartition("-")
    if dash and n.isdecimal() and head in devicecatalog.ROLES:
        base = head
    model = next((m for m in devicecatalog.MODELS if m.role == base), None)
    return copy.deepcopy(model.defaults) if model is not None else {}


def stored(machine: Path, role: str) -> dict[str, Any]:
    """This Mac's own entry for `role` as the store holds it; {} for none."""
    got = machinestore.read(machine, machinestore.DEVICES).get(role)
    return got if isinstance(got, dict) else {}


def settings(machine: Path | None, role: str) -> dict[str, Any]:
    """`role`'s settings on this Mac: the defaults with this Mac's entry laid
    over them, key by key."""
    out = defaults(role)
    if machine is not None:
        out.update(stored(machine, role))
    return out


def keep(machine: Path, role: str, values: dict[str, Any]) -> bool:
    """Set `values` for `role` on this Mac: a key equal to its default leaves
    the entry, the rest are laid over what it holds. True when the store was
    written; `machinestore.StoreError` when it could not be."""
    base = defaults(role)
    entry = {**stored(machine, role), **values}
    entry = {k: v for k, v in entry.items() if k not in base or base[k] != v}
    return machinestore.write(machine, machinestore.DEVICES, {role: entry})


class Place:
    """A JSON document kept at ``devices.<role>.<key>`` of the store under
    `machine`, read and written as a file would be. `name` is what a message
    calls it."""

    def __init__(self, machine: Path, role: str, key: str):
        self.machine, self.role, self.key = Path(machine), role, key
        self.name = f"{machinestore.FILE} devices.{role}.{key}"
        self.parent = self              # (`parent.mkdir`, as a file's caller asks)

    def __repr__(self) -> str:
        return f"Place({str(self.machine)!r}, {self.role!r}, {self.key!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Place) and (self.machine, self.role, self.key) == (
            other.machine, other.role, other.key)

    def __hash__(self) -> int:
        return hash((self.machine, self.role, self.key))

    def mkdir(self, *_a, **_k) -> None:
        """Nothing to make: the store's folder is the machine home."""

    def exists(self) -> bool:
        return self.key in stored(self.machine, self.role)

    def read_text(self, *_a, **_k) -> str:
        entry = stored(self.machine, self.role)
        if self.key not in entry:
            raise FileNotFoundError(self.name)
        return json.dumps(entry[self.key])

    def write_text(self, text: str, *_a, **_k) -> int:
        """Keep the document `text` holds; OSError (a `StoreError`) when the
        store could not be written, ValueError when `text` is not JSON."""
        doc = json.loads(text)
        machinestore.write(self.machine, machinestore.DEVICES,
                           {self.role: {**stored(self.machine, self.role), self.key: doc}})
        return len(text)
