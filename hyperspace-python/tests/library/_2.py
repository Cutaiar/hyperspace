"""Library rigs the library tests of this batch share: a library over a tmp home with
the registry attached and a loader, the same over a machine home apart, and the trash
listing."""

from types import SimpleNamespace

from conftest import opened_last

from hyperspace import library
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router
from hyperspace.view import ViewState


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


def make_shared(root, machine=None):
    """A library at `root` with this Mac's machine home `machine` apart from it."""
    chain = Analyzer(Analyser())
    control = Control(chain)
    view = ViewState()
    lib = Library(root, machine=machine, period=0.0)
    reg = build_registry(view, control, SimpleNamespace(chain=chain), lib.install)
    lib.attach(reg)
    loaded_patch = LoadedPatch(lib, reg, Router(reg, Bindings()))
    return SimpleNamespace(lib=lib, reg=reg, loaded_patch=loaded_patch, chain=chain)


def files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def trash(home, group) -> list:
    # a group's patches sit under patches/<group>/, and so in the trash
    d = home / library.TRASH / (group if group in ("loadable", "installs", "patches")
                                else f"patches/{group}")
    return sorted(d.iterdir()) if d.is_dir() else []
