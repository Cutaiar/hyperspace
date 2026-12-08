"""Library rigs the library tests of this batch share: a library over a tmp home with
the registry attached and a loader, the band presets of the user's, a bumped mtime for
the file watch, and the trash listing."""

import json
import os
from types import SimpleNamespace

from built import patch
from conftest import opened_last
from support import band_presets

from hyperspace import library
from hyperspace.audio import AudioEngine
from hyperspace.control import Control
from hyperspace.deck import AnalyzerNodes
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router
from hyperspace.view import ViewState

_clock = [1_000_000_000.0]

# the analyzer node `make(analyzer=True)` loads: id ``analyzer`` on the ``audio`` source
ANALYZER = {"kind": "analyzer", "id": "analyzer", "source": "audio", "taps": [[1, 1.0]]}


def make(home, show: str | None = None, *, analyzer: bool = False):
    """A library over `home`, the registry attached and a loader whose graph
    section runs its analyzer nodes (`deck.AnalyzerNodes`), its lane layer
    the one on air: the home opens `show` last when one is named, else
    whatever it marks. `analyzer`: a loadable patch holding the analyzer node
    ``analyzer`` is loaded, so its ``band.analyzer.*`` are in the registry and
    it is the analyzer the desk controls (`lst`, its `chain`)."""
    if show:
        opened_last(home, show)
    audio = AudioEngine()
    control = Control(audio)
    view = ViewState()
    lib = Library(home, period=0.0)
    reg = build_registry(view, control, audio, lib.install)
    control.library = lib
    lib.attach(reg)
    router = Router(reg, Bindings())
    loaded_patch = LoadedPatch(lib, reg, router)
    loaded_patch.graph.analyzers = AnalyzerNodes(reg, router.lanes, audio)
    audio.on_air = lambda: router.lanes
    lst = None
    if analyzer:
        loaded_patch.load_doc(patch("Bands", graph={"frame": "wired", "nodes": [ANALYZER]}))
        lst = audio.controls()
    return SimpleNamespace(lib=lib, reg=reg, view=view, control=control, audio=audio,
                           lst=lst, chain=None if lst is None else lst.chain,
                           loaded_patch=loaded_patch)


def band(home, *names: str) -> None:
    """The repository's band presets `names` as band presets of the user's in `home`."""
    band_presets.seed(home, *names)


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
