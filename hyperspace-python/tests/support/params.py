"""Helper for building a full parameter registry, with the faces pattern node
and an instancing node."""


from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry, declare_nodes
from hyperspace.view import PATTERN, ViewState
from support.analyzer import engine


def make(tmp_path):
    audio, _ = engine()
    control = Control(audio)
    view = ViewState()
    lib = Library(tmp_path)
    project = lib.meta_state
    reg = build_registry(view, control, audio, project)
    declare_nodes(reg, "pattern", [PATTERN])
    declare_nodes(reg, "instances", ["instances.1"])
    lib.attach(reg)
    return reg, view, control, audio, project
