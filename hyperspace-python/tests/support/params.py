"""Helper for building a full parameter registry, with the faces pattern node
and an instancing node."""

from types import SimpleNamespace

from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry, declare_nodes
from hyperspace.view import PATTERN, ViewState


def make(tmp_path):
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    view = ViewState()
    lib = Library(tmp_path)
    project = lib.install
    reg = build_registry(view, control, audio, project)
    declare_nodes(reg, "pattern", [PATTERN])
    declare_nodes(reg, "instances", ["instances.1"])
    lib.attach(reg)
    return reg, view, control, audio, project
