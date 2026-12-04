"""Macros: depth subscribers scale routes, base subscribers follow the macro's base."""

import pytest
from support.loadable import boot, put
from support.routing import rig

from hyperspace import routing
from hyperspace.bands import CEIL
from hyperspace.routing import Binding, Bindings, Router


def depth_sub(source, target, lo=0.0, hi=1.0):
    return {"depth": {"source": source, "target": target}, "from": lo, "to": hi}


def frame(router, reg):
    """The frame's order from the macros on (app.frame)."""
    router.follow_macros()
    router.modulate()
    reg.apply()


def test_a_performer_on_a_macro_moves_only_its_depth_subscribers_the_same_frame():
    # a hand owning macro.1 deepens its depth subscriber's route, leaves the base subscribers to the knob
    r = rig()
    reg = r.reg
    table = Bindings([Binding("lfo:0", "view.bright", "push", 0.5),
                      Binding("hand:0", "macro.1", "position")])
    table.set_macros({"macro.1": {"subs": [
        {"base": "view.speed", "from": 0.0, "to": 1.0},
        depth_sub("lfo:0", "view.bright")]}})
    router = Router(reg, table)
    m, bright, speed = reg["macro.1"], reg["view.bright"], reg["view.speed"]
    m.set_norm(0.2)
    bright.set_norm(0.4)
    router.feed("lfo", [1.0])
    router.rests["lfo"] = [0.5]
    router.feed("hand", [0.9])
    frame(router, reg)                           # the set_macros lands the bases
    assert speed.norm == pytest.approx(0.2)
    # this frame the route read the macro after the hand moved it: 0.9
    assert bright.eff_norm - bright.norm == pytest.approx(0.5 * 0.9 * 0.5, abs=1e-6)
    assert m.modulated and m.value == pytest.approx(0.9)
    frame(router, reg)                           # and the next: still 0.9, the hand's
    assert bright.eff_norm - bright.norm == pytest.approx(0.5 * 0.9 * 0.5, abs=1e-6)
    assert speed.norm == pytest.approx(0.2)      # the base subscriber never moved
    # the knob turns the macro's base under the hand: the base subscriber
    # follows it, the depth still rides the hand
    m.set_norm(0.7)
    frame(router, reg)
    assert speed.norm == pytest.approx(0.7)
    assert bright.eff_norm - bright.norm == pytest.approx(0.5 * 0.9 * 0.5, abs=1e-6)

    # a macro owned by a hand scales a lane's push the same frame, and lets go with it
    r = rig()
    bright, macro = r.reg["view.bright"], r.reg["macro.2"]
    bright.set_value(1.0)
    base = bright.norm
    at = lambda off: pytest.approx(bright._value_of_norm(base + off))
    router = Router(r.reg, Bindings([
        Binding("lane:0", "view.bright", "push", 0.5, scale="macro.2"),
        Binding("hand:0", "macro.2", "position"),
    ]))
    r.chain.out[:] = 0
    r.chain.out[0] = CEIL * 0.5                     # u = 0.5; a lane rests at 0
    router.feed("hand", [0.6])
    router.modulate(r.chain)
    r.reg.apply()
    # frame 1: the macro reads the hand, and brightness is pushed x 0.6 already
    assert macro.modulated and macro.value == pytest.approx(0.6) and macro.base == 1.0
    assert bright.modulated and r.view.bright == at(0.5 * 0.6 * 0.5)
    router.modulate(r.chain)
    r.reg.apply()
    assert r.view.bright == at(0.5 * 0.6 * 0.5)      # frame 2: still x 0.6
    router.feed("hand", [0.2])
    router.modulate(r.chain)
    r.reg.apply()
    assert macro.value == pytest.approx(0.2) and r.view.bright == at(0.5 * 0.2 * 0.5)
    router.modulate(r.chain)
    r.reg.apply()
    assert r.view.bright == at(0.5 * 0.2 * 0.5)
    router.feed("hand", None)                       # the hand leaves: the macro lets go
    router.modulate(r.chain)
    r.reg.apply()
    assert not macro.modulated and macro.value == 1.0
    assert r.view.bright == at(0.5 * 1.0 * 0.5)      # and the push is x 1 this frame
    router.modulate(r.chain)
    r.reg.apply()
    assert r.view.bright == at(0.5 * 1.0 * 0.5)
    assert bright.modulated and bright.norm == base  # the lane never touched the base


def test_a_scale_on_a_patch_param_is_refused_with_a_note(tmp_path):
    rows = [{"source": "hand:1", "target": "view.bright", "op": "push", "value": 0.3,
             "scale": "view.speed"},                                  # performance: dropped
            {"source": "lfo:1", "target": "view.lines_alpha", "op": "push", "value": 0.3,
             "scale": "macro.4"},                                     # a macro: a subscriber
            {"source": "lane:0", "target": "rot.rate.ZW", "op": "push", "value": 0.0625,
             "scale": "master.gain"}]                                 # session: kept
    # the live table
    t = Bindings.from_json({"schema": routing.SCHEMA, "bindings": rows})
    assert [b.scale for b in t.bindings] == [None, None, "master.gain"]
    assert t.bindings[0].value == 0.3 and t.changed
    assert any("dropped the scale view.speed of hand:1 → view.bright" in n and "meta controller param" in n
               for n in t.notes)
    assert t.macros_doc() == {"macro.4": {"subs": [depth_sub("lfo:1", "view.lines_alpha")]}}
    # a loadable patch's load
    r = boot(tmp_path)
    put(tmp_path, "SCALED", routes=rows, macros={})
    r.loaded_patch.load("SCALED")
    assert [b.scale for b in r.router.table.routes()] == [None, None, "master.gain"]
    assert any("dropped the scale view.speed" in n for n in r.loaded_patch.notes)
    assert r.router.table.macros_doc()["macro.4"]["subs"] == [depth_sub("lfo:1", "view.lines_alpha")]
    # the ROUTING page's combo offers shared meta params only
    from types import SimpleNamespace

    from hyperspace import ui_routing
    offered = {q.id for q in ui_routing._scales(SimpleNamespace(reg=r.reg), "rot.rate.ZW")}
    assert "master.gain" in offered and "view.speed" not in offered
    assert not any(pid.startswith("macro.") for pid in offered)
    assert all(routing.is_shared_meta_id(pid) for pid in offered)


def test_a_depth_range_crossing_zero_flips_the_route():
    r = rig()
    reg = r.reg
    table = Bindings([Binding("lfo:0", "view.bright", "push", 0.4)])
    table.set_macros({"macro.3": {"subs": [depth_sub("lfo:0", "view.bright", -1.0, 1.0)]}})
    router = Router(reg, table)
    bright, m = reg["view.bright"], reg["macro.3"]
    bright.set_norm(0.5)
    router.feed("lfo", [1.0])
    router.rests["lfo"] = [0.5]
    offsets = []
    for v in (0.0, 0.5, 1.0):
        m.set_norm(v)
        frame(router, reg)
        offsets.append(bright.eff_norm - bright.norm)
    assert offsets[0] == pytest.approx(-0.4 * 0.5, abs=1e-6)     # full throw down
    assert offsets[1] == pytest.approx(0.0, abs=1e-6)            # the zero crossing
    assert offsets[2] == pytest.approx(0.4 * 0.5, abs=1e-6)      # full throw up


def test_a_depth_subscriber_follows_its_route_when_the_row_moves():
    table = Bindings([Binding("lfo:1", "view.lines_alpha", "push", 0.3)])
    table.set_macros({"macro.1": {"subs": [depth_sub("lfo:1", "view.lines_alpha")]}})
    b = table.bindings[0]
    table.move_route(b, source="lfo:0")
    assert [s.depth for _, s in table.depth_subs(b)] == [("lfo:0", "view.lines_alpha")]
    table.move_route(b, target="view.bright")
    assert table.macros["macro.1"].subs[0].depth == ("lfo:0", "view.bright")
    table.remove(b)
    assert table.macros_doc() == {}


def test_base_subscribers_follow_the_macro_base_along_their_fader():
    # a new base subscriber runs from where the param sits to the end of its fader
    r = rig()
    reg = r.reg
    router = Router(reg, Bindings())
    bright, speed, m = reg["view.bright"], reg["view.speed"], reg["macro.1"]
    bright.set_norm(0.3)
    speed.set_norm(1.0)
    subs = [routing.base_sub(bright), routing.base_sub(speed)]
    assert (subs[0].base, subs[0].lo, subs[0].hi) == ("view.bright", pytest.approx(0.3), 1.0)
    assert (subs[1].base, subs[1].lo, subs[1].hi) == ("view.speed", 1.0, 0.0)
    assert all(s.lo != s.hi for s in subs)
    router.table.macros["macro.1"] = routing.Macro("Test", subs)
    router.table.macros_serial += 1
    for v in (0.0, 0.5, 1.0):
        m.set_norm(v)
        frame(router, reg)
        assert bright.norm == pytest.approx(0.3 + 0.7 * v, abs=1e-9)
        assert speed.norm == pytest.approx(1.0 - v, abs=1e-9)

    # opposite polarities move opposite ways, along each fader
    r = rig()
    reg = r.reg
    router = Router(reg, Bindings())
    router.table.set_macros({"macro.1": {"label": "Heat", "subs": [
        {"base": "view.bright", "from": 0.0, "to": 0.6},
        {"base": "view.speed", "from": 0.8, "to": 0.3}]}})
    bright, speed, m = reg["view.bright"], reg["view.speed"], reg["macro.1"]
    seen = []
    for v in (0.0, 0.25, 0.5, 1.0):
        m.set_norm(v)
        frame(router, reg)
        seen.append((bright.norm, speed.norm))
        # along each param's own fader, no detent snapping
        assert bright.norm == pytest.approx(0.6 * m.norm, abs=1e-9)
        assert speed.norm == pytest.approx(0.8 - 0.5 * m.norm, abs=1e-9)
    assert [b for b, _ in seen] == sorted(b for b, _ in seen)                  # up
    assert [s for _, s in seen] == sorted((s for _, s in seen), reverse=True)  # and down
    # a base moved by hand stays until the macro's base moves again
    speed.set_norm(0.9)
    frame(router, reg)
    assert speed.norm == pytest.approx(0.9)
    assert router.table.macros_doc()["macro.1"]["label"] == "Heat"
