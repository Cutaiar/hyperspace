"""An output's picture mute as `output.<n>.picture`.

Up to `hyperspace.bindings/12` an output's picture mute was the param
`output.<n>.scene`, and a `[[output.screens]]` entry of config.toml gave its
launch value as `scene`. Today the param is `output.<n>.picture` and the
entry's key is `picture`.

The param is the meta controller's (group `output`), so it lives in
`bindings.json` (a row's target, a sink row's `param:<id>` source) and in a
device's send (config.toml's `[[devices]]`, the shared device list). A
loadable patch or a patch never holds a row on it (its load drops a row on
a meta param), so neither carries it.
"""

from __future__ import annotations

import re
from typing import Any

_OLD = re.compile(r"output\.([1-9][0-9]*)\.scene")
# the `[[output.screens]]` entry's launch key: before, today
OLD_KEY, KEY = "scene", "picture"


def rename(x: Any) -> Any:
    """A param id (or `param:<id>` source) in today's form:
    `output.2.scene` → `output.2.picture`; anything else as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    m = _OLD.fullmatch(x)
    return f"output.{m.group(1)}.{KEY}" if m else x
