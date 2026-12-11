"""The modifiers: what each kind computes, the `mod:<n>` lane it publishes, and
how they live in the loaded patch.

A modifier (`modifiers.Modifier`) reads one or two source lanes, has a few
params of its own (`mod.<n>.<p>`, group `mod`, performance and modulatable),
and publishes one output lane, `mod:<n>`, which a route reads like any
source. The loaded patch holds them; `bindings.json` never does. The loadable
patches the file loads are fixtures under tests/fixtures/modifiers/.
"""

import json
import math
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.analyzer import feed
from support.loadable import boot

from hyperspace import modifiers as M
from hyperspace import routing, ui_routing, undo
from hyperspace.bands import CEIL
from hyperspace.learn import Learn
from hyperspace.loadable import MODIFIERS_KEY
from hyperspace.modifiers import Modifier, ModState, step
from hyperspace.params import PATCH_GROUPS, part_of
from hyperspace.routing import Binding

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "modifiers"
DT = 1 / 60


def run(m: Modifier, xs, dt: float = DT, state: ModState | None = None) -> list[float]:
    """`m` stepped over a scripted input (one reading a frame; a pair per
    frame for a two-input kind)."""
    st = ModState() if state is None else state
    return [step(m, x if isinstance(x, tuple) else (x,), st, dt) for x in xs]


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def hands(router, energy: float | None) -> None:
    """A hands device's feed, as far as the right hand's energy goes."""
    if "hand" not in router.names:
        router.names["hand"] = {"right.energy": 0}
        router.labels["hand"] = ["R energy"]
    router.feed("hand", None if energy is None else [energy])


def analyzer(band0: float) -> np.ndarray:
    """An analyzer's raw lanes: band 0 at `band0` of the ceiling, the rest at rest."""
    return np.array([band0 * CEIL, 0.0, 0.0])


def put(lib, *names: str) -> None:
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    for n in names:
        shutil.copy(FIXTURES / "presets" / f"{n}.json", lib.home / "loadable" / f"{n}.json")


def panel_of(rig) -> NS:
    """What ROUTING's functions read off the panel."""
    return NS(reg=rig.reg, router=rig.router, midi=None, control=rig.control,
              audio=rig.control.audio)


# ---------------------------------------------------------------- the kinds

def test_curve_bends_by_four_to_the_shape_and_inverts():
    xs = [0.0, 0.25, 0.5, 1.0]
    assert run(Modifier("mod.1", "curve"), xs) == xs
    slow = run(Modifier("mod.1", "curve", params={"shape": 1.0}), xs)
    assert slow == pytest.approx([0.0, 0.25 ** 4, 0.5 ** 4, 1.0])
    fast = run(Modifier("mod.1", "curve", params={"shape": -1.0}), xs)
    assert fast == pytest.approx([0.0, 0.25 ** 0.25, 0.5 ** 0.25, 1.0])
    inv = run(Modifier("mod.1", "curve", params={"invert": 1.0}), xs)
    assert inv == pytest.approx([1.0, 0.75, 0.5, 0.0])


def test_scale_multiplies_offsets_and_clamps_unless_told_not_to():
    m = Modifier("mod.1", "scale", params={"mul": 2.0, "offset": -0.25})
    assert run(m, [0.0, 0.25, 0.5, 1.0]) == [0.0, 0.25, 0.75, 1.0]
    m.params["clamp"] = 0.0
    assert run(m, [0.0, 1.0]) == [-0.25, 1.75]


def test_smooth_follows_with_attack_and_release_or_springs():
    """A step up rises at the attack's time constant, a step down falls
    at the release's; the first reading is taken as it is (no glide in
    from nothing)."""
    m = Modifier("mod.1", "smooth", params={"attack": 0.1, "release": 0.5})
    st = ModState()
    assert run(m, [0.0], state=st) == [0.0]
    up = run(m, [1.0] * 6, dt=0.1 / 6, state=st)      # one attack: 63 %
    assert up[-1] == pytest.approx(1 - math.exp(-1.0))
    top = up[-1]
    down = run(m, [0.0] * 30, dt=0.5 / 30, state=st)  # one release
    assert down[-1] == pytest.approx(top * math.exp(-1.0))
    # a zero attack arrives at once
    assert run(Modifier("mod.2", "smooth", params={"attack": 0.0}), [0.0, 1.0]) == [0.0, 1.0]
    # with spring on it rings past the reading and settles on it
    sp = Modifier("mod.1", "smooth", params={"attack": 0.05, "spring": 1.0})
    ys = run(sp, [0.0] + [1.0] * 240)
    assert max(ys) > 1.0
    assert ys[-1] == pytest.approx(1.0, abs=1e-3)


def test_combine_adds_multiplies_takes_min_max_and_crossfades():
    def how(name, **kw):
        return Modifier("mod.1", "combine", params={"how": M.HOW.index(name), **kw})
    pairs = [(0.5, 0.5), (1.0, 0.25), (0.2, 0.8)]
    assert run(how("mul"), pairs) == pytest.approx([0.25, 0.25, 0.16])
    assert run(how("add"), pairs) == pytest.approx([1.0, 1.25, 1.0])
    assert run(how("min"), pairs) == [0.5, 0.25, 0.2]
    assert run(how("max"), pairs) == [0.5, 1.0, 0.8]
    assert run(how("cross", balance=0.0), pairs) == [0.5, 1.0, 0.2]
    assert run(how("cross", balance=1.0), pairs) == [0.5, 0.25, 0.8]
    assert run(how("cross", balance=0.25), [(0.0, 1.0)]) == [0.25]


def test_threshold_fires_once_on_the_rising_edge_and_holds():
    """1 on the rising edge through `on` for `hold` seconds, then 0; it
    fires again only after falling under `off` (the hysteresis)."""
    m = Modifier("mod.1", "threshold", params={"on": 0.6, "off": 0.4, "hold": 0.5})
    xs = [0.0, 0.7, 0.9, 0.8, 0.7, 0.5, 0.7, 0.3, 0.7, 0.7]
    #     rest edge  held held  0   above off  under  edge held
    assert run(m, xs, dt=0.25) == [0, 1, 1, 0, 0, 0, 0, 0, 1, 1]
    # a hold of 0: the edge's frame only
    m0 = Modifier("mod.2", "threshold", params={"hold": 0.0})
    assert run(m0, [0.0, 1.0, 1.0, 0.0, 1.0]) == [0, 1, 0, 0, 1]


def test_delay_outputs_last_frames_input():
    assert run(Modifier("mod.1", "delay"), [0.3, 0.6, 0.9, 0.1]) == [0.0, 0.3, 0.6, 0.9]


# ---------------------------------------------------------------- the lane

def test_smoothed_energy_times_a_band_drives_a_route_and_lets_go(rig):
    """Right hand energy, smoothed, times band 0, into acid mix: built from
    the table's own calls."""
    from hyperspace.fx import declare

    reg, router = rig.reg, rig.router
    table = router.table
    declare(reg, reg.fx_state, reg.fx_state.hold(None))   # (acid exists where the graph names it)
    table.set_routes([])
    hands(router, 0.0)
    smooth = table.add_modifier("smooth", ["hand:right.energy"], reg, release=0.6)
    combine = table.add_modifier("combine", [smooth.address, "lane@analyzer:0"], reg,
                                 how=M.HOW.index("mul"))
    assert (smooth.id, combine.id) == ("mod.1", "mod.2")
    feed(router, analyzer(0.5))
    router.modulate()
    b = table.add(Binding("mod:2", "acid.1.mix", "position", 1.0))
    assert table.owner("acid.1.mix") is b
    b.motion = None            # the new row's spring off: the chain's arithmetic is under test
    p = reg["acid.1.mix"]
    seen = []
    for _ in range(30):
        hands(router, 1.0)
        router.modulate(dt=DT)
        reg.apply()
        seen.append(p.eff_norm)
    smoothed = 1 - math.exp(-30 * DT / 0.05)
    assert seen[-1] == pytest.approx(0.5 * smoothed, abs=1e-3)
    assert seen == sorted(seen)                                  # it rose, smoothed
    assert router.feeds["mod"][2] == pytest.approx(seen[-1], abs=1e-6)
    # the hand leaves: the lane reads NaN and the acid's mix comes home
    hands(router, None)
    router.modulate()
    reg.apply()
    assert math.isnan(router.feeds["mod"][2]) and not p.modulated
    # a removed modifier leaves its param gone and the table's owner standing
    table.remove_modifier("mod.2", reg)
    assert [m.id for m in table.modifiers] == ["mod.1"] and "mod.2.how" not in reg
    assert table.owner("acid.1.mix") is b and b.source == "mod:1"   # handed its first input


def test_a_modifier_publishes_its_lane_and_routes_on_it_let_go_when_an_input_drops(rig):
    reg, router = rig.reg, rig.router
    table = router.table
    table.add_modifier("scale", ["lane@analyzer:0"], reg, mul=2.0)
    table.add(Binding("mod:1", "shape.1.bright", "position", 1.0))
    p = reg["shape.1.bright"]
    feed(router, analyzer(0.2))
    router.modulate()
    reg.apply()
    assert router.feeds["mod"][1] == pytest.approx(0.4)
    assert router.labels["mod"] == ["", "1 scale"] and router.rests["mod"] == [0.0, 0.0]
    assert router.lane_kinds["mod"] == ["value", "value"]
    assert "mod" in router.schemes()
    assert p.modulated and p.eff_norm == pytest.approx(0.4)
    assert router.describe(table.owner("shape.1.bright")) == "1 scale positions"
    # its input not live: the node is dormant, the route lets go
    feed(router, None)
    router.modulate()
    reg.apply()
    assert math.isnan(router.feeds["mod"][1]) and not p.modulated
    # the last modifier gone: the scheme is not offered at all
    table.remove_modifier("mod.1", reg)
    router.modulate()
    assert "mod" not in router.feeds and "mod" not in router.schemes()
    # a modifier whose input the meta never feeds is dormant, noted nowhere
    put(rig.lib, "mod-energy")
    rig.loaded_patch.load("mod-energy")
    base = reg["acid.1.mix"].norm
    feed(router, analyzer(0.9))
    for _ in range(3):
        router.modulate()
        reg.apply()
    assert math.isnan(router.feeds["mod"][1]) and math.isnan(router.feeds["mod"][2])
    assert not reg["acid.1.mix"].modulated and reg["acid.1.mix"].norm == base
    assert [m.id for m in table.modifiers] == ["mod.1", "mod.2"]


def test_a_non_finite_output_reads_nan_and_the_next_reading_starts_afresh(rig):
    """A smooth fed inf once: its lane is not live that frame, so the next
    finite reading is taken as it is, never NaN for ever after."""
    reg, router = rig.reg, rig.router
    router.table.add_modifier("smooth", ["ext:0"], reg)
    router.feed("ext", [0.2])
    router.modulate()
    assert router.feeds["mod"][1] == pytest.approx(0.2)
    router.feed("ext", [math.inf])
    router.modulate()
    assert math.isnan(router.feeds["mod"][1])
    router.feed("ext", [0.7])
    router.modulate()
    assert router.feeds["mod"][1] == pytest.approx(0.7)


def test_learn_takes_a_mod_lane_as_a_continuous_source(rig):
    reg, table = rig.reg, rig.router.table
    learn = Learn(reg, table)
    learn.arm("shape.1.bright")
    assert learn.accepts("mod:1")
    learn.learn_source("mod:1")
    assert table.owner("shape.1.bright").source == "mod:1"
    learn.arm("shape.1.speed", "desk")
    assert not learn.accepts("mod:1")


# ---------------------------------------------------------------- the patch

def test_a_modifier_entry_round_trips_and_refuses_a_bad_enum():
    d = {"id": "mod.2", "kind": "combine", "in": ["mod:1", "lane@analyzer:0"], "how": "mul"}
    m = Modifier.from_json(d)
    assert m.params == {"how": 1.0, "balance": 0.5}
    assert m.to_json() == {**d, "balance": 0.5}
    assert Modifier.from_json(m.to_json()).to_json() == m.to_json()
    s = Modifier.from_json({"id": "mod.4", "kind": "scale", "in": "lane@analyzer:1", "clamp": False})
    assert s.inputs == ("lane@analyzer:1",) and s.to_json()["clamp"] is False
    assert Modifier.from_json({"id": "mod.5", "kind": "combine"}).to_json()["in"] == [None, None]
    with pytest.raises(ValueError):
        Modifier.from_json({"id": "mod.6", "kind": "combine", "how": "divide"})


def test_modifier_params_are_patch_params_declared_and_removed_with_them(rig):
    reg, table = rig.reg, rig.router.table
    assert PATCH_GROUPS[-1] == "mod"
    m = table.add_modifier("smooth", ["hand:right.energy"], reg, release=0.6)
    assert m.id == "mod.1"
    ids = [p.id for p in reg.group("mod")]
    assert ids == ["mod.1.attack", "mod.1.release", "mod.1.spring"]
    p = reg["mod.1.release"]
    assert part_of(p) == "patch" and p.modulatable and p.value == 0.6
    p.set(1.2)
    assert table.modifier("mod.1").params["release"] == 1.2
    table.add_modifier("combine", (), reg)
    assert [p.id for p in reg.group("mod")][3:] == ["mod.2.how", "mod.2.balance"]
    assert reg["mod.1.release"].value == 1.2                 # the first kept its value
    table.remove_modifier("mod.1", reg)
    assert [p.id for p in reg.group("mod")] == ["mod.2.how", "mod.2.balance"]
    assert table.add_modifier("delay").id == "mod.3"        # one past the highest


def test_modifiers_live_in_the_patch_and_never_in_bindings_json(rig):
    lib, reg, router, loaded_patch = rig.lib, rig.reg, rig.router, rig.loaded_patch
    table = router.table
    put(lib, "mod-energy")
    assert loaded_patch.load("mod-energy") == [] and loaded_patch.notes == []
    assert [m.id for m in table.modifiers] == ["mod.1", "mod.2"]
    assert reg["mod.1.release"].value == 0.6 and reg["mod.2.how"].value == 1
    # the meta controller file: rows only, no modifier, no `mod.*` id anywhere
    text = json.dumps(table.to_json())
    assert "modifiers" not in table.to_json() and "mod." not in text and "mod:" not in text
    table.write()
    assert "mod" not in routing.bindings_path(lib.home).read_text().replace("mode", "")
    # the patch: the list after the routes, the params in their entries only
    doc = loaded_patch.document("MOD ENERGY")
    keys = list(doc)
    assert keys.index(MODIFIERS_KEY) == keys.index("routes") + 1
    want = json.loads((FIXTURES / "presets" / "mod-energy.json").read_text())[MODIFIERS_KEY]
    assert doc[MODIFIERS_KEY] == [Modifier.from_json(d).to_json() for d in want]
    assert not any(k.startswith("mod.") for k in doc["values"])   # loads on an older build
    assert not lib.is_dirty("loadable")
    # an edit is the loadable patch's: its dirty dot
    reg["mod.1.release"].set(1.0)
    assert lib.is_dirty("loadable")
    assert loaded_patch.document("X")[MODIFIERS_KEY][0]["release"] == 1.0
    # a save, reloaded, is the same loadable patch
    loaded_patch.save_as("MOD ENERGY 2")
    reg["mod.1.release"].set(0.2)
    loaded_patch.load("MOD ENERGY 2")
    assert reg["mod.1.release"].value == 1.0 and loaded_patch.notes == []
    # another loadable patch with none: every modifier and its params gone
    put(lib, "mod-missing")
    loaded_patch.load("mod-missing")
    assert [m.kind for m in table.modifiers] == ["curve"] and "mod.1.release" not in reg


def test_a_route_on_a_modifier_param_moves_it_while_the_doc_keeps_the_base(rig):
    """A hand can drive a smooth's release: `mod.<n>.<p>` is a target."""
    reg, router = rig.reg, rig.router
    table = router.table
    table.add_modifier("scale", ["lane@analyzer:0"], reg)
    table.add(Binding("lane@analyzer:1", "mod.1.mul", "position", 1.0))
    feed(router, np.array([0.5 * CEIL, 0.5 * CEIL]))
    router.modulate()
    reg.apply()
    p = reg["mod.1.mul"]
    assert p.modulated and p.value == pytest.approx(0.0)      # the middle of -4...4
    assert table.modifiers_doc(reg)[0]["mul"] == 1.0           # the file keeps the base


def test_a_bad_entry_or_a_route_onto_a_missing_modifier_is_dropped_with_a_note(rig):
    lib, loaded_patch, table = rig.lib, rig.loaded_patch, rig.router.table
    put(lib, "mod-missing")
    loaded_patch.load("mod-missing")
    assert [(b.source, b.target) for b in table.routes()] == [("mod:1", "shape.1.speed")]
    assert loaded_patch.notes == ["dropped mod:3 → shape.1.bright: no modifier mod.3"]
    # the file is left as it is
    assert len(json.loads((lib.home / "loadable" / "mod-missing.json").read_text())["routes"]) == 2
    doc = json.loads((FIXTURES / "presets" / "mod-energy.json").read_text())
    doc["name"] = "MOD BAD"
    doc[MODIFIERS_KEY] = [{"id": "mod.1", "kind": "wobble"}, *doc[MODIFIERS_KEY][1:], "junk"]
    (lib.home / "loadable" / "mod-bad.json").write_text(json.dumps(doc))
    loaded_patch.load("mod-bad")
    assert [m.id for m in table.modifiers] == ["mod.2"]
    assert any("wobble" in n for n in loaded_patch.notes)
    assert any("not an object" in n for n in loaded_patch.notes)


def test_adding_editing_or_repicking_a_modifier_is_one_undo_step(rig):
    reg, table = rig.reg, rig.router.table
    u = undo.Undo(reg, table)
    table.add_modifier("smooth", ["lane@analyzer:0"], reg)
    u.tick(1.0)
    u.tick(2.0)                                     # quiet: the step closes
    reg["mod.1.release"].set(1.0)
    u.tick(3.0)
    u.tick(4.0)
    assert len(u.stack) == 2
    assert u.undo() and reg["mod.1.release"].value == 0.35
    assert u.undo() and table.modifiers == () and not reg.group("mod")
    assert u.redo() and [m.kind for m in table.modifiers] == ["smooth"]
    # picking a new input replaces the modifier whole, as one step
    panel = panel_of(rig)
    u = undo.Undo(reg, table)
    undo.install(u)
    try:
        m = ui_routing.add_modifier(panel, "scale", ["lane@analyzer:0"], mul=2.0)
        u.tick(1.0)
        u.tick(2.0)
        ui_routing.set_modifier_input(panel, m.id, 0, "lane@analyzer:1")
        u.tick(3.0)
        u.tick(4.0)
        new = table.modifier(m.id)
        assert new is not m and new.inputs == ("lane@analyzer:1",) and m.inputs == ("lane@analyzer:0",)
        assert reg[f"{m.id}.mul"].value == 2.0                    # its params kept
        assert len(u.stack) == 2 and u.stack[-1].label.startswith("modifier input")
        assert u.undo() and table.modifier(m.id).inputs == ("lane@analyzer:0",)
    finally:
        undo.install(None)


# ---------------------------------------------------------------- gate


def test_gate_passes_its_signal_while_the_switch_is_on_else_the_rest():
    m = Modifier("mod.1", "gate")
    st = ModState()
    assert step(m, (0.9, 1.0), st, DT, 0.5) == 0.9          # open: the signal
    assert step(m, (0.9, 0.5), st, DT, 0.5) == 0.9          # on from 0.5 up
    assert step(m, (0.9, 0.49), st, DT, 0.5) == 0.5         # shut: where the signal rests
    assert step(m, (0.9, 0.0), st, DT) == M.REST            # (a lane that rests at 0)
    assert step(m, (0.9, None), st, DT, 0.5) == 0.5         # a switch not live is shut
    assert M.INPUTS["gate"] == 2 and m.out == M.VALUE


def test_a_latched_gate_flips_on_each_press_and_lets_go_when_the_switch_is_lost():
    m = Modifier("mod.1", "gate", params={"latch": 1.0})
    st = ModState()
    seen = [step(m, (0.8, sw), st, DT, 0.5) for sw in (0, 1, 1, 0, 0, 1, 0)]
    assert seen == [0.5, 0.8, 0.8, 0.8, 0.8, 0.5, 0.5]      # press: open; press again: shut
    step(m, (0.8, 1.0), st, DT, 0.5)
    assert step(m, (0.8, 0.0), st, DT, 0.5) == 0.8          # held open, the button up
    assert step(m, (0.8, None), st, DT, 0.5) == 0.5         # the switch gone: shut
    assert step(m, (0.8, 0.0), st, DT, 0.5) == 0.5          # and back: still shut
    # latch switched off while open: the gate follows the switch again
    step(m, (0.8, 1.0), st, DT, 0.5)
    m.params["latch"] = 0.0
    assert step(m, (0.8, 0.0), st, DT, 0.5) == 0.5
    assert Modifier.from_json(m.to_json()).params == {"latch": 0.0}
    assert Modifier("mod.2", "gate", params={"latch": 1.0}).to_json()["latch"] is True


def pinched(router, y: float | None, pinch: float | None) -> None:
    """A hands device's feed: the right hand's height (resting at its
    centre) and its index pinch."""
    if "hand" not in router.names:
        router.names["hand"] = {"right.y": 0, "right.pinch.index": 1}
        router.labels["hand"] = ["R height", "R ind"]
        router.rests["hand"] = [0.5, 0.0]
    router.feed("hand", None if y is None else
                [y, math.nan if pinch is None else pinch])


def test_a_gate_on_a_pinch_returns_a_bipolar_lane_to_its_centre_when_shut(rig):
    """A push row on a gated hand height: it pushes while pinched and
    pushes nothing open, where `combine` × the pinch would push the row
    down by the whole rest."""
    reg, router = rig.reg, rig.router
    table = router.table
    table.set_routes([])
    pinched(router, 0.9, 0.0)
    gate = table.add_modifier("gate", ["hand:right.y", "hand:right.pinch.index"], reg)
    b = table.add(Binding(gate.address, "view.bright", "push", 0.5))
    b.motion = None
    p = reg["view.bright"]
    base = p.norm

    def frame(y, pinch):
        pinched(router, y, pinch)
        router.modulate(None, dt=DT)
        reg.apply()
        return router.feeds["mod"][gate.n]

    assert frame(0.9, 0.0) == 0.5 and p.eff_norm == pytest.approx(base)   # shut: the centre
    assert router.rests["mod"][gate.n] == 0.5                # its lane rests where the hand does
    assert frame(0.9, 1.0) == 0.9                            # pinched: the hand's height
    assert p.eff_norm == pytest.approx(base + 0.5 * (0.9 - 0.5))
    # the pinch not live: shut, not open
    assert frame(0.9, None) == 0.5 and p.eff_norm == pytest.approx(base)
    assert frame(0.9, 1.0) == 0.9
    assert math.isnan(frame(None, None)) and not p.modulated  # the hand gone: dormant


def test_a_gate_with_no_switch_chosen_stays_shut_and_one_switch_serves_many_routes(rig):
    reg, router = rig.reg, rig.router
    table = router.table
    table.set_routes([])
    router.feed("ext", [0.8, 0.0])
    gate = table.add_modifier("gate", ["ext:0"], reg)
    table.add(Binding(gate.address, "view.bright", "position", 1.0)).motion = None
    table.add(Binding(gate.address, "camera.zoom", "position", 1.0)).motion = None
    bright, zoom = reg["view.bright"], reg["camera.zoom"]

    def frame(sig, sw):
        router.feed("ext", [sig, sw])
        router.modulate(None, dt=DT)
        reg.apply()
        return router.feeds["mod"][gate.n]

    assert frame(0.8, 1.0) == 0.0                            # no switch: shut, at the rest
    table.set_modifier_input(gate.id, 1, "ext:1", reg)
    assert frame(0.8, 1.0) == 0.8
    assert bright.eff_norm == pytest.approx(0.8) and zoom.eff_norm == pytest.approx(0.8)
    assert frame(0.8, 0.0) == 0.0
    assert bright.eff_norm == pytest.approx(0.0) and zoom.eff_norm == pytest.approx(0.0)
    # a gate read through a gate rests where the first signal does
    router.rests["ext"] = [0.25, 0.0]
    outer = table.add_modifier("gate", [gate.address, "ext:1"], reg)
    frame(0.8, 0.0)
    assert router.feeds["mod"][outer.n] == 0.25 and router.rests["mod"][outer.n] == 0.25


def test_a_gates_inputs_are_named_and_every_other_kinds_are_numbered():
    assert [M.input_name("gate", k) for k in range(2)] == ["signal", "switch"]
    assert [M.input_name("combine", k) for k in range(2)] == ["in 1", "in 2"]
    assert M.input_name("curve", 0) == "in"
