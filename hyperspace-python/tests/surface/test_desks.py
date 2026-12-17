"""The desk through the control API: a panel reads the first desk as its
diagram draws it (the layer up, the lit rows, what each shows now, a mark
that moves with the table), what a click on a control would do and what a
picked control is offered, and the table's MIDI rows as ROUTING lists them;
and picks a control, lets it go and completes an armed learn with Learn's
verbs, in the Learn's words. A performer may do none of it."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import apc40spec, surface, undo
from hyperspace.routing import Binding, desk_target
from hyperspace.surface import Batch, ClientsDevice, Command, desks, rows

BRIGHT = "shape.1.bright"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "desk", dry=dry), by)


def _source(glyph: str) -> str:
    return next(c.source for c in apc40spec.LAYOUT if c.glyph == glyph)


FINE = f"note:{apc40spec.FINE[1]}:{apc40spec.FINE[0]}"


def test_the_read_is_the_up_layers_lit_rows_and_its_mark_moves_with_the_table(rig):
    table = rig.table
    d = rig.api.desk(rig.panel)
    want = {c.glyph: b.target for b in table.active() if b.enabled
            for c in apc40spec.controls(b.source)}
    assert d["layer"] == table.layer == "preset"
    assert {g: r["target"] for g, r in d["rows"].items()} == {
        g: t for g, t in want.items() if g in d["rows"]}
    assert set(d["rows"]) == set(desks.lit(table)) and d["rows"]
    again = rig.api.desk(rig.panel)
    assert again["mark"] == d["mark"] and again["rows"] is d["rows"]   # built once a mark
    table.set_layer("global")
    up = rig.api.desk(rig.panel)
    assert up["mark"] != d["mark"] and up["layer"] == "global"
    assert up["layer_words"] == {"preset": "patch", "global": "global"}


def test_each_lit_control_says_what_it_does_and_shows_its_light_and_value_now(rig):
    table, reg = rig.table, rig.reg
    shift = apc40spec.glyph(f"note:0:{apc40spec.N_SHIFT}")
    d = rig.api.desk(rig.panel)
    assert d["live"][shift]["shade"] == "off"
    table.set_layer("global")
    assert rig.api.desk(rig.panel)["live"][shift]["shade"] == "on"
    table.set_layer("preset")
    knob = next(g for g, r in d["rows"].items() if r["feedback"] == "ring")
    pid = d["rows"][knob]["target"]
    reg[pid].set_norm(0.25)
    now = rig.api.desk(rig.panel)["live"][knob]
    assert now["norm"] == pytest.approx(0.25, abs=1e-3)
    assert now["says"] == desks.says(reg, desks.lit(table)[knob]) == (reg[pid].label or pid)


def test_the_fine_button_is_drawn_until_a_row_takes_it(rig):
    fine = rig.api.desk(rig.panel)["fine"]
    assert fine["row"]["target"] == "desk.fine" and fine["glyphs"] == [apc40spec.glyph(FINE)]
    assert "Fine" in fine["live"]["says"]
    rig.table.bind(Binding(FINE, "shape.1.points", "toggle", feedback="led", layer="preset"),
                   write=False)
    assert rig.api.desk(rig.panel)["fine"] is None


def test_what_a_click_would_do_is_read_before_it(rig):
    lrn = rig.deck.learn
    assert rig.api.desk_control(rig.panel)["picked"] is None
    k1, sm = _source("K1"), _source("SM")
    got = rig.api.desk_control(rig.panel, k1)
    assert got["why"] is None and not got["page"] and not got["fine"] and not got["accepts"]
    assert "invariant" in rig.api.desk_control(rig.panel, sm)["why"]
    got = rig.api.desk_control(rig.panel, FINE)
    assert got["fine"] and desks.FINE_OWNS in got["why"]
    lrn.pick(k1)
    assert rig.api.desk_control(rig.panel)["source"] == k1
    lrn.arm(BRIGHT, "desk")
    got = rig.api.desk_control(rig.panel, k1)
    assert got["learning"] == BRIGHT and got["accepts"] and got["picked"] is None
    lrn.arm(BRIGHT, "hand:left")
    assert not rig.api.desk_control(rig.panel, k1)["accepts"]
    assert rig.api.desk_control(rig.panel, 3).code == "bad-command"


def test_a_picked_control_is_offered_this_patchs_params_first_and_kept_while_it_stands(rig):
    rig.deck.learn.pick(_source("K1"))
    got = rig.api.desk_offer(rig.panel)
    ids = [pid for pid, _why in got["used"]] + [pid for _g, _w, ids in got["rest"] for pid in ids]
    assert ids and len(ids) == len(set(ids)) == len(got["labels"])
    assert all(desk_target(rig.reg[pid]) for pid in ids)
    assert all(word for _g, word, _ids in got["rest"])
    assert rig.api.desk_offer(rig.panel) is got
    rig.deck.learn.pick(_source("K2"))
    assert rig.api.desk_offer(rig.panel) is not got


def test_pick_picks_a_control_and_lets_it_go_with_no_undo_step(rig):
    lrn = rig.deck.learn
    before = len(labels(rig))
    d3 = _source("D3")
    assert _land(rig, Command("pick", args={"source": d3}), dry=True).ok and lrn.control is None
    got = _land(rig, Command("pick", args={"source": d3}))
    assert got.ok and got.results[0]["picked"] and lrn.control == d3
    assert _land(rig, Command("pick")).ok and lrn.control is None
    _land(rig, Command("pick", args={"source": d3}))
    assert _land(rig, Command("pick", args={"idle": 20.0})).ok and lrn.control is None
    assert lrn.last == "D3 let go — no click for 20 s" and not lrn.refused
    _frame(rig, SETTLE)
    assert len(labels(rig)) == before


def test_pick_on_the_fine_button_picks_nothing_and_says_whose_it_is(rig):
    lrn = rig.deck.learn
    got = _land(rig, Command("pick", args={"source": FINE}))
    assert got.ok and not got.results[0]["picked"] and lrn.control is None
    assert lrn.last == f"{apc40spec.glyph(FINE)}: {desks.FINE_OWNS}"
    assert _land(rig, Command("pick", args={"idle": 0})).refusal.code == "bad-value"


def test_a_pick_or_complete_names_its_control_in_words_and_complete_refuses_fine(rig):
    lrn = rig.deck.learn
    for verb in ("pick", "complete"):
        for source in (5, None, "", ["cc:0:48"]):
            if verb == "pick" and source is None:
                continue
            got = _land(rig, Command(verb, args={"source": source}))
            assert got.refusal.code == "bad-command", (verb, source)
    assert lrn.control is None
    lrn.arm(BRIGHT, "desk")
    before = len(rig.table.bindings)
    got = _land(rig, Command("complete", args={"source": FINE}))
    assert got.refusal.code == "refused" and desks.FINE_OWNS in got.refusal.words
    assert len(rig.table.bindings) == before and lrn.learning == BRIGHT


def test_a_deck_with_no_table_reads_its_words_alone(rig):
    rig.deck.table = None
    got = rig.api.desk(rig.panel)
    assert got == {"table": False, "deck": "", "on_air": True, "away": ""}
    assert rig.api.desk_offer(rig.panel) is None


def test_complete_learns_the_control_in_the_learns_own_step_and_its_words(rig):
    lrn = rig.deck.learn
    d5 = _source("D5")
    assert _land(rig, Command("complete", args={"source": d5})).refusal.code == "no-learn"
    lrn.arm(BRIGHT, "hand:left")
    assert _land(rig, Command("complete", args={"source": d5})).refusal.code == "bad-value"
    lrn.arm(BRIGHT, "desk")
    before = len(labels(rig))
    got = _land(rig, Command("complete", args={"source": d5}))
    assert got.ok and lrn.learning is None and lrn.last.startswith(f"learned {BRIGHT} ← D5")
    assert any(b.source == d5 and b.target == BRIGHT for b in rig.table.desk())
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == [f"learn {BRIGHT}"]
    lrn.arm(BRIGHT, "desk")
    got = _land(rig, Command("complete", args={"source": _source("SM")}))
    assert got.results[0]["refused"] and lrn.learning == BRIGHT


def test_a_performer_reads_no_desk_and_sends_no_pick(rig):
    t = rig.api.hello("telephone")
    assert rig.api.desk(t).code == "role" and rig.api.desk_control(t).code == "role"
    assert rig.api.desk_offer(t).code == "role"
    assert _land(rig, Command("pick", args={"source": _source("D3")}), by=t).refusal.code == "role"
    assert rig.deck.learn.control is None


def test_the_verbs_read_from_json():
    assert Command.from_json({"verb": "pick"}) == Command("pick")
    assert Command.from_json({"verb": "pick", "source": "cc:0:48"}) == Command(
        "pick", args={"source": "cc:0:48"})
    assert Command.from_json({"verb": "complete"}).code == "bad-command"
    assert Command.from_json({"verb": "pick", "source": 3}).code == "bad-command"


SECTIONS = ("desk", "dark", "invariant", "global")


def test_routings_lines_are_the_patch_rows_the_dark_controls_and_the_meta_controllers(rig):
    table = rig.table
    got = rig.api.desk_lines(rig.panel)
    assert got["layer"] == "preset" and got["picked"] is None and got["away"] == ""
    desk, midi = table.desk(), table.midi()
    assert [(ln["source"], ln["target"], ln["op"]) for ln in got["desk"]] == [
        (b.source, b.target, rows.op_words(b)) for b in desk] and desk
    first = desk[0]
    ln = got["desk"][0]
    assert ln["glyph"] == rows.glyph(table, first) and ln["says"] == first.describe()
    assert ln["name"] == desks.control_name(table, first) != first.describe()     # Akai's words
    assert ln["exists"] and ln["layer"] == "preset"
    assert [x["source"] for x in got["invariant"]] == [b.source for b in midi if b.layer is None]
    assert [x["source"] for x in got["global"]] == [b.source for b in midi if b.layer == "global"]
    assert [x["source"] for x in got["dark"]] == [f.source for f in desks.unmapped(table)]
    assert not any(x["marked"] for s in SECTIONS for x in got[s])
    assert rig.api.desk_lines(rig.panel)["desk"] == got["desk"]           # the same, read again
    assert _land(rig, Command("unmap", first.target, {"source": first.source})).ok
    again = rig.api.desk_lines(rig.panel)
    assert len(again["desk"]) == len(desk) - 1 and len(again["dark"]) == len(got["dark"]) + 1
    assert any(Binding(x["source"], "").overlaps(first) for x in again["dark"])


def test_the_picked_controls_line_is_marked_on_the_layer_that_is_up(rig):
    table, lrn = rig.table, rig.deck.learn
    first = table.desk()[0]
    lrn.pick(first.source)
    got = rig.api.desk_lines(rig.panel)
    assert got["picked"] == first.source
    assert [x["source"] for x in got["desk"] if x["marked"]] == [first.source]
    assert not any(x["marked"] for s in ("invariant", "global") for x in got[s])
    table.set_layer("global")                       # SHIFT on: the patch layer's lines are not up
    assert not any(x["marked"] for x in rig.api.desk_lines(rig.panel)["desk"])
    table.set_layer("preset")
    inv = next(b for b in table.midi() if b.layer is None)
    lrn.pick(inv.source)                            # an invariant row: marked on either layer
    for layer in ("preset", "global"):
        table.set_layer(layer)
        got = rig.api.desk_lines(rig.panel)
        assert inv.source in {x["source"] for x in got["invariant"] if x["marked"]}
        assert not any(x["marked"] for x in got["desk"])
    table.set_layer("preset")
    lrn.pick(None)
    assert not any(x["marked"] for s in SECTIONS for x in rig.api.desk_lines(rig.panel)[s])


def test_a_desk_line_on_a_param_the_registry_lacks_says_so(rig):
    table = rig.table
    first = table.desk()[0]
    first.target = "shape.9.gone"
    got = rig.api.desk_lines(rig.panel)
    assert [x["exists"] for x in got["desk"] if x["target"] == "shape.9.gone"] == [False]


def test_a_performer_reads_no_lines_and_a_deck_with_no_table_has_none(rig):
    t = rig.api.hello("telephone")
    assert rig.api.desk_lines(t).code == "role"
    bare = surface.Surface(deck=type("D", (), {"reg": rig.reg})())
    assert bare.desk_lines(bare.hello("panel", role=surface.PANEL)) is None
