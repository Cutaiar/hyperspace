"""A bare parameter registry over the real controls, built in a given home."""

from types import SimpleNamespace

from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.view import ViewState


def make(tmp_path):
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    view = ViewState()
    lib = Library(tmp_path)
    project = lib.install
    reg = build_registry(view, control, audio, project)
    lib.attach(reg)
    return reg, view, control, audio, project
