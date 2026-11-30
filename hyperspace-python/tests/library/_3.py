"""Library rigs the library tests of this batch share: a library over a tmp home with
the registry attached and a loader, the band presets of the user's, a bumped mtime for
the file watch, and the trash listing."""

import json
import os
from types import SimpleNamespace

from conftest import opened_last

from hyperspace import library
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import SCENES_DIR, Control
from hyperspace.library import Library, scene_doc, slug
from hyperspace.loadable import LoadedPatch
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router
from hyperspace.view import ViewState

_clock = [1_000_000_000.0]


def make(home, show: str | None = None):
    """A library over `home`, the registry attached and a loader: the home
    opens `show` last when one is named, else whatever it marks."""
    if show:
        opened_last(home, show)
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    view = ViewState()
    lib = Library(home, period=0.0)
    reg = build_registry(view, control, audio, lib.install)
    lib.attach(reg)
    loaded_patch = LoadedPatch(lib, reg, Router(reg, Bindings()))
    return SimpleNamespace(lib=lib, reg=reg, view=view, control=control, chain=chain,
                           loaded_patch=loaded_patch)


def band(home, *names: str) -> None:
    """The band scenes `names` as band presets of the user's in `home`."""
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    for name in names:
        doc = scene_doc(SCENES_DIR / f"{slug(name)}.json")
        (home / "patches" / "band" / f"{slug(name)}.json").write_text(json.dumps(doc))


def touch(path):
    """Bump a file's mtime past anything the watcher has seen."""
    _clock[0] += 2
    os.utime(path, (_clock[0], _clock[0]))


def edit(path, fn):
    doc = json.loads(path.read_text())
    fn(doc)
    path.write_text(json.dumps(doc))
    touch(path)


def trash(home, group) -> list:
    # a group's patches sit under patches/<group>/, and so in the trash
    d = home / library.TRASH / (group if group in ("loadable", "installs", "patches")
                                else f"patches/{group}")
    return sorted(d.iterdir()) if d.is_dir() else []
