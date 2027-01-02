"""What a restore puts back: only what differs, rows with their runtime state, macros,
modifiers and banks, its own follow-ups absorbed, the dive kept."""

from types import SimpleNamespace

import pytest
from support import band_presets
from support.loadable import put
from support.undo import DT, boot, cc, frames, labels, settle

from hyperspace import app, geometry, undo
from hyperspace.deck import DeviceStacks
from hyperspace.library import LOADABLE
from hyperspace.routing import Binding
from hyperspace.view import shape_of


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def test_undoing_a_slider_does_not_rerun_a_load(rig):
    """Undoing one slider is one `Param.set`: `desk_serial`, the layer
    that is up, a caught fader and an LFO's running phase are as they
    were: the faders keep their catch."""
    table, reg = rig.table, rig.reg
    rig.lfos.add(1)
    fader = next(b for b in table.active()
                 if b.kind == "cc" and b.op == "abs" and b.feedback != "ring" and b.pickup)
    rig.inp.queue.append(cc(fader.number, round(reg[fader.target].norm * 127),
                            fader.channel or 0))
    frames(rig)
    assert fader.caught
    table.set_layer("global")
    settle(rig)
    rig.undo.clear()
    reg["shape.1.bright"].step(5)
    settle(rig)
    osc = rig.lfos.lfos[0]
    before = (table.desk_serial, table.layer, table.layer_serial, fader.caught, osc.acc,
              osc.x, [id(b) for b in table.bindings])
    assert rig.undo.undo()
    assert (table.desk_serial, table.layer, table.layer_serial, fader.caught, osc.acc,
            osc.x, [id(b) for b in table.bindings]) == before
    x = osc.x
    frames(rig, 3)
    assert fader.caught and osc.x != x                 # still caught; the LFO ran on


def test_a_row_undo_brings_back_picks_up_afresh(rig):
    """A desk row removed and restored is a new row: its runtime state (a
    fader's catch, its last reading) starts over, while the rows that
    never left keep theirs."""
    table = rig.table
    table.set_desk([*table.desk(), Binding("cc:5:99", "shape.1.bright", "abs", pickup=True)],
                   load=False)
    settle(rig)
    rig.undo.clear()
    row = next(b for b in table.desk() if b.source == "cc:5:99")
    other = table.desk()[0]
    row.caught, row.last_hw, other.caught = True, 0.9, True
    undo.push("unmap")
    table.remove(row)
    settle(rig)
    assert rig.undo.undo()
    back = next(b for b in table.desk() if b.source == "cc:5:99")
    assert back is not row and (back.caught, back.last_hw, back.last_out) == (False, None, None)
    assert next(b for b in table.desk() if b.source == other.source).caught


def test_the_macros_do_not_re_land_after_an_undo(rig):
    """`Router.sync_macros`: a restore puts the macro's base and its
    subscriber's base back itself; `follow_macros` must not then write
    the subscriber over the value restored."""
    reg, table = rig.reg, rig.table
    table.set_macros({"macro.1": {"subs": [{"base": "shape.1.bright", "from": 0.0, "to": 1.0}]}},
                     reg)
    settle(rig)
    bright, knob = reg["shape.1.bright"], reg["macro.1"]
    bright.set_norm(0.9)                               # off where the macro put it
    settle(rig)
    rig.undo.clear()
    was = (knob.base, bright.base)
    knob.set_norm(0.25)                                # the knob: its subscriber follows
    settle(rig)
    assert bright.norm == pytest.approx(0.25) and len(rig.undo.stack) == 1
    assert rig.undo.undo()
    assert (knob.base, bright.base) == was
    frames(rig, 10)
    assert (knob.base, bright.base) == was and rig.undo.stack == []
    # a subscriber edited on the page, undone: the macros come back too
    table.macros["macro.1"].subs[0].hi = 0.5
    table.macros_serial += 1
    settle(rig)
    assert labels(rig) and table.macros["macro.1"].subs[0].hi == 0.5
    rig.undo.undo()
    frames(rig, 5)
    assert table.macros["macro.1"].subs[0].hi == 1.0 and (knob.base, bright.base) == was


def test_a_band_preset_opened_from_the_desk_undoes_as_one_step_with_its_strips_and_name(rig):
    """`band.preset` loads a band preset whole onto the analyzer the desk controls,
    one step on that analyzer's own stack; undo puts back the strips, edited ones
    included, and the name of the band preset they were on."""
    reg, control = rig.reg, rig.control
    devices = DeviceStacks(rig.deck.meta_reg, rig.audio, rig.control)

    def go():
        for _ in range(3):
            frames(rig)
            rig.t += undo.SETTLE_S
            devices.tick(rig.t)

    try:
        go()
        band_presets.seed(rig.home, "Balanced", "Bass Engine")
        assert control.load_preset("Balanced")
        reg["band.analyzer.1.thr"].step(4)             # a strip off its preset
        control.save_preset("Mine")
        go()
        mine = devices.stacks["analyzer"]
        mine.clear()
        band = reg.snapshot("analyzer")
        reg["band.preset"].set(control.preset_names().index("Bass Engine"))
        go()
        assert len(mine.stack) == 1 and control.current["analyzer"] == "Bass Engine"
        assert reg.snapshot("analyzer") != band
        assert rig.meta_undo.stack == [] and rig.undo.stack == []
        assert mine.undo()
        assert reg.snapshot("analyzer") == band
        assert control.current["analyzer"] == "Mine" and not control.moved("analyzer")
        assert mine.redo() and control.current["analyzer"] == "Bass Engine"
        assert reg.snapshot("analyzer") != band and not control.moved("analyzer")
    finally:
        for role in list(devices.stacks):
            undo.install_device(role, None)


def test_a_slider_undone_after_a_save_as_keeps_the_new_name(rig):
    lib = rig.lib
    reg = rig.reg
    # a slider, then a save-as, then undo: the value goes back, the name stays
    frames(rig, 3)
    reg["shape.1.bright"].step(3)
    settle(rig)
    rig.loaded_patch.save_as("LATER")
    settle(rig)
    assert rig.undo.undo() and lib.current(LOADABLE) == "LATER"


def _dive_rig(tmp_path):
    """A rig on the Menger sponge with its dive reset."""
    r = boot(tmp_path / "home")
    r.reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
    shape_of(r.view).dive.reset()
    settle(r)
    return r


def _run(r, n: int) -> None:
    """`n` frames in app.frame's order, the dive's step last."""
    for _ in range(n):
        frames(r)
        app._space(SimpleNamespace(view=r.view, world=None), r.reg)
        shape_of(r.view).reroot(r.reg, None, DT, sid="shape.1")


def test_an_undo_under_a_running_dive_keeps_the_follow_moves(tmp_path):
    """A running dive writes shape.1.scale and camera.pan through `Param.follow`: no step.
    Undoing the user's edit takes back that edit only and keeps the dive where it has got
    to; across a load the camera's bases go back exactly."""
    r = _dive_rig(tmp_path)
    reg = r.reg
    reg["shape.1.frac_dive"].set(1.0)
    _run(r, 60)
    n = len(r.undo.stack)
    zoom0 = reg["shape.1.scale"].base
    _run(r, 120)
    assert len(shape_of(r.view).dive.path) >= 2 and reg["shape.1.scale"].base != zoom0
    assert len(r.undo.stack) == n and r.undo._open is None      # the dive made no step
    detail = reg["shape.1.frac_detail"]
    d0 = detail.base
    detail.set(d0 + 0.3)
    _run(r, 60)
    assert len(r.undo.stack) == n + 1
    path, zoom = list(shape_of(r.view).dive.path), shape_of(r.view).zoom
    assert r.undo.undo()
    assert detail.base == pytest.approx(d0)
    assert shape_of(r.view).dive.path == path and shape_of(r.view).zoom == pytest.approx(zoom)   # no yank back
    _run(r, 30)
    assert len(shape_of(r.view).dive.path) > len(path)
    assert len(r.undo.stack) == n

    # across a load: the bases go back as they were, not with the dive's moves in them
    reg["shape.1.frac_dive"].set(0.0)
    reg["shape.1.form"].set(geometry.shape_index("Tesseract"))
    reg["shape.1.scale"].set(1.0)
    reg["shape.1.position.x"].set(0.0)
    settle(r)
    base_zoom, base_pan = reg["shape.1.scale"].base, reg["shape.1.position.x"].base
    put(r.home, "Sponge", values={"shape.1.form": geometry.shape_index("Menger sponge"),
                                  "shape.1.scale": 1.0},
        state={"shape.1": {"fractal": {"detail": 1.0, "far": 0.0, "near": 0.0, "dive": 1.0}}})
    r.loaded_patch.load("Sponge")
    _run(r, 180)
    assert len(shape_of(r.view).dive.path) >= 2
    assert r.undo.undo()
    assert reg["shape.1.form"].base == geometry.shape_index("Tesseract")
    assert reg["shape.1.scale"].base == pytest.approx(base_zoom)
    assert reg["shape.1.position.x"].base == pytest.approx(base_pan, abs=1e-12)



def test_a_macro_range_turned_and_flipped_undoes_a_step_at_a_time(rig):
    """A range is the macros' document: its knob and its pair are each a step,
    and the params follow what an undo puts back."""
    reg, table = rig.reg, rig.table
    table.set_macros({"macro.1": {"subs": [{"base": "shape.1.bright", "from": 0.0, "to": 1.0}]}},
                     reg)
    settle(rig)
    rig.undo.clear()
    bright = reg["shape.1.bright"]
    was = bright.base
    reg["macro.1.s1.hi"].set(0.5)
    settle(rig)
    turned = bright.base
    assert turned != was and len(rig.undo.stack) == 1
    table.set_sub("macro.1", 0, reg, window=True)
    settle(rig)
    assert len(rig.undo.stack) == 2
    assert rig.undo.undo()
    frames(rig, 5)
    assert not table.macros["macro.1"].subs[0].window and reg["macro.1.s1.hi"].base == 0.5
    assert reg["macro.1.s1.hi"].modulatable
    assert rig.undo.undo()
    frames(rig, 5)
    assert reg["macro.1.s1.hi"].base == 1.0 and bright.base == was
