"""tools/app_driver.py script: GRAPH's patch picker in the real app — the
library given the repo's mosh and band patches (some with thumbnails, some
without), the picker opened as the canvas menu's **spawn…** opens it, in both
layouts, a search, a hovered tile, and a click spawning the patch.

    uv run python tools/app_driver.py tools/drive_patch_picker.py --out /tmp/patch_picker

The frames worth a look are named in ``<out>/marks.json`` (written when
``PATCH_PICKER_MARKS`` names a file).
"""

import json
import os
import shutil
from pathlib import Path

from hyperspace import ui_graph
from hyperspace import ui_patch_picker as pick
from hyperspace.library import PATCHES

ROOT = Path(__file__).resolve().parents[1]
MARKS: dict[str, int] = {}


def _mark(name: str) -> None:
    MARKS[name] = _mark.n
    path = os.environ.get("PATCH_PICKER_MARKS")
    if path:
        with open(path, "w") as f:
            json.dump(MARKS, f)


_mark.n = 0


def _wait(k):
    for _ in range(k):
        _mark.n += 1
        yield


def _stock(home: Path) -> None:
    out = home / PATCHES
    out.mkdir(parents=True, exist_ok=True)
    for f in sorted((ROOT / "spawnable" / "mosh").glob("*.json")):
        shutil.copy(f, out / f.name)
    base = json.loads((ROOT / "spawnable" / "mosh" / "mosh-melt.json").read_text())
    for name, ports in (("kick analyzers", [{"id": "out", "type": "value", "from": "delay.1", "was": "k"}]),
                        ("scene source", [{"id": "out", "type": "image", "from": "mosh.1.slot.1", "was": "output.all.image"}]),
                        ("pulse to picture", [{"id": "in", "type": "value", "to": "composite.1.under", "was": "scene"},
                                              {"id": "out", "type": "image", "from": "mosh.1.slot.1", "was": "output.all.image"}])):
        doc = {**base, "name": name, "note": f"{name}: a stand-in with other ports.", "ports": ports}
        (out / f"{name.replace(' ', '-')}.json").write_text(json.dumps(doc))


def script(d, panel):
    st = ui_graph._state(panel)
    _mark.n = 20
    _stock(panel.library.home)
    yield from d.park()
    yield from _wait(150)               # the library's poll sees the files
    pick.open_picker(st, (600.0, 360.0))
    yield from _wait(40)
    _mark("gallery")
    yield from d.move(pick.TILE.format("mosh-melt"), frames=1)
    yield from _wait(6)
    _mark("hover")
    yield from d.click(pick.LAYOUT.format("list"))
    yield from _wait(8)
    _mark("list")
    st[pick.KEY].setdefault("revealed", set()).add("mosh-blocks")     # one row's note open
    yield from _wait(8)
    _mark("revealed")
