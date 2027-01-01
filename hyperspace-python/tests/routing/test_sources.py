"""The shared sources: the address grammar, how an address resolves, and each deck's
own layer and clock over the one `Sources`."""

# ruff: noqa: F811

import numpy as np
import pytest
from support.analyzer import feed
from support.paired_axes import ScriptedPad, clear_pad_rows
from support.paired_axes import rig as pad_rig  # noqa: F401
from support.presses import deliver
from support.routing import rig

from hyperspace import tempo
from hyperspace.bands import CEIL
from hyperspace.pads import lanes
from hyperspace.params import Registry
from hyperspace.routing import SCHEMA, Binding, Bindings, Router, Sources
from hyperspace.routing_sources import Layered

from ._4 import TwoPadsPad


def _pair():
    """Two routers over one `Sources`, each over its own registry and table."""
    src = Sources()
    a = Router(Registry(), Bindings([]), sources=src)
    b = Router(Registry(), Bindings([]), sources=src)
    return src, a, b


def test_the_source_grammar_parses_channels_numbers_and_performers():
    b = Binding("cc:*:16", "shape.1.bright", "abs")
    assert (b.scheme, b.kind, b.channel, b.number, b.is_midi) == ("cc", "cc", None, 16, True)
    assert b.matches("cc", 5, 16) and not b.matches("cc", 5, 17) and not b.matches("note", 5, 16)
    n = Binding("note:3:48", "shape.1.faces", "toggle")
    assert (n.channel, n.number) == (3, 48)
    assert n.matches("note", 3, 48) and not n.matches("note", 2, 48)
    pw = Binding("pitch:2", "shape.1.orientation.x", "abs")
    assert (pw.kind, pw.channel, pw.number) == ("pitch", 2, 0) and pw.matches("pitch", 2, 99)
    assert Binding.midi_source("cc", None, 7) == "cc:*:7"
    assert Binding.midi_source("pitch", 1) == "pitch:1"
    lane = Binding("lane@analyzer:12", "shape.1.bright", "push", -0.3)
    assert (lane.scheme, lane.index, lane.kind, lane.is_midi) == ("lane", 12, None, False)
    assert Binding("key:F1", "x").index == -1
    assert Binding("hand:7", "x", "position").is_performer
    assert not Binding("hand:7", "x", "position", enabled=False).is_performer
    assert not Binding("cc:0:7", "x", "abs").is_performer


def test_a_source_qualified_with_the_primarys_own_role_reads_the_bare_lanes(tmp_path):
    """`pad@pad:S` (the primary named) fires on the primary pad, and `axis@pad:LX`
    reads the primary's lanes, on the router whose table's primary it is."""
    from hyperspace import gamepad as gp

    r = rig(tmp_path=tmp_path, full=True)
    table = Bindings([Binding("pad@pad:S", "shape.1.faces", "toggle"),
                      Binding("axis@pad:RT", "instances.1.amplitude", "position", 1.0)])
    table.primaries = {"axis": "pad", "pad": "pad", "hat": "pad"}
    router = Router(r.reg, table)
    one, two = TwoPadsPad(), TwoPadsPad()
    faces = r.reg["shape.1.faces"].value
    two.hits = {gp.A}
    deliver(router, two, now=0.0, role="p2")
    assert r.reg["shape.1.faces"].value == faces             # not the second pad's
    one.hits = {gp.A}
    deliver(router, one, now=0.0)
    assert r.reg["shape.1.faces"].value != faces
    assert router.lane("axis@pad:RT") == ("axis", 5)
    assert router.claimed("axis") == {5}
    router.modulate()
    r.reg.apply()
    amp = r.reg["instances.1.amplitude"]
    assert amp.value == pytest.approx(amp.hi)             # TwoPadsPad's RT is all the way

    # two routers over one `Sources`, two tables with different primaries: two answers
    src, a, b = _pair()
    src.names["axis"] = {"RT": 5}
    a.table.primaries = {"axis": "pad"}
    b.table.primaries = {"axis": "p2"}
    assert a.lane("axis@pad:RT") == ("axis", 5)
    assert b.lane("axis@pad:RT") == ("axis@pad", -1)     # another pad's, unpublished
    b.table.primaries = {"axis": "pad"}                  # a new dict: resolved again
    assert b.lane("axis@pad:RT") == ("axis", 5)
    assert not hasattr(src, "table")


def test_two_decks_read_one_shared_lane_and_keep_their_own_rows(pad_rig):
    """The lanes are the source's, the rows the deck's. A free pair one deck's row
    names shifts no lane another deck reads, and a press acts only on the table whose
    router the pad was handed to."""
    rig = pad_rig
    src = Sources()
    clear_pad_rows(rig.table)
    p = rig.reg["shape.1.speed"]
    other_table = Bindings.from_json({"schema": SCHEMA, "bindings": []})
    deck_a = Router(rig.reg, rig.table, sources=src)
    deck_b = Router(rig.reg, other_table, sources=src)
    other_table.add(Binding("pair:hat.N/hat.S", p.id, "step", 1.0))
    pad = ScriptedPad()
    pad.frame()
    deliver(deck_a, pad, 0.0)
    natural = deck_b.lane("pair:hat.N/hat.S")
    assert deck_a.lane("pair:S/W")[1] >= 0
    assert deck_b.lane("pair:hat.N/hat.S") == natural
    was = p.position()
    pad.frame(hat=lanes.HAT_UP)
    deliver(deck_a, pad, 0.1)
    assert p.position() == was
    assert src.feeds["pair"][natural[1]] == 1.0


def test_a_layered_view_hides_shared_schemes_on_read_and_writes_through():
    shared = {"axis": 1, "lane": 2}
    v = Layered({}, shared, frozenset({"axis"}))
    assert v.get("axis") is None and "axis" not in v and "lane" in v
    assert list(v) == ["lane"] and len(v) == 1
    with pytest.raises(KeyError):
        v["axis"]
    v["axis"] = 3
    assert shared["axis"] == 3

    # the inherited ones read first, so a hidden scheme stays, or is overwritten
    shared = {"axis": 1}
    v = Layered({}, shared, frozenset({"axis"}))
    assert v.setdefault("axis", 9) == 1 and shared["axis"] == 1
    assert v.pop("axis", None) == 1 and "axis" not in shared
    assert v.pop("axis", None) is None
    with pytest.raises(KeyError):
        v.pop("axis")
    own = {}
    w = Layered(own, shared)
    assert w.setdefault("lfo", 5) == 5 and own == {"lfo": 5} and "lfo" not in shared
    assert w.pop("lfo") == 5 and not own


def test_a_decks_modifier_lanes_are_its_own():
    src, a, b = _pair()
    a.table.add_modifier("scale", ["lane@analyzer:0"], a.reg, mul=2.0)
    chain = np.array([0.2 * CEIL, 0.0])
    feed(a, chain)
    a.modulate()
    vec, labels = a.feeds["mod"], a.labels["mod"]
    assert vec[1] == pytest.approx(0.4) and labels == ["", "1 scale"]
    feed(b, chain)
    b.modulate()
    assert "mod" not in src.feeds and "mod" not in src.labels
    assert "mod" not in b.feeds and a.feeds["mod"] is vec and a.labels["mod"] is labels
    assert a.rests["mod"] == [0.0, 0.0]
    a.table.remove_modifier("mod.1", a.reg)
    feed(a, chain)
    a.modulate()
    assert "mod" not in a.feeds and "mod" not in a.labels


def test_one_clock_for_every_router_over_the_sources():
    from hyperspace import lfo

    src, a, b = _pair()
    c = tempo.Clock()
    a.use_lfos(lfo.LFOs(), c)
    assert src.clock is c and a.clock is c and b.clock is c
    b.use_lfos(lfo.LFOs(), c)
    with pytest.raises(ValueError, match="one clock"):
        b.use_bank(lfo.LFOs(), tempo.Clock())
    assert src.clock is c
