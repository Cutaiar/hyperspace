"""What a restore puts back: only what differs, rows with their runtime state, macros,
modifiers and banks, its own follow-ups absorbed, the dive kept."""

from types import SimpleNamespace

import pytest
from support.loadable import put
from support.undo import DT, boot, cc, frames, labels, settle

from hyperspace import app, geometry, undo
from hyperspace.library import LOADABLE
from hyperspace.routing import Binding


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
    reg["view.bright"].step(5)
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
    table.set_desk([*table.desk(), Binding("cc:5:99", "view.bright", "abs", pickup=True)],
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
    table.set_macros({"macro.1": {"subs": [{"base": "view.bright", "from": 0.0, "to": 1.0}]}},
                     reg)
    settle(rig)
    bright, knob = reg["view.bright"], reg["macro.1"]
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


@pytest.mark.parametrize(("strip_steps", "scene_to", "saved_as"), [(6, 4, None), (4, 3, "Mine")])
def test_a_scene_pick_undoes_as_one_meta_step_with_its_strips_and_band_preset_name(
        rig, strip_steps, scene_to, saved_as):
    """`scene.select`'s setter lands a whole scene; the watcher makes it one meta step,
    and the restore's second pass puts the strips back, edited ones included, and the
    name of the band preset the strips were on (`Marks.mend`), so Save cannot write a
    user loadable patch's look under a factory scene's name. A slider undone after a
    save-as stays on the new name."""
    reg, lib, meta = rig.reg, rig.lib, rig.meta_undo
    reg["band.1.thr"].step(strip_steps)                # a strip off its scene
    if saved_as:
        lib.save_as("band", saved_as)                  # scene 0's strips, edited, under a name
    settle(rig)
    if saved_as:
        meta.clear()
    before = 0 if saved_as else 1
    band = reg.snapshot("band")
    scene, cur = reg["scene.select"].base, lib.current("band")
    reg["scene.select"].set(scene_to)
    settle(rig)
    assert len(meta.stack) == before + 1 and reg.snapshot("band") != band
    assert lib.current("band") != cur
    assert meta.undo()
    assert reg["scene.select"].base == scene and reg.snapshot("band") == band
    assert lib.current("band") == cur and lib.is_dirty("band") == (saved_as is None)
    if saved_as:
        assert cur == saved_as and scene == 0
    assert meta.redo() and reg["scene.select"].base == scene_to
    assert reg.snapshot("band") != band and not lib.is_dirty("band")
    assert lib.current("band") != cur
    assert meta.undo() and lib.current("band") == cur
    # a slider, then a save-as, then undo: the value goes back, the name stays
    frames(rig, 3)
    reg["view.bright"].step(3)
    settle(rig)
    rig.loaded_patch.save_as("LATER")
    settle(rig)
    assert rig.undo.undo() and lib.current(LOADABLE) == "LATER"


def _dive_rig(tmp_path):
    """A rig on the Menger sponge with its dive reset."""
    r = boot(tmp_path / "home")
    r.reg["view.shape"].set(geometry.shape_index("Menger sponge"))
    r.view.dive.reset()
    settle(r)
    return r


def _run(r, n: int) -> None:
    """`n` frames in app.frame's order, the dive's step last."""
    for _ in range(n):
        frames(r)
        app._space(SimpleNamespace(view=r.view, world=None), r.reg)
        r.view.reroot(r.reg, None, DT)


def test_an_undo_under_a_running_dive_keeps_the_follow_moves(tmp_path):
    """A running dive writes camera.zoom and camera.pan through `Param.follow`: no step.
    Undoing the user's edit takes back that edit only and keeps the dive where it has got
    to; across a load the camera's bases go back exactly."""
    r = _dive_rig(tmp_path)
    reg = r.reg
    reg["view.frac_dive"].set(1.0)
    _run(r, 60)
    n = len(r.undo.stack)
    zoom0 = reg["camera.zoom"].base
    _run(r, 120)
    assert len(r.view.dive.path) >= 2 and reg["camera.zoom"].base != zoom0
    assert len(r.undo.stack) == n and r.undo._open is None      # the dive made no step
    detail = reg["view.frac_detail"]
    d0 = detail.base
    detail.set(d0 + 0.3)
    _run(r, 60)
    assert len(r.undo.stack) == n + 1
    path, zoom = list(r.view.dive.path), r.view.zoom
    assert r.undo.undo()
    assert detail.base == pytest.approx(d0)
    assert r.view.dive.path == path and r.view.zoom == pytest.approx(zoom)   # no yank back
    _run(r, 30)
    assert len(r.view.dive.path) > len(path)
    assert len(r.undo.stack) == n

    # across a load: the bases go back as they were, not with the dive's moves in them
    reg["view.frac_dive"].set(0.0)
    reg["view.shape"].set(geometry.shape_index("Tesseract"))
    reg["camera.zoom"].set(1.0)
    reg["camera.pan.x"].set(0.0)
    settle(r)
    base_zoom, base_pan = reg["camera.zoom"].base, reg["camera.pan.x"].base
    put(r.home, "Sponge", values={"view.shape": geometry.shape_index("Menger sponge"),
                                  "camera.zoom": 1.0},
        fractal={"detail": 1.0, "far": 0.0, "near": 0.0, "dive": 1.0})
    r.loaded_patch.load("Sponge")
    _run(r, 180)
    assert len(r.view.dive.path) >= 2
    assert r.undo.undo()
    assert reg["view.shape"].base == geometry.shape_index("Tesseract")
    assert reg["camera.zoom"].base == pytest.approx(base_zoom)
    assert reg["camera.pan.x"].base == pytest.approx(base_pan, abs=1e-12)

