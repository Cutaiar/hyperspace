"""The wall between a loadable patch and the meta controller's params: no row
of a patch reaches one by any door, the meta controller's own rows pass, and a
macro subscriber on one is dropped."""

import re

import pytest
from support.loadable import boot, put
from support.meta_rule import _with

from hyperspace import patches, routing
from hyperspace.routing import (
    MOD_OPS,
    Binding,
    Bindings,
    Macro,
    Sub,
    base_refusal,
    factory_desk,
    is_meta_row,
    meta_refusal,
    meta_row_refusal,
)

PER_DECK = ["preset.next", "preset.select", "preset.save.0", "preset.save.7", "preset.save_new",
            "preset.home", "preset.load.0", "preset.prev", "preset.list.next",
            "preset.list.prev", "preset.fade.next", "preset.fade.prev",
            "deck.chase", "totem.on", "totem.reset", "poi.on",
            "poi.length", "poi.reset"]
SHARED = ["band.analyzer.gain", "edit.undo", "edit.redo", "app.restart", "seq.page", "seq.select"]
LIBRARY_VERBS = ["preset.select", "preset.next", "preset.prev", "preset.home", "preset.load.0",
                 "preset.list.next", "preset.list.prev",
                 "preset.fade.next", "preset.fade.prev"]
SAVE_VERBS = ["preset.save.0", "preset.save.7", "preset.save_new"]
SHIFT_UP = "global"


def depth_sub(source, target, lo=0.0, hi=1.0):
    return {"depth": {"source": source, "target": target}, "from": lo, "to": hi}


@pytest.mark.parametrize("pid, words", [
    *((p, "no patch's row") for p in PER_DECK),
    *((p, f"{p} is the meta controller's") for p in SHARED),
])
def test_no_patch_row_reaches_a_meta_param_by_any_door(pid, words):
    t = Bindings()
    rows = [Binding("note:0:60", pid, "toggle", layer="preset"),
            Binding("note:0:60", pid, "hold", layer="preset"),
            Binding("cc:0:14", pid, "abs", layer="preset"),
            *(Binding("seq:0", pid, op, 1.0) for op in MOD_OPS),
            *(Binding("hand:left.y", pid, op, 0.375) for op in MOD_OPS),
            Binding("lfo:0", pid, "position", 1.0),
            Binding("hand:left.y", pid, "push", 0.5, enabled=False)]
    # the door's own words: a shared param names itself, a library or save verb
    # says no patch's row (`deck.chase` and the dials: the held rule may say first)
    said = (re.escape(words) if pid in SHARED
            else "no patch's row" if pid.startswith("preset.") else None)
    for row in rows:
        assert not is_meta_row(row)
        assert words in meta_row_refusal(row)
        with pytest.raises(ValueError, match=said):
            t.add(row)
        with pytest.raises(ValueError, match=said if pid in SHARED else None):
            t.bind(row, write=False)
    assert t.bindings == []
    assert t.set_desk([Binding("note:0:60", pid, "toggle")]) and not t.desk()
    assert meta_refusal(pid) is not None and base_refusal(pid) is not None
    # a row already in the table is not moved or woken onto it
    b = t.add(Binding("hand:left.y", "shape.1.bright", "push", 0.3))
    for call in (lambda: t.move_route(b, target=pid),
                 lambda: t.replace_owner(b, target=pid)):
        with pytest.raises(ValueError, match=re.escape(words) if pid in SHARED else None):
            call()
    assert b.target == "shape.1.bright" and t.bindings == [b]        # nothing moved
    t.move_route(b, source="hand:left.x")                         # any other move is free
    assert b.source == "hand:left.x"
    # the meta controller's own rows on a library or save verb pass: invariant,
    # the global layer, a key, a pad
    if pid in LIBRARY_VERBS:
        own = [Binding("note:0:61", pid, "toggle"),
               Binding("note:0:62", pid, "toggle", layer="global"),
               Binding("key:F9", pid, "fire"), Binding("pad:S", pid, "fire")]
    elif pid in SAVE_VERBS:
        own = [Binding("note:0:61", pid, "hold"),
               Binding("note:0:62", pid, "hold", layer="global"),
               Binding("key:SHIFT+F9", pid, "fire"), Binding("pad@edge:MENU", pid, "hold")]
    else:
        own = []
    for row in own:
        assert is_meta_row(row) and meta_row_refusal(row) is None


@pytest.mark.parametrize("row", [
    Binding("note:0:61", "preset.next", "toggle"),
    Binding("note:0:62", "preset.save.0", "hold", layer=SHIFT_UP),
    Binding("key:F9", "preset.load.0", "fire"),
    Binding("key:SHIFT+F9", "preset.save.0", "fire"),
    Binding("pad:S", "preset.next", "fire"),
    Binding("pad@edge:MENU", "preset.save_new", "hold"),
    Binding("pad:VIEW", "deck.chase", "momentary"),
    Binding("pad:W", "totem.on", "toggle"),
    Binding("hat:N", "poi.on", "toggle"),
    Binding("key:T", "totem.reset", "fire"),
    pytest.param(None, id="every-factory-row"),
])
def test_the_meta_controllers_rows_on_meta_params_are_accepted(row):
    if row is not None:
        assert is_meta_row(row) and routing.meta_row_refusal(row) is None
        assert Bindings().add(row) is row
        return
    table = Bindings.factory()
    on_meta = [b for b in table.bindings if meta_refusal(b.target) is not None]
    assert any(b.target == "output.dim" for b in on_meta) and len(on_meta) > 40
    assert all(is_meta_row(b) and meta_row_refusal(b) is None for b in on_meta)
    assert not [b for b in factory_desk() if b.layer == "preset"
                and meta_refusal(b.target) is not None]


def test_macro_subscribers_on_a_meta_param_are_dropped_with_a_note(tmp_path):
    r = boot(tmp_path)
    reg, table = r.reg, r.router.table
    bpm = reg["tempo.bpm"].value
    real = reg.real(reg["band.sel.trim"])
    trim = real.value
    macros = {"macro.1": {"label": "Mixed", "subs": [
        {"base": "tempo.bpm", "from": 1.0, "to": 1.0},               # session: dropped
        {"base": "band.sel.trim", "from": 1.0, "to": 1.0},           # an alias: dropped
        {"base": "shape.1.bright", "from": 0.0, "to": 0.6},             # performance: kept
        depth_sub("hand:1", "band.analyzer.gain", 0.0, 1.0)]}}              # a depth: dropped
    routes = [{"source": "hand:1", "target": "band.analyzer.gain", "op": "push", "value": 0.3}]
    put(tmp_path, "MIXED", routes=routes, macros=macros, values={"macro.1": 0.5})
    r.loaded_patch.load("MIXED")
    assert reg["tempo.bpm"].value == pytest.approx(bpm)              # never written
    assert real.value == pytest.approx(trim)
    assert reg["shape.1.bright"].norm == pytest.approx(0.3, abs=1e-6)
    assert table.macros_doc()["macro.1"] == {"label": "Mixed", "subs": [
        {"base": "shape.1.bright", "from": 0.0, "to": 0.6, "id": 3}]}
    assert not table.routes_to("band.analyzer.gain")
    notes = r.loaded_patch.notes
    assert any("macro.1's depth subscriber on hand:1 → band.analyzer.gain" in n for n in notes)
    assert any("macro.1's base subscriber tempo.bpm" in n and "never a patch's" in n for n in notes)
    assert any("macro.1's base subscriber band.sel.trim" in n for n in notes)
    # set_macros on its own: the same rule, by group prefix with no registry
    got = Bindings().set_macros({"macro.2": {"subs": [{"base": "band.analyzer.gain"},
                                                       {"base": "shape.1.lines_alpha"}]}})
    assert len(got) == 1 and "band.analyzer.gain" in got[0]
    t = Bindings()
    notes = t.set_macros({"macro.1": {"subs": [
        {"base": "band.analyzer.gain"},
        {"depth": {"source": "hand:1", "target": "band.analyzer.gain"}},
        {"depth": {"source": "hand:1", "target": "shape.1.bright"}}]}})
    assert len(notes) == 2 and any("depth subscriber" in n for n in notes)
    assert t.macros["macro.1"].subs == [Sub(depth=("hand:1", "shape.1.bright"))]
    assert isinstance(t.macros["macro.1"], Macro)


@pytest.mark.parametrize("pid", ["deck.chase", "totem.on", "poi.length", "preset.next"])
def test_a_macros_subscriber_on_the_class_is_a_meta_sub(pid):
    """`Macro.meta_subs`, so `patches.check` and `tools/meta_routes.py` see it."""
    base = Macro.from_json({"subs": [{"base": pid}]})
    depth = Macro.from_json({"subs": [{"depth": {"source": "lfo:0", "target": pid}}]})
    assert base.meta_subs() == [pid] and depth.meta_subs() == [pid]
    assert any("no patch's row" in w for w in patches.check(_with(macros={
        "macro.3": {"subs": [{"base": pid}]}})))


@pytest.mark.parametrize("pid", ["deck.chase", "totem.on", "poi.on", "poi.length"])
def test_a_patch_with_a_row_on_the_class_is_refused_whole(pid):
    """The rule against a patch's row on a meta param reaches the class."""
    route = {"source": "lfo:0", "target": pid, "op": "push", "value": 0.2}
    assert any("no patch's row" in w for w in patches.check(_with(routes=[route])))
