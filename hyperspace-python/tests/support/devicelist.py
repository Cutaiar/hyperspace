"""The device-list test helpers: the on-disk file reader, role lister, config
loader, a listed-devices config text and the Xbox pad entry."""

import json

from hyperspace import config
from hyperspace.devicelist import FILE, SCHEMA, pad_entry
from hyperspace.pads import models

XBOX = pad_entry(models.MODELS["xbox"])


def on_disk(root) -> list[dict]:
    doc = json.loads((root / FILE).read_text())
    assert doc["schema"] == SCHEMA
    return doc["devices"]


def roles(raw) -> list[str]:
    return [e["role"] for e in raw]


def toml(home, text) -> dict:
    p = home / "config.toml"
    p.write_text(text)
    return config.read_toml(p)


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
