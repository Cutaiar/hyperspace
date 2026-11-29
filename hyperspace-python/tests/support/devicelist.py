"""The device-list fixtures the device tests share: the listed
config.toml, the entries and the readers of the list on disk."""

from __future__ import annotations

import json

from hyperspace import config
from hyperspace.devicelist import FILE, SCHEMA, pad_entry
from hyperspace.pads import models

XBOX, EDGE = pad_entry(models.MODELS["xbox"]), pad_entry(models.MODELS["edge"])


def on_disk(root) -> list[dict]:
    doc = json.loads((root / FILE).read_text())
    assert doc["schema"] == SCHEMA
    return doc["devices"]


def roles(raw) -> list[str]:
    return [e["role"] for e in raw]


def toml(home, text) -> dict:
    p = home / "config.toml"
    p.write_text(text)
    return config.load(p)


LISTED = """
[library]
path = "{root}"

[[devices]]
role = "pad"
kind = "gamepad"

[[devices]]
role = "launch"
kind = "midi"
profile = "generic"
port = "Launch Control"
"""
