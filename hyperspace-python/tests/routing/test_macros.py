"""Macros: depth subscribers scale routes, base subscribers follow the macro's base."""

import json

import pytest
from support.analyzer import feed
from support.loadable import boot, put
from support.routing import rig

from hyperspace import listening, routing
from hyperspace.bands import CEIL
from hyperspace.library import LibraryError
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.view import shape_of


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
    table = Bindings([Binding("lfo:0", "shape.1.bright", "push", 0.5),
                      Binding("hand:0", "macro.1", "position")])
    table.set_macros({"macro.1": {"subs": [
        {"base": "shape.1.speed", "from": 0.0, "to": 1.0},
        depth_sub("lfo:0", "shape.1.bright")]}})
    router = Router(reg, table)
    m, bright, speed = reg["macro.1"], reg["shape.1.bright"], reg["shape.1.speed"]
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
    bright, macro = r.reg["shape.1.bright"], r.reg["macro.2"]
    bright.set_value(1.0)
    base = bright.norm
    at = lambda off: pytest.approx(bright._value_of_norm(base + off))
    router = Router(r.reg, Bindings([
        Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5, scale="macro.2"),
        Binding("hand:0", "macro.2", "position"),
    ]))
    r.chain.out[:] = 0
    r.chain.out[0] = CEIL * 0.5                     # u = 0.5; a lane rests at 0
    router.feed("hand", [0.6])
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    # frame 1: the macro reads the hand, and brightness is pushed x 0.6 already
    assert macro.modulated and macro.value == pytest.approx(0.6) and macro.base == 1.0
    assert bright.modulated and shape_of(r.view).bright == at(0.5 * 0.6 * 0.5)
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert shape_of(r.view).bright == at(0.5 * 0.6 * 0.5)      # frame 2: still x 0.6
    router.feed("hand", [0.2])
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert macro.value == pytest.approx(0.2) and shape_of(r.view).bright == at(0.5 * 0.2 * 0.5)
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert shape_of(r.view).bright == at(0.5 * 0.2 * 0.5)
    router.feed("hand", None)                       # the hand leaves: the macro lets go
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert not macro.modulated and macro.value == 1.0
    assert shape_of(r.view).bright == at(0.5 * 1.0 * 0.5)      # and the push is x 1 this frame
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert shape_of(r.view).bright == at(0.5 * 1.0 * 0.5)
    assert bright.modulated and bright.norm == base  # the lane never touched the base


@pytest.mark.parametrize("scale", ["shape.1.speed", "macro.4"])
def test_a_route_scaled_by_anything_but_a_shared_meta_param_is_refused(tmp_path, scale):
    shared = {"source": "lane@analyzer:0", "target": "shape.1.rate.ZW", "op": "push", "value": 0.0625,
              "scale": "band.analyzer.gain"}
    rows = [{"source": "hand:1", "target": "shape.1.bright", "op": "push", "value": 0.3,
             "scale": scale}, shared]
    r = boot(tmp_path)
    path = put(tmp_path, "SCALED", macros={})
    doc = json.loads(path.read_text())
    path.write_text(json.dumps({**doc, "routes": rows}))     # as no tool would leave it
    before = r.router.table.routes()
    with pytest.raises(LibraryError, match=f"scaled by {scale}, which is no shared meta param"):
        r.loaded_patch.load("SCALED")
    assert r.router.table.routes() == before                  # nothing landed
    put(tmp_path, "SHARED", routes=[shared], macros={})
    r.loaded_patch.load("SHARED")
    assert [b.scale for b in r.router.table.routes()] == ["band.analyzer.gain"]
    # the ROUTING page's combo offers shared meta params only (the pickers' ``scale`` rule)
    from types import SimpleNamespace

    from hyperspace.surface import picks
    deck = SimpleNamespace(reg=r.reg, router=r.router)
    offered = {q["id"] for q in picks.params(SimpleNamespace(), deck, "scale",
                                             {"but": "shape.1.rate.ZW"})}
    assert "band.analyzer.gain" in offered and "shape.1.speed" not in offered
    assert not any(pid.startswith("macro.") for pid in offered)
    assert all(routing.is_shared_meta_id(pid) for pid in offered)


def test_a_depth_range_crossing_zero_flips_the_route():
    r = rig()
    reg = r.reg
    table = Bindings([Binding("lfo:0", "shape.1.bright", "push", 0.4)])
    table.set_macros({"macro.3": {"subs": [depth_sub("lfo:0", "shape.1.bright", -1.0, 1.0)]}})
    router = Router(reg, table)
    bright, m = reg["shape.1.bright"], reg["macro.3"]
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
    table = Bindings([Binding("lfo:1", "shape.1.lines_alpha", "push", 0.3)])
    table.set_macros({"macro.1": {"subs": [depth_sub("lfo:1", "shape.1.lines_alpha")]}})
    b = table.bindings[0]
    table.move_route(b, source="lfo:0")
    assert [s.depth for _, s in table.depth_subs(b)] == [("lfo:0", "shape.1.lines_alpha")]
    table.move_route(b, target="shape.1.bright")
    assert table.macros["macro.1"].subs[0].depth == ("lfo:0", "shape.1.bright")
    table.remove(b)
    assert table.macros_doc() == {}


def test_base_subscribers_follow_the_macro_base_along_their_fader():
    # a new base subscriber runs from where the param sits to the end of its fader
    r = rig()
    reg = r.reg
    router = Router(reg, Bindings())
    bright, speed, m = reg["shape.1.bright"], reg["shape.1.speed"], reg["macro.1"]
    bright.set_norm(0.3)
    speed.set_norm(1.0)
    subs = [routing.base_sub(bright), routing.base_sub(speed)]
    assert (subs[0].base, subs[0].lo, subs[0].hi) == ("shape.1.bright", pytest.approx(0.3), 1.0)
    assert (subs[1].base, subs[1].lo, subs[1].hi) == ("shape.1.speed", 1.0, 0.0)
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
        {"base": "shape.1.bright", "from": 0.0, "to": 0.6},
        {"base": "shape.1.speed", "from": 0.8, "to": 0.3}]}})
    bright, speed, m = reg["shape.1.bright"], reg["shape.1.speed"], reg["macro.1"]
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


def ranged(window=False, **sub):
    """A rig whose macro.1, at half, sets the shape's speed over 0.2…0.4."""
    r = rig()
    table = Bindings([])
    table.set_macros({"macro.1": {"subs": [
        {"base": "shape.1.speed", "from": 0.2, "to": 0.4, "window": window, **sub}]}})
    router = Router(r.reg, table)
    r.reg["macro.1"].set_norm(0.5)
    frame(router, r.reg)
    return r.reg, table, router


def range_params(reg, *keys, n=1):
    return [reg[f"macro.1.s{n}.{k}"] for k in keys]


def test_a_range_is_set_by_its_ends_or_its_window_and_flipping_moves_nothing():
    reg, table, router = ranged()
    speed = reg["shape.1.speed"]
    lo, hi, center, width = range_params(reg, "lo", "hi", "center", "width")
    assert speed.norm == pytest.approx(0.3)
    assert lo.modulatable and hi.modulatable and not center.modulatable
    hi.set(0.6)                                   # a knob re-lands its param
    frame(router, reg)
    assert speed.norm == pytest.approx(0.4)
    table.set_sub("macro.1", 0, reg, window=True)
    frame(router, reg)
    lo, center, width = range_params(reg, "lo", "center", "width")
    assert center.modulatable and width.modulatable and not lo.modulatable
    assert speed.norm == pytest.approx(0.4)
    assert (center.value, width.value) == (pytest.approx(0.4), pytest.approx(0.4))
    center.set(0.6)
    frame(router, reg)
    assert speed.norm == pytest.approx(0.6)
    assert table.macros["macro.1"].to_json()["subs"][0] == {
        "base": "shape.1.speed", "from": 0.4, "to": 0.8, "window": True}


def test_a_window_stops_at_the_edge_and_keeps_its_width():
    reg, _, router = ranged(window=True)
    center, width = range_params(reg, "center", "width")
    center.set(1.0)
    frame(router, reg)
    assert reg["shape.1.speed"].norm == pytest.approx(0.9)      # 0.8…1.0, at half
    assert width.value == pytest.approx(0.2)


def test_a_lane_on_a_range_rides_its_param_and_writes_no_base():
    reg, table, router = ranged(window=True)
    speed = reg["shape.1.speed"]
    center, = range_params(reg, "center")
    table.add(Binding("lfo:0", center.id, "push", 0.4))
    router.rests["lfo"] = [0.5]
    for _ in range(2):
        router.feed("lfo", [1.0])
        frame(router, reg)
    assert speed.norm == pytest.approx(0.3)                     # the setting stays
    assert speed.eff_norm == pytest.approx(0.5, abs=1e-6)       # what it does moves
    assert table.macros["macro.1"].to_json()["subs"][0]["from"] == 0.2
    table.bindings = []
    frame(router, reg)
    frame(router, reg)
    assert speed.eff_norm == pytest.approx(0.3)


def test_a_range_keeps_its_id_when_another_goes_and_takes_its_own_rows_with_it():
    r = rig()
    reg = r.reg
    table = Bindings([])
    table.set_macros({"macro.1": {"subs": [{"base": "shape.1.speed"}, {"base": "shape.1.bright"}]}})
    router = Router(reg, table)
    table.add(Binding("lfo:0", "macro.1.s1.lo", "push", 0.1))
    table.add(Binding("lfo:1", "macro.1.s2.lo", "push", 0.1))
    table.remove_sub("macro.1", 0)
    frame(router, reg)
    assert "macro.1.s1.lo" not in reg and "macro.1.s2.lo" in reg
    assert [b.target for b in table.routes()] == ["macro.1.s2.lo"]
    doc = table.macros_doc()
    assert doc["macro.1"]["subs"][0]["id"] == 2
    table.set_macros(doc, reg)
    assert table.macros["macro.1"].subs[0].n == 2


def test_a_subscriber_that_goes_takes_its_tags_and_rows_however_it_goes():
    r = rig()
    reg = r.reg
    table = Bindings([])
    table.set_macros({"macro.1": {"subs": [{"base": "shape.1.speed"}]}})
    router = Router(reg, table)
    table.set_tags([listening.Tag("macro.1.s1.hi", "audio:bass")])
    table.remove_sub("macro.1", 0)
    assert table.tags == ()
    # a depth subscriber that goes with the route it scales
    route = Binding("lfo:0", "shape.1.bright", "push", 0.5)
    table.add(route)
    table.set_macros({"macro.1": {"subs": [
        {"depth": {"source": "lfo:0", "target": "shape.1.bright"}}]}})
    frame(router, reg)
    table.add(Binding("lfo:1", "macro.1.s1.lo", "push", 0.1))
    table.set_tags([listening.Tag("macro.1.s1.hi", "audio:bass")])
    table.remove(route)
    assert table.tags == () and table.routes() == []


def test_a_range_over_a_param_no_lane_may_drive_takes_no_lane():
    reg, table, router = ranged()
    speed = reg["shape.1.speed"]
    speed.modulatable = False
    table.set_macros({"macro.1": {"subs": [{"base": "shape.1.speed"}]}}, reg)
    frame(router, reg)
    assert not any(p.modulatable for p in range_params(reg, "lo", "hi", "center", "width"))


def test_a_reloaded_router_goes_on_following_its_macros():
    reg, _, router = ranged()
    del router._range_key, router._range_ends
    router.on_reload()
    reg["macro.1"].set_norm(1.0)
    frame(router, reg)
    assert reg["shape.1.speed"].norm == pytest.approx(0.4)


def test_a_load_keeps_a_row_on_a_range_the_loaded_macros_hold_the_other_way(tmp_path):
    subs = [{"base": "shape.1.speed", "from": 0.2, "to": 0.4}]
    put(tmp_path, "Window", macros={"macro.1": {"subs": [{**subs[0], "window": True}]}},
        routes=[{"source": "lfo:0", "target": "macro.1.s1.center", "op": "push", "value": 0.4}])
    put(tmp_path, "Ends", macros={"macro.1": {"subs": subs}})
    app = boot(tmp_path)
    for name in ("window", "ends", "window"):
        app.loaded_patch.load(name)
    assert [b.target for b in app.router.table.routes()] == ["macro.1.s1.center"]
