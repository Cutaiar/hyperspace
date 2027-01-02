"""Keys and the discrete ops a row does on its target."""

import glfw
import pytest
from support.presses import hand_on, press_keys
from support.routing import rig

from hyperspace import library, params, routing
from hyperspace.routing import Binding, Router
from hyperspace.view import shape_of

from ._3 import Keys, KeysWithoutControl, house

SLOTS = routing.F_KEYS
FIRED = ["tempo.tap", "lfo.trigger", "edit.undo", "edit.redo", "shape.1.reset",
         *[f"preset.{w}.{k}" for w in ("load", "save") for k in range(SLOTS)]]


def _cases():
    yield "B", Keys({glfw.KEY_B}), ["tempo.tap"]
    yield "shift-B", Keys({glfw.KEY_B}, {"SHIFT"}), ["lfo.trigger"]
    # no row on B names SUPER: the bare row fires
    yield "super-B", Keys({glfw.KEY_B}, {"SUPER"}), ["tempo.tap"]
    # shift held (with more): the shifted row
    yield "super-shift-B", Keys({glfw.KEY_B}, {"SHIFT", "SUPER"}), ["lfo.trigger"]
    # a key with a bare row only fires whatever is held
    yield "shift-F", Keys({glfw.KEY_F}, {"SHIFT"}), ["shape.1.faces"]
    yield "cmd-Z", Keys({glfw.KEY_Z}, {"SUPER"}), ["edit.undo"]
    yield "cmd-shift-Z", Keys({glfw.KEY_Z}, {"SUPER", "SHIFT"}), ["edit.redo"]
    yield "ctrl-Z", Keys({glfw.KEY_Z}, {"CONTROL"}), ["edit.undo"]
    yield "ctrl-shift-Z", Keys({glfw.KEY_Z}, {"CONTROL", "SHIFT"}), ["edit.redo"]
    yield "Z", Keys({glfw.KEY_Z}), []
    yield "shift-Z", Keys({glfw.KEY_Z}, {"SHIFT"}), []
    yield "cmd-ctrl-Z", Keys({glfw.KEY_Z}, {"SUPER", "CONTROL"}), []         # no row spells it
    yield "cmd-ctrl-shift-Z", Keys({glfw.KEY_Z}, {"SUPER", "CONTROL", "SHIFT"}), []
    # no control(): not held
    yield "cmd-Z-no-control", KeysWithoutControl({glfw.KEY_Z}, {"SUPER"}), ["edit.undo"]
    yield "R", Keys({glfw.KEY_R}), ["shape.1.reset"]
    yield "F3", Keys({glfw.KEY_F3}), ["preset.load.2"]
    yield "shift-F8", Keys({glfw.KEY_F8}, {"SHIFT"}), ["preset.save.7"]     # the bare row stays quiet
    yield "F1-F2", Keys({glfw.KEY_F1, glfw.KEY_F2}), ["preset.load.0", "preset.load.1"]


@pytest.mark.parametrize(("keys", "expected"), [pytest.param(k, e, id=i) for i, k, e in _cases()])
def test_a_key_fires_only_its_own_chord(tmp_path, keys, expected):
    # one number, declared where the triggers are: the F-keys
    # are the bank's first eight slots, and the bank is longer
    assert routing.F_KEYS == library.F_KEYS == params.F_KEYS == 8 < library.SLOTS
    r = rig(tmp_path=tmp_path, full=True)
    assert r.reg["tempo.bpm"].kind is not None     # registered by the rig
    router = Router(r.reg, house())
    rows = [b for b in router.table.of("key") if b.key_name == "B"]
    assert {(b.source, b.target) for b in rows} == {("key:B", "tempo.tap"),
                                                    ("key:SHIFT+B", "lfo.trigger")}
    assert rows[1].modifiers == frozenset({"SHIFT"}) and rows[0].modifiers == frozenset()
    assert Binding("key:SUPER+SHIFT+R", "x").modifiers == frozenset({"SUPER", "SHIFT"})
    assert Binding("key:SUPER+SHIFT+R", "x").key_name == "R"
    z = {b.source: b.target for b in router.table.of("key") if b.key_name == "Z"}
    assert z == {"key:SUPER+Z": "edit.undo", "key:SHIFT+SUPER+Z": "edit.redo",
                 "key:CONTROL+Z": "edit.undo", "key:CONTROL+SHIFT+Z": "edit.redo"}
    fired: list[str] = []
    for pid in FIRED:
        r.reg[pid].fire = lambda pid=pid: fired.append(pid)
    for pid in ("edit.undo", "edit.redo"):
        assert not r.reg[pid].modulatable and r.reg[pid].group == "ui"
    faces = shape_of(r.view).faces
    press_keys(router, keys)
    if shape_of(r.view).faces != faces:
        fired.append("shape.1.faces")
    assert sorted(fired) == sorted(expected)
    assert all(keys.asked.count(code) == 1 for code in keys.hits)       # the edge is asked once


def test_the_key_adapter_fires_step_and_toggle_rows_and_skips_dormant_ones(tmp_path):
    r = rig(tmp_path=tmp_path, full=True)
    router = Router(r.reg, house())
    keys = Keys()
    shape_of(r.view).form = 3
    keys.hits = {glfw.KEY_RIGHT}
    press_keys(router, keys)
    assert shape_of(r.view).form == 4
    keys.hits = {glfw.KEY_LEFT, glfw.KEY_COMMA, glfw.KEY_F}
    p0 = r.reg["shape.1.speed"].position()
    press_keys(router, keys)
    assert shape_of(r.view).form == 3 and r.reg["shape.1.speed"].position() == p0 - 4
    assert shape_of(r.view).faces
    keys.hits = set()
    press_keys(router, keys)
    assert shape_of(r.view).form == 3
    # a row to a param that isn't there, and a key GLFW doesn't know: dormant
    router.table.add(Binding("key:NOPE", "shape.1.faces", "toggle"))
    router.table.add(Binding("key:F", "gone.param", "toggle"))
    keys.hits = {glfw.KEY_F}
    press_keys(router, keys)
    assert not shape_of(r.view).faces
    router.table.add(Binding("key:F", "shape.1.lines", "toggle", enabled=False))
    press_keys(router, keys)
    assert shape_of(r.view).faces and shape_of(r.view).lines


def _act(reg, b):
    p = reg.get(b.target)
    if p is not None:
        hand_on(reg).move(p, b.op, b.value)


def test_a_row_does_its_op_by_the_params_kind():
    r = rig()
    reg, view = r.reg, r.view
    _act(reg, Binding("key:X", "shape.1.form", "set", 7))
    assert shape_of(view).form == 7
    _act(reg, Binding("key:X", "shape.1.form", "toggle"))       # enum: next choice
    assert shape_of(view).form == 8
    _act(reg, Binding("key:X", "shape.1.bright", "set", 0.25))    # continuous: a norm
    assert reg["shape.1.bright"].norm == pytest.approx(0.25, abs=1 / reg["shape.1.bright"].steps)
    _act(reg, Binding("key:X", "shape.1.faces", "set", 1))
    assert shape_of(view).faces
    shape_of(view).orientation = [0.0, 2.0, 0.0]
    _act(reg, Binding("key:X", "shape.1.reset", "fire"))
    assert shape_of(view).orientation[1] == 0.0
    _act(reg, Binding("key:X", "nope", "fire"))                # unknown: no-op
    # a trigger fires whatever its modulatable flag: a person's press
    fired = []
    p = reg.trigger("band.poke", "Poke", lambda: fired.append(1), group="band")
    assert not p.modulatable
    _act(reg, Binding("pad:S", p.id, "fire"))
    assert fired == [1]
