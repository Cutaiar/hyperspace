"""Desk learn: a knob, fader or button bound into the loaded patch, and what
the desk refuses."""

# ruff: noqa: F811

import pytest
from support.loadable import have_instances
from support.midi import rig  # noqa: F401 — the fixture
from support.undo import boot, cc, frames, labels, settle

from hyperspace import apc40, routing
from hyperspace.learn import Learn
from hyperspace.routing import SAVE_PARAM, Binding, Bindings, bindings_path


def test_a_desk_control_learn_binds_one_patch_row_with_no_file_and_no_adapter(tmp_path):
    """The desk learn is the learn object's. A bare `Learn` over a
    table — no MidiIO anywhere — and `learn_control("cc:*:18", apc40)`: a
    patch-layer ring row, the table's `redraw_serial` bumped (an adapter,
    if there is one, redraws), one undo step, no file. The op comes from
    the profile and the param; with no profile, a plain `abs` row in the
    row's own words. The param's old knob lets go, and is named."""
    r = boot(tmp_path / "home")
    have_instances(r)                                        # its copies' count a param
    table = r.table
    lrn = Learn(r.reg, table)                                # not the adapter's
    r.undo.clear()
    assert not lrn.learn_control("cc:*:18", apc40)           # nothing armed: nothing
    on_disk = table.path.read_bytes() if table.path.exists() else None
    serial, desk_serial = table.redraw_serial, table.desk_serial
    lrn.arm("shape.1.depth4", "desk")
    assert lrn.learn_control("cc:*:18", apc40)
    (row,) = [b for b in table.desk() if b.target == "shape.1.depth4"]
    assert (row.source, row.op, row.layer, row.feedback, row.ring) \
        == ("cc:*:18", "abs", "preset", "ring", apc40.RING_VOLUME)
    assert table.redraw_serial > serial and table.desk_serial == desk_serial
    assert lrn.learning is None and not lrn.refused
    # its old knob lets go and is named: D1, the fresh layer's (apc40.SCENE)
    assert lrn.last == "learned shape.1.depth4 ← D3 (device knob 3) (into the patch); D1 let go"
    assert (table.path.read_bytes() if table.path.exists() else None) == on_disk
    settle(r)
    assert labels(r) == ["learn shape.1.depth4"]
    assert r.undo.undo()                                     # back on D1 alone
    assert [b.source for b in table.desk() if b.target == "shape.1.depth4"] == ["cc:*:16"]
    # the param's knob moves to another control: the old one lets go, by glyph
    assert [b.source for b in table.desk() if b.target == "shape.1.bright" and b.kind == "cc"] \
        == ["cc:0:48"]
    lrn.arm("shape.1.bright", "desk")
    assert lrn.learn_control("cc:0:19", apc40)
    assert lrn.last == "learned shape.1.bright ← D4 (device knob 4) (into the patch); K1 let go"
    assert [b.source for b in table.desk() if b.target == "shape.1.bright" and b.kind == "cc"] \
        == ["cc:0:19"]
    # the op: a note is a toggle with an LED, the cue knob is relative, a
    # knob on a trigger is a toggle; no profile is a plain row
    lrn.arm("shape.1.lines", "desk")
    pad = f"note:3:{apc40.N_CLIP[2]}"                        # clip row 3, track 4
    assert lrn.learn_control(pad, apc40)
    row = next(b for b in table.desk() if b.target == "shape.1.lines" and b.source == pad)
    assert (row.op, row.feedback, row.on) == ("toggle", "led", apc40.GREEN)
    lrn.arm("instances.1.count", "desk")
    assert lrn.learn_control(f"cc:0:{apc40.CC_CUE}", apc40)
    assert next(b for b in table.desk() if b.target == "instances.1.count"
                and b.number == apc40.CC_CUE).op == "rel"
    lrn.arm("shape.1.speed", "desk")
    assert lrn.learn_control("cc:0:20")
    row = next(b for b in table.desk() if b.source == "cc:0:20")
    assert (row.target, row.op, row.feedback) == ("shape.1.speed", "abs", None)
    assert lrn.last.startswith("learned shape.1.speed ← MIDI CC 20 ch1 (into the patch)")
    # a learn armed for a hand is not the desk's to complete… by the adapter
    # (`MidiIO._handle` asks `accepts`); an id the registry lacks never lands
    lrn.arm("no.such.param", "desk")
    assert not lrn.learn_control("cc:0:21", apc40) and lrn.learning is None


@pytest.mark.slow
def test_every_learn_road_is_one_undo_step_and_a_held_question_is_none(tmp_path):
    """A learn landing is one undo step, by either adapter: a hand's (the
    axis's other row and the target's old owner go with it, and come back
    whole), the prompt's Replace, and a knob's desk row. Undoing it is a
    restore, not a load: `desk_serial` does not move."""
    r = boot(tmp_path / "home")
    have_instances(r)                                    # the shape's copies: their params there
    reg, table, lrn, u = r.reg, r.table, r.learn, r.undo

    def routes():
        return [b.to_json() for b in table.routes()]

    def desk():
        return [b.to_json() for b in table.desk()]
    table.set_routes([Binding("hand:3", "instances.1.amplitude", "position"),
                      Binding("hand:3", "shape.1.depth4", "push", 0.4, when="hand:14"),
                      Binding("lfo:0", "shape.1.bright", "push", 0.3)])
    settle(r)
    u.clear()
    was = routes()
    # a hand learn: the axis moves to the new param — its old rows go, the
    # position and the push, and one ⌘Z brings both back
    lrn.arm("shape.1.speed")
    lrn.learn_source("hand:3")
    assert table.owner("shape.1.speed").source == "hand:3" and table.owner("instances.1.amplitude") is None
    assert table.owner("shape.1.depth4") is None
    assert lrn.last.endswith("(into the patch; moved from instances.1.amplitude, shape.1.depth4)")
    settle(r)
    assert labels(r) == ["learn shape.1.speed"]
    assert u.undo() and routes() == was and u.status == "undid learn shape.1.speed"
    assert u.redo() and table.owner("shape.1.speed").source == "hand:3"
    assert u.undo() and routes() == was
    # a taken target asks; Replace is the step, and the old owner comes back
    frames(r, 3)
    lrn.arm("shape.1.bright")
    lrn.learn_source("hand:7")
    assert lrn.pending is not None
    settle(r)
    assert u.stack == []                                     # a question changes nothing
    lrn.resolve_pending(True)
    settle(r)
    assert labels(r) == ["learn shape.1.bright"] and table.owner("shape.1.bright").source == "hand:7"
    assert u.undo() and routes() == was
    # the same axis again onto the same param only refreshes the gate: a step too
    frames(r, 3)
    lrn.arm("instances.1.amplitude")
    lrn.learn_source("hand:3", when="hand:18")
    settle(r)
    assert table.owner("instances.1.amplitude").when == "hand:18" and len(u.stack) == 1
    assert u.undo() and routes() == was
    # a knob learn: a desk row of the loadable patch's, taking the control's old row
    frames(r, 3)
    knob = next(b for b in table.desk() if b.kind == "cc" and b.op == "abs")
    target = next(p.id for p in reg if p.group == "view" and p.id != knob.target
                  and not any(b.target == p.id for b in table.midi()))
    before, serial = desk(), table.desk_serial
    lrn.arm(target)
    r.inp.queue.append(cc(knob.number, 64, knob.channel or 0))
    frames(r)
    assert "learned" in lrn.last and desk() != before
    settle(r)
    assert labels(r) == [f"learn {target}"]
    assert u.undo() and desk() == before and table.desk_serial == serial
    assert u.redo() and any(b.target == target for b in table.desk())


def test_the_save_param_takes_no_learned_control_from_desk_or_pad(rig, tmp_path):
    """Only a `momentary` row may drive `desk.save`. A
    learn onto it is refused (the desk, the pad), the table refuses a
    latching row at runtime, a loadable patch's desk row that would latch it drops
    with a note, and a hand-edited bindings.json holding such a row is
    refused, the file untouched — never a crash, never SAVE stuck on."""
    from hyperspace.learn import SAVE_REFUSAL

    t, m = rig.midi.table, rig.midi
    rows = [b.to_json() for b in t.bindings]
    m.learner.arm(SAVE_PARAM, "desk")
    assert not m.learner.learn_control(f"note:0:{apc40.N_SCENE[4]}", apc40)
    assert m.learner.refused and m.learner.last == SAVE_REFUSAL
    m.learner.arm(SAVE_PARAM, "pad")
    assert not m.learner.learn_pad_button("pad:S")
    assert m.learner.last == SAVE_REFUSAL
    m.learner.arm(None)
    assert [b.to_json() for b in t.bindings] == rows
    for bad in (Binding("key:S", SAVE_PARAM, "toggle"),
                Binding(f"note:0:{apc40.N_SCENE[4]}", SAVE_PARAM, "toggle", layer="preset")):
        with pytest.raises(ValueError, match="momentary"):
            t.bind(bad)
        with pytest.raises(ValueError, match="momentary"):
            t.add(bad)
    assert [b.to_json() for b in t.bindings] == rows
    notes = t.set_desk([*t.desk(), {"source": f"note:0:{apc40.N_SCENE[4]}",
                                     "target": SAVE_PARAM, "op": "toggle"}])
    assert notes == [(f"dropped note:0:{apc40.N_SCENE[4]} → desk.save (toggle): desk.save "
                      "takes only a momentary row (held, never latched)")]
    # a hand-edited bindings.json
    path = bindings_path(tmp_path / "h")
    (tmp_path / "h").mkdir()
    meta_rows = [b for b in Bindings.factory().bindings if routing.is_meta_row(b)]
    Bindings([*meta_rows, Binding("key:S", SAVE_PARAM, "toggle")], path=path).write()
    text = path.read_text()
    loaded = Bindings.load(path)
    assert loaded.refused and "desk.save takes only a momentary row" in loaded.error
    assert [b.op for b in loaded.bindings if b.target == SAVE_PARAM] == ["momentary"]
    assert path.read_text() == text                                # left for the tool
