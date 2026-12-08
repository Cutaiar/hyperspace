"""An analyzer node's bands on its deck's undo stack: a band added, removed or
moved is a step there, band values go back onto the layout they were taken on,
and a band preset load undoes whole. None of it is the meta controller's or the
other deck's."""

import json

import pytest
from support.analyzer import hold
from support.meta_controller import _pointed
from support.undo import boot, frames

from hyperspace import patches, undo
from hyperspace.params import ANALYZER_NODE_GROUP

SETTLE = 3


@pytest.fixture()
def rig(tmp_path):
    """Deck 1, on air, holding analyzer node ``analyzer`` (`node`, its `chain`);
    deck 2 beside it (`two`)."""
    x = _pointed(boot(tmp_path / "home"))
    r = x.r
    (r.node,) = hold(r.deck)
    r.chain, r.two = r.node.chain, x.two
    go(r)
    r.undo.clear()
    return r


def go(r) -> None:
    """Frames past the settle time, every stack ticked."""
    for _ in range(SETTLE):
        frames(r)
        r.t += undo.SETTLE_S
        r.meta_undo.tick(r.t)
        r.undo.tick(r.t)
        r.two.undo.tick(r.t)


def mine(r):
    return r.undo


def test_a_band_add_remove_or_move_is_a_step_on_its_decks_stack(rig):
    control, chain, meta = rig.control, rig.chain, rig.meta_undo
    layout = chain.layout()
    i = control.add_band()
    go(rig)
    assert chain.n == 7 and len(mine(rig).stack) == 1
    control.move_band(0, 3)
    go(rig)
    assert chain.band_names[3] == "sub" and len(mine(rig).stack) == 2
    control.remove_band(i)
    go(rig)
    assert chain.n == 6 and len(mine(rig).stack) == 3
    assert meta.stack == [] and rig.two.undo.stack == []
    assert mine(rig).undo() and chain.n == 7
    assert mine(rig).undo() and chain.band_names[0] == "sub"
    assert mine(rig).undo() and chain.n == 6 and chain.layout() == layout
    go(rig)
    # …and an edit after it is a step on the same stack
    rig.reg["band.analyzer.2.thr"].step(3)
    go(rig)
    assert len(mine(rig).stack) == 1 and meta.stack == [] and rig.two.undo.stack == []


def test_band_values_go_back_onto_the_layout_they_were_taken_on(rig):
    reg, control, meta = rig.reg, rig.control, rig.meta_undo
    i = control.add_band()
    go(rig)
    mine(rig).clear()
    seven = rig.chain.layout()
    thr, gain = reg[f"band.analyzer.{i}.thr"], reg["band.analyzer.gain"]
    was = (thr.base, gain.base)
    thr.step(5)
    gain.step(5)                                       # the same frame: one gesture
    go(rig)
    assert len(mine(rig).stack) == 1
    control.remove_band(i)                             # the band the values were taken on
    go(rig)
    assert rig.chain.n == 6 and "band.analyzer.6.thr" not in reg
    assert mine(rig).undo() and rig.chain.layout() == seven   # the band first, tuned…
    assert reg[f"band.analyzer.{i}.thr"].base != was[0] and reg["band.analyzer.gain"].base != was[1]
    assert mine(rig).undo()                            # …then the values, onto their layout
    assert (reg[f"band.analyzer.{i}.thr"].base, reg["band.analyzer.gain"].base) == was
    assert rig.chain.layout() == seven and meta.stack == []


def three_bands(home) -> None:
    """A user band preset on another layout: three bands, its own strips."""
    doc = {"schema": patches.SCHEMA, "group": "band", "name": "THREE",
           "layout": {"bands": [{"f": 80.0, "q": 1.0, "curve": "rect", "name": "LO"},
                                {"f": 900.0, "q": 1.2, "curve": "rect", "name": "MD"},
                                {"f": 7000.0, "q": 0.8, "curve": "rect", "name": "HI"}]},
           "values": {"band.0.thr": 0.3, "band.2.post": 0.5}}
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    (home / "patches" / "band" / "three.json").write_text(json.dumps(doc))


def test_a_band_preset_load_with_a_layout_undoes_whole(rig):
    """A load that brings its own layout is one step on the node's deck's stack,
    and undoing it puts the layout back first, then the strips."""
    reg, lib, chain, control = rig.reg, rig.lib, rig.chain, rig.control
    curve = chain.layout()["bands"][0]["curve"]
    three_bands(rig.home)
    doc = json.loads((rig.home / "patches" / "band" / "three.json").read_text())
    for row in doc["layout"]["bands"]:
        row["curve"] = curve
    (rig.home / "patches" / "band" / "three.json").write_text(json.dumps(doc))
    lib.poll(now=1e9)
    reg["band.analyzer.4.thr"].step(5)
    go(rig)
    layout, band = chain.layout(), reg.snapshot(ANALYZER_NODE_GROUP)
    assert chain.n == 6 and len(mine(rig).stack) == 1
    assert control.load_preset("THREE")
    go(rig)
    assert chain.n == 3 and "band.analyzer.4.thr" not in reg and len(mine(rig).stack) == 2
    assert reg["band.analyzer.0.thr"].base == 0.3 and reg["band.analyzer.2.post"].base == 0.5
    assert mine(rig).undo()
    assert chain.n == 6 and chain.layout() == layout and reg.snapshot(ANALYZER_NODE_GROUP) == band
    assert mine(rig).redo()
    assert chain.n == 3 and reg["band.analyzer.0.thr"].base == 0.3
    assert mine(rig).undo() and mine(rig).undo()       # …and the strip edit before it
    assert chain.n == 6 and reg.snapshot(ANALYZER_NODE_GROUP) != band and mine(rig).stack == []
    assert rig.meta_undo.stack == [] and rig.two.undo.stack == []   # no other stack's
