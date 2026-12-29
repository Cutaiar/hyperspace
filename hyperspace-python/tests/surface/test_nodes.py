"""GRAPH's nodes on the control API: ``add_node`` makes a node the picker
lists and starts it where it was asked, ``set_node`` sets a render node's
setting, ``drop`` deletes a modifier, a macro or a voice; each lands as one
undo step, refuses in the edit layer's words and writes nothing dry. The
reads say what a node's menu and the picker offer."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    _frame(r, SETTLE)
    r.panel_client = r.api.hello("panel", role=surface.PANEL)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        try:
            r.cd.poll(DT, r.t)
        except RuntimeError:
            pass
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, by=None, **kw):
    c = by or r.panel_client
    got = []
    r.cd.send(c, Batch(c.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0] if got else None


def _doc(r):
    return r.loaded_patch.graph.doc


def _names(r):
    return {e.get("kind") for e in _doc(r)["nodes"]}


# ---- add_node

def test_an_added_effect_lands_where_it_was_asked_as_one_step_that_undoes_whole(rig):
    before, layout = _doc(rig), dict(rig.loaded_patch.layout or {})
    got = _send(rig, Command("add_node", "effect", {"of": "wobble", "at": [40, 80]}), label="add")
    assert got.ok, got.refusal
    res = got.results[0]
    assert res["nodes"] == ["render:wobble.1"] and res["laid"] == {"render:wobble.1": [40, 80]}
    assert rig.loaded_patch.layout["render:wobble.1"] == [40, 80]
    assert any(e.get("file") == "wobble" for e in _doc(rig)["nodes"])
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: add"
    rig.undo.undo()
    assert _doc(rig) == before and dict(rig.loaded_patch.layout or {}) == layout


def test_an_add_the_edit_layer_refuses_is_said_in_its_words_and_dry_writes_nothing(rig):
    before = _doc(rig)
    got = _send(rig, Command("add_node", "nope"))
    assert not got.ok and got.refusal.code == "refused"
    assert got.refusal.words == "no node kind 'nope': the picker adds what its groups list"
    dry = _send(rig, Command("add_node", "effect", {"of": "wobble", "at": [1, 2]}), dry=True)
    assert dry.ok and dry.dry and _doc(rig) == before
    assert "render:wobble.1" not in (rig.loaded_patch.layout or {})


def test_a_node_inserted_into_a_cable_asks_its_inlet_and_lands_with_one(rig):
    wire = next(w for w in _doc(rig)["wires"] if w["to"].startswith("output.all"))
    ends = [wire["from"], wire["to"]]
    asked = _send(rig, Command("add_node", "composite", {"into": ends}))
    assert not asked.ok and "under" in asked.refusal.words and "over" in asked.refusal.words
    got = _send(rig, Command("add_node", "composite", {"into": ends, "inlet": "under", "at": [0, 0]}))
    assert got.ok, got.refusal
    name = got.results[0]["nodes"][0].partition(":")[2]
    assert {"from": wire["from"], "to": f"{name}.under"} in _doc(rig)["wires"]


def test_a_starter_lays_its_run_left_to_right_from_where_it_was_asked(rig):
    got = _send(rig, Command("add_node", "starter", {"of": "tracers", "at": [100, 50]}))
    assert got.ok, got.refusal
    res = got.results[0]
    xs = [res["laid"][n][0] for n in res["nodes"]]
    assert len(xs) >= 2 and xs == sorted(xs) and xs[0] == 100
    assert {res["laid"][n][1] for n in res["nodes"]} == {50}


def test_a_modifier_a_voice_and_a_macro_are_added_and_dropped(rig):
    mod = _send(rig, Command("add_node", "modifier", {"of": "smooth", "at": [5, 5]}))
    assert mod.ok, mod.refusal
    mid = mod.results[0]["nodes"][0]
    assert rig.table.modifier(mid) is not None and rig.loaded_patch.layout[mid] == [5, 5]
    lfo = _send(rig, Command("add_node", "lfo"))
    assert lfo.ok, lfo.refusal
    vid = lfo.results[0]["nodes"][0]
    assert f"{vid}.depth" in rig.reg and lfo.results[0]["laid"] == {}
    macro = _send(rig, Command("add_node", "macro", {"of": "macro.3"}))
    assert macro.ok and rig.table.macros["macro.3"].label == "macro 3"
    for nid in (mid, vid, "macro.3"):
        assert _send(rig, Command("drop", nid)).ok, nid
    assert rig.table.modifier(mid) is None and f"{vid}.depth" not in rig.reg
    assert "macro.3" not in rig.table.macros


def test_a_lane_envelope_is_kept_and_a_performer_deletes_no_value_node(rig):
    kept = _send(rig, Command("drop", "env.1"))
    assert not kept.ok and kept.refusal.code == "refused"
    assert "is a sequencer lane's envelope: it stays" in kept.refusal.words
    mod = _send(rig, Command("add_node", "modifier", {"of": "smooth"}))
    mid = mod.results[0]["nodes"][0]
    t = rig.api.hello("telephone")
    got = _send(rig, Command("drop", mid), by=t)
    assert not got.ok and got.refusal.code == "role"
    assert not _send(rig, Command("add_node", "modifier", {"of": "smooth"}), by=t).ok
    assert rig.table.modifier(mid) is not None


def test_a_modifier_goes_onto_no_picture_cable_and_needs_a_table(rig, monkeypatch):
    from hyperspace.surface import nodes
    wire = next(w for w in _doc(rig)["wires"] if w["to"].startswith("output.all"))
    got = _send(rig, Command("add_node", "modifier", {"of": "smooth",
                                                       "into": [wire["from"], wire["to"]]}))
    assert not got.ok and got.refusal.words == "a modifier goes onto no picture cable"
    edit = rig.api.spawn_edit
    monkeypatch.setattr(rig.api, "spawn_edit", lambda deck: setattr(e := edit(deck), "table", None) or e)
    monkeypatch.setattr(nodes, "table_of", lambda deck: None)
    none = _send(rig, Command("add_node", "modifier", {"of": "smooth"}))
    assert not none.ok and none.refusal.words == "no binding table to hold a modifier"


def test_a_full_bank_is_refused_in_its_words(rig):
    bank = rig.deck.router.lfos
    while bank.can_add():
        bank.add()
    got = _send(rig, Command("add_node", "lfo"))
    assert not got.ok and "the most there can be" in got.refusal.words


def test_a_node_verb_read_under_another_epoch_is_refused(rig):
    epoch = rig.api.epoch_of(rig.deck)
    assert _send(rig, Command("add_node", "effect", {"of": "wobble"}), epoch=epoch).ok
    stale = _send(rig, Command("add_node", "effect", {"of": "wobble"}), epoch=epoch)
    assert not stale.ok and stale.refusal.code == "stale-epoch"


# ---- set_node

def test_black_is_clear_and_a_composites_blend_are_set_as_one_step_each(rig):
    _send(rig, Command("add_node", "composite"))
    got = _send(rig, Command("set_node", "render:composite.1", {"blend": "add"}), label="blend")
    assert got.ok, got.refusal
    entry = next(e for e in _doc(rig)["nodes"] if e.get("kind") == "composite")
    assert entry.get("blend") == "add"
    key = _send(rig, Command("set_node", "render:composite.1", {"key": True}))
    assert key.ok and "composite.1" in _doc(rig).get("keys", [])
    _frame(rig, SETTLE)
    rig.undo.undo()
    assert "composite.1" not in _doc(rig).get("keys", [])
    bad = _send(rig, Command("set_node", "render:composite.1", {"key": "yes"}))
    assert not bad.ok and bad.refusal.code == "bad-value"
    missing = _send(rig, Command("set_node", "render:nope.2", {"blend": "add"}))
    assert not missing.ok
    before = _doc(rig)
    wrong = _send(rig, Command("set_node", "render:composite.1", {"draw": "lines"}))
    assert not wrong.ok and wrong.refusal.words == "composite.1 has no draw" and _doc(rig) == before


# ---- the reads

def test_a_nodes_menu_says_its_settings_and_why_its_delete_is_kept(rig):
    _send(rig, Command("add_node", "composite"))
    menu = rig.api.node_menu(rig.panel_client, "render:composite.1")
    assert menu["render"]["kind"] == "composite" and "add" in menu["render"]["blends"]
    assert menu["render"]["keyable"] and not menu["render"]["keyed"]
    assert not menu["removable"] and menu["kept"] is None
    env = rig.api.node_menu(rig.panel_client, "env.1")
    assert "it stays" in env["kept"] and env["render"] is None


def test_the_modulators_read_lists_the_voices_and_macros_and_marks_a_param(rig):
    vid = _send(rig, Command("add_node", "lfo")).results[0]["nodes"][0]
    _send(rig, Command("route", "shape.1.bright", {"source": f"lfo:{int(vid[4:]) - 1}"}))
    got = rig.api.modulators(rig.panel_client, "shape.1.bright")
    voice = next(v for v in got["lfo"]["voices"] if v["id"] == vid)
    assert voice["pin"].startswith("out:") and voice["on"] and got["lfo"]["refusal"] is None
    assert not rig.api.modulators(rig.panel_client)["lfo"]["voices"][0]["on"]
    assert any(m["id"] == "macro.3" and m["empty"] and not m["on"] for m in got["macros"])


def test_the_onto_read_names_the_cables_no_node_goes_onto_and_the_inlets(rig):
    rig.api.graph(rig.panel_client)
    view = rig.api.graph(rig.panel_client)
    refused = rig.api.onto_refusals(rig.panel_client)
    render = {c.id for c in view.cables if c.kind == "render"}
    assert set(refused) <= render
    assert rig.api.inlets("composite") == ["under", "over"] and rig.api.inlets("nope") == []


def test_the_lfo_read_is_the_voices_settings_phase_and_shape_as_values(rig):
    vid = _send(rig, Command("add_node", "lfo")).results[0]["nodes"][0]
    _frame(rig, 3)
    lf = rig.lfos.voice(int(vid.split(".")[1]))
    got = rig.api.lfo(rig.panel_client, vid, 8)
    assert set(got) == {"synced", "sync", "rate", "depth", "x", "out", "wave"}
    assert got["out"] == lf.out and got["x"] == lf.x and got["depth"] == lf.depth
    assert got["wave"] == [lf.wave_at(k / 8) for k in range(8)] + [lf.wave_at(1.0 - 1e-9)]
    assert all(isinstance(v, (bool, int, float, list)) for v in got.values())
    assert rig.api.lfo(rig.panel_client, "env.1", 8) is None
    assert rig.api.lfo(rig.panel_client, "lfo.99", 8) is None
    for bad in ((vid, 0), (vid, True), (vid, 10**6), ("", 8)):
        assert rig.api.lfo(rig.panel_client, *bad).code == "bad-command"


def test_the_graph_read_says_how_a_picture_node_goes_onto_a_cable(rig):
    _send(rig, Command("add_node", "composite"))
    view = rig.api.graph(rig.panel_client)
    comp, scene = view.node("render:composite.1"), view.node("render:scene")
    assert comp.words.asks == ("under", "over") and not comp.words.source and comp.words.never == ""
    assert "does not go onto a cable" in scene.words.never
    assert comp.words.needs in ("a picture", "a field")
    lp, show = view.layouts
    assert lp.token != show.token and lp.places == rig.loaded_patch.layout
    assert lp.serial == getattr(rig.loaded_patch, "layout_serial", 0)
