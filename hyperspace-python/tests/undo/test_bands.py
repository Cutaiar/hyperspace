"""The band layout: reshapes are no step, band values go back only onto their layout,
a band preset load undoes whole."""

import json

import pytest
from support.undo import boot, frames, settle

from hyperspace import patches


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def test_a_band_add_remove_or_move_makes_no_step(rig):
    """Tick step 1: the watched ids or the tag changed — not a step (the
    band strip's own 8-second reset undo is untouched beside it)."""
    control, chain, meta = rig.control, rig.chain, rig.meta_undo
    i = control.add_band()
    settle(rig)
    assert chain.n == 7 and meta.stack == [] and rig.undo.stack == []
    control.move_band(0, 3)
    settle(rig)
    assert meta.stack == [] and rig.undo.stack == []
    control.remove_band(i)
    settle(rig)
    assert chain.n == 6 and meta.stack == [] and rig.undo.stack == []
    assert meta.undo() is False
    # …and an edit after it is a step again, on the meta controller's stack
    rig.reg["band.2.thr"].step(3)
    settle(rig)
    assert len(meta.stack) == 1 and rig.undo.stack == []


def test_band_values_go_back_only_onto_the_layout_they_were_taken_on(rig):
    """The tag: after a band is added, an older strip edit is
    left and the rest of that step lands, with a note; with the band
    removed again, it lands. (The meta controller's stack.)"""
    reg, control, meta = rig.reg, rig.control, rig.meta_undo
    thr, gain = reg["band.0.thr"], reg["master.gain"]
    was = (thr.base, gain.base)

    def edit():
        thr.step(5)
        gain.step(5)                                   # the same frame: one gesture
        settle(rig)
        assert len(meta.stack) == 1
        return thr.base

    edited = edit()
    i = control.add_band()
    frames(rig, 3)
    assert meta.undo()
    assert gain.base == was[1]                         # the rest of the step landed
    assert reg["band.0.thr"].base == edited            # the strip was left
    assert "the analyzer's bands have changed: their strips were left" in meta.status
    control.remove_band(i)
    frames(rig, 3)
    # the same again, the band removed before the undo: the layout is the
    # one the step was made on, so the strip lands too
    reg["band.0.thr"].set(was[0])
    settle(rig)
    meta.clear()
    thr = reg["band.0.thr"]
    edit()
    i = control.add_band()
    frames(rig, 3)
    control.remove_band(i)
    frames(rig, 3)
    assert meta.undo() and "bands" not in meta.status
    assert (reg["band.0.thr"].base, gain.base) == was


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
    """`Marks.before`: a load that brings its own layout is one step, and
    undoing it puts the layout back first, then the strips, then the name."""
    reg, lib, chain, meta = rig.reg, rig.lib, rig.chain, rig.meta_undo
    curve = chain.layout()["bands"][0]["curve"]
    three_bands(rig.home)
    doc = json.loads((rig.home / "patches" / "band" / "three.json").read_text())
    for row in doc["layout"]["bands"]:
        row["curve"] = curve
    (rig.home / "patches" / "band" / "three.json").write_text(json.dumps(doc))
    lib.poll(now=1e9)
    reg["band.4.thr"].step(5)
    settle(rig)
    layout, band, cur = chain.layout(), reg.snapshot("band"), lib.current("band")
    assert chain.n == 6
    lib.load("band", "THREE")
    settle(rig)
    assert chain.n == 3 and "band.4.thr" not in reg and meta.stack[-1].label == "analyzer: THREE"
    assert meta.undo() and meta.status == "undid analyzer: THREE"
    assert chain.n == 6 and chain.layout() == layout and reg.snapshot("band") == band
    assert lib.current("band") == cur
    assert meta.redo()
    assert chain.n == 3 and lib.current("band") == "THREE" and not lib.is_dirty("band")
    assert meta.undo() and meta.undo()                 # …and the strip edit before it
    assert chain.n == 6 and reg.snapshot("band") != band and meta.stack == []
    assert rig.undo.stack == []                        # no deck's
