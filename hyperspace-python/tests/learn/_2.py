"""Helpers the route-table and one-axis learn tests share."""

from types import SimpleNamespace as NS

import pytest

from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.learn import Learn
from hyperspace.library import Library
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.params import build_registry, declare_nodes
from hyperspace.render import ViewState
from hyperspace.routing import Binding, Bindings, Router


@pytest.fixture()
def rig(tmp_path):
    chain = Analyzer(Analyser())
    control = Control(chain)
    lib = Library(tmp_path)
    reg = build_registry(ViewState(), control, NS(chain=chain), lib.install)
    declare_nodes(reg, "instances", ["instances.1"])   # the shape's copies' node
    table = Bindings.load(tmp_path / "bindings.json")
    return NS(reg=reg, control=control, table=table, learn=Learn(reg, table))


def played(rig, u: float, rest: float, lane: int = 3) -> None:
    """One frame of the modulation pass with the hand lane `lane` reading
    `u` and resting at `rest`, as the hands adapter publishes them."""
    router = Router(rig.reg, rig.table)
    vec, rests = [float("nan")] * 8, [0.0] * 8
    vec[lane], rests[lane] = u, rest
    router.feed("hand", vec)
    router.rests["hand"] = rests
    router.modulate()
    rig.reg.apply()


def learned(rig, pid: str, source: str = "hand:3", **kw) -> Binding:
    """A completed learn's row, with its default feel checked and then taken
    off so the tests read the row's arithmetic frame by frame."""
    rig.learn.arm(pid)
    rig.learn.learn_source(source, **kw)
    assert rig.learn.pending is None and not rig.learn.refused
    b = rig.table.owner(pid)
    assert b.motion == DEFAULT_ROUTE_FEEL, pid
    b.motion = None
    return b
