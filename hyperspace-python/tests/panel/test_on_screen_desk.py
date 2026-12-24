"""The APC40 drawn from the live table: what it lights is the layer that is up and the invariant
controls, with no MIDI device; one glyph and one cell for every control."""

from __future__ import annotations

import pytest
from support.midi import cc, push
from support.midi import rig as midi_rig  # noqa: F401 — the MIDI adapter's rig
from support.patches import example
from support.ui_shell import deck_of, frame, rig  # noqa: F401 — the headless panel fixture
from support.wire import heard

from hyperspace import apc40, routing, ui_client, ui_desk, ui_nav
from hyperspace.midi import PICKUP_TOL
from hyperspace.routing import Binding
from hyperspace.surface import desks


def _protocol_sources() -> set[str]:
    """Every control the protocol table in apc40.py names, as a source."""
    per_track = [*apc40.N_CLIP, apc40.N_CLIPSTOP, apc40.N_SELECT, apc40.N_ACTIVATOR,
                 apc40.N_SOLO, apc40.N_ARM]
    one = [*apc40.N_SCENE, apc40.N_STOP_ALL, apc40.N_MASTER_SEL, apc40.N_SHIFT,
           *apc40.OTHER_BUTTONS]
    out = {f"note:{ch}:{n}" for ch in range(8) for n in per_track}
    out |= {f"note:0:{n}" for n in one}
    out |= {f"cc:{ch}:{apc40.CC_FADER}" for ch in range(8)}
    out |= {f"cc:0:{n}" for n in (apc40.CC_MASTER, apc40.CC_XFADE, apc40.CC_CUE)}
    out |= {f"cc:0:{n}" for n in apc40.TRACK_KNOBS} | {f"cc:*:{n}" for n in apc40.DEVICE_KNOBS}
    return out


def _fine_control() -> apc40.Control:
    number, ch = apc40.FINE
    return apc40.controls(f"note:{ch}:{number}")[0]


def _glyphs(table, layer) -> set[str]:
    """The glyphs of the controls the table's enabled invariant rows and `layer`'s rows name."""
    return {c.glyph for b in table.midi() if b.enabled and b.layer in (None, layer)
            for c in apc40.controls(b.source)}


def _shown(panel) -> dict:
    """{glyph: row} the desk draws, read afresh: the client's frame first, as the panel's starts,
    and its reads heard."""
    c = ui_client.of(panel)
    c.frame()
    return heard(c, lambda: ui_desk.lit_cached(panel))


def _now(panel, glyph: str) -> tuple:
    """(row, what it shows now) of the control `glyph` (`ui_desk._live`)."""
    shown = _shown(panel)
    b = shown[glyph]
    return b, ui_desk._live(panel, ui_client.of(panel).desk(), {glyph: b})[glyph]


def _sent_cc(r, n, channel=0):
    return [m.value for m in r.out.sent
            if m.type == "control_change" and m.control == n and m.channel == channel]


def test_the_desk_lights_the_live_layers_rows_and_follows_an_edit(rig, midi_rig):  # noqa: F811
    panel, table = rig.panel, rig.router.table
    assert panel.midi is None
    frame(panel)
    fine = {c.glyph for c in apc40.controls(f"note:{apc40.FINE[1]}:{apc40.FINE[0]}")}
    invariant = {c.glyph for b in table.midi() if b.enabled and b.layer is None
                 for c in apc40.controls(b.source)}
    assert invariant
    for layer in ("preset", "global"):
        table.set_layer(layer)
        lit = set(desks.lit(table)) | fine
        assert lit == _glyphs(table, layer) | fine, layer
        assert invariant <= lit, layer
        # …and the panel's own buttons beside them: DEVICE ON/OFF and DETAIL VIEW
        own = {c.glyph for r in ui_nav.desk_rows(panel, layer) for c in apc40.controls(r.source)}
        assert own and not own & lit
        assert set(_shown(panel)) == lit | own
    (device_on,) = apc40.controls(f"note:0:{apc40.N_DEVICE_ON}")
    b, now = _now(panel, device_on.glyph)
    assert now["says"] == ui_desk.text(deck_of(panel).reg, b) == "Control panel"
    panel.open = True
    assert ui_desk.led(*_now(panel, device_on.glyph)) is not None
    panel.open = False
    assert ui_desk.led(*_now(panel, device_on.glyph)) is None
    panel.open = True
    table.set_layer("preset")
    # a removal, a bind and a disable show on the next frame: the read's mark moves with
    # the table's serials
    assert "K6" in _shown(panel)
    k6 = next(b for b in table.desk() if b.source == "cc:0:53")
    table.remove(k6)
    assert "K6" not in _shown(panel)
    table.bind(Binding("cc:0:53", "shape.1.speed", "abs", feedback="ring", layer="preset"),
               write=False)
    assert _shown(panel)["K6"].target == "shape.1.speed"
    c = _fine_control()
    table.bind(Binding(c.source, "shape.1.points", "toggle", feedback="led", layer="preset"),
               write=False)
    frame(panel)
    assert _shown(panel)[c.glyph].target == "shape.1.points"
    table.enable(next(x for x in table.bindings if x.source == c.source), False)
    assert _shown(panel)[c.glyph].target == routing.FINE_PARAM

    # a retargeted desk row redraws; it is no load, so every fader keeps its catch
    t, reg = midi_rig.midi.table, midi_rig.reg
    reg["output.dim"].set_norm(0.5)
    midi_rig.midi.poll()
    push(midi_rig, cc(apc40.CC_MASTER, 64))
    fader = next(b for b in midi_rig.midi.bindings if b.target == "output.dim")
    assert fader.caught
    knob = next(b for b in t.desk() if b.number == 0x30)
    midi_rig.out.sent.clear()
    t.move_route(knob, target="shape.1.speed")
    midi_rig.midi.poll()
    assert fader.caught
    assert _sent_cc(midi_rig, 0x30) == [round(reg["shape.1.speed"].norm * 127)]
    push(midi_rig, cc(apc40.CC_MASTER, 30))
    assert reg["output.dim"].norm == pytest.approx(30 / 127, abs=PICKUP_TOL)


def test_each_desk_control_has_one_unique_glyph_and_one_cell(rig):  # noqa: F811
    srcs = [c.source for c in apc40.LAYOUT]
    assert len(srcs) == len(set(srcs)) == 137
    assert set(srcs) == _protocol_sources()
    notes = {v for k, v in vars(apc40).items() if k.startswith("N_") and isinstance(v, int)}
    notes |= {n for k, v in vars(apc40).items() if k.startswith("N_") and isinstance(v, list)
              for n in v}
    assert notes <= {int(s.rsplit(":", 1)[1]) for s in srcs if s.startswith("note:")}
    for c in apc40.LAYOUT:
        assert c.kind in ("knob", "fader", "button", "grid"), c
        assert apc40.control_name(c.source) == c.name, c
    cs = apc40.LAYOUT
    for i, a in enumerate(cs):
        assert a.w > 0 and a.h > 0 and a.x >= 0 and a.y >= 0, a
        for b in cs[i + 1:]:
            apart = (a.x + a.w <= b.x or b.x + b.w <= a.x
                     or a.y + a.h <= b.y or b.y + b.h <= a.y)
            assert apart, f"{a} overlaps {b}"
    gs = [c.glyph for c in cs]
    assert len(set(gs)) == len(gs) and max(map(len, gs)) <= 5
    g = apc40.glyph
    for c in cs:                        # a one-channel control's glyph is the same on any channel
        rest = c.source.partition(":")[2]
        num = rest.rpartition(":")[2]
        assert g(c.source) == c.glyph
        if c.source.startswith("cc:") and int(num) in apc40.DEVICE_KNOBS:
            assert g(f"cc:*:{num}") == g(f"cc:3:{num}") == c.glyph
    assert g("cc:*:48") == g("cc:0:48") == apc40.controls("cc:0:48")[0].glyph
    assert g("cc:99:99") is None and g("key:A") is None and g("note:0:1") is None
    # the glyph scheme, and a row on a whole strip
    assert {f"K{k}" for k in range(1, 9)} | {f"D{k}" for k in range(1, 9)} <= set(gs)
    assert {f"S{k}" for k in range(1, 9)} | {"SM", "X", "C", "⇧"} <= set(gs)
    assert {f"B{k}" for k in range(1, 23)} <= set(gs)
    assert {f"G{r}·{c}" for r in range(1, 11) for c in range(1, 9)} <= set(gs)
    assert {f"G{r}·9" for r in range(1, 8)} <= set(gs)
    assert g("cc:*:16") == g("cc:0:16") == g("cc:5:16") == "D1"
    assert g("cc:0:48") == g("cc:*:48") == "K1"
    assert g("cc:3:7") == "S4" and g("note:2:50") == "G8·3" and g("note:0:82") == "G1·9"
    assert g("note:0:98") == "⇧" and g("note:0:99") == "B20" and g("cc:0:15") == "X"
    assert g("note:*:53") == "G1·*" and g("cc:*:7") == "S*"
    assert g("cc:0:99") is None
    assert apc40.named("cc:*:18") == "D3 (device knob 3)"
    # every row shipped lands on a control with a glyph
    table = rig.router.table
    shipped = [("DEFAULT_MAP", b["source"]) for b in apc40.DEFAULT_MAP]
    shipped += [("factory desk", b.source) for b in routing.factory_desk()]
    shipped += [("meta table", b.source) for b in table.bindings
                if b.is_midi and routing.is_meta_row(b)]
    shipped += [("built patch", r["source"]) for r in example()["desk"]]
    shipped += [("loaded patch", b.source) for b in table.desk()]
    for name, source in shipped:
        assert apc40.glyph(source) is not None, (name, source)


def test_send_b_draws_as_fine_unless_a_row_takes_it(rig):  # noqa: F811
    panel, table = rig.panel, rig.router.table
    c = _fine_control()
    b, now = _now(panel, c.glyph)
    assert b.target == routing.FINE_PARAM and c.glyph not in desks.lit(table)
    assert "Fine" in now["says"]
    assert "unmapped" not in ui_desk.label(ui_client.of(panel).desk(), c, b, now)
    p = deck_of(panel).reg[routing.FINE_PARAM]
    assert ui_desk.led(*_now(panel, c.glyph)) is None
    p.set(True)
    assert ui_desk.led(*_now(panel, c.glyph)) is not None
    p.set(False)
    # a row of the table's on the button is drawn instead, and an off one gives way
    assert desks.is_fine(table, c.source)
    table.bind(Binding(c.source, "shape.1.points", "toggle", feedback="led", layer="preset"),
               write=False)
    row = next(x for x in table.bindings if x.source == c.source)
    assert not desks.is_fine(table, c.source) and desks.lit(table)[c.glyph] is row
    assert _shown(panel)[c.glyph].target == "shape.1.points"
    row.enabled = False
    assert desks.is_fine(table, c.source) and c.glyph not in desks.lit(table)
