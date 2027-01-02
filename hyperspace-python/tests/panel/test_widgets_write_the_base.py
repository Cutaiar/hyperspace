"""Every panel widget writes the param's base only: a modulated one shows its base as the handle,
the effective value as a ghost and its readout as base -> effective, and a drag, a click, a
double click or a typed value on the kit's fields lands on the base."""

from __future__ import annotations

import math

import pytest
from imgui_bundle import imgui
from support.analyzer import feed
from support.faces_view import copies_of
from support.pad_learn import ScriptedPad
from support.ui_shell import (
    INSTANCES_BODY,
    SHAPE_BODY,
    _selected_frame,
    build_rig,
    deck_of,
    frame,
    with_instances,
)
from support.wire import heard, settled
from ui_driver import Driver

from hyperspace import (
    graphmodel,
    tapers,
    ui,
    ui_client,
    ui_fields,
    ui_kit,
    ui_macro,
    ui_pattern,
    ui_routing,
)
from hyperspace.bands import CEIL
from hyperspace.field import NAMES
from hyperspace.params import Kind
from hyperspace.paramspec import Widget
from hyperspace.routing import Binding, Bindings, Router
from panel._1 import (
    SLIDERS,
    TALL,
    as_sliders,
    faces_page,
    hold,
    rows,
    shape_pane,
    strip,
)
from panel._3 import ANALYZER_NODE, list_analyzer

# ---- a modulated widget draws its base and a ghost ----


def _fader_toggle_and_enum(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        panel, reg = r.panel, r.reg
        frame(panel, SHAPE_BODY)
        assert panel.ghosts == 0
        bright = reg["shape.1.bright"]
        base = bright.base
        # a fader, a toggle (corner tick) and an enum (corner tick), one frame
        hold(reg, {"shape.1.bright": 0.2, "shape.1.faces": 1.0, "shape.1.form": 0.3})
        assert bright.modulated and bright.base == base and bright.value != base
        frame(panel)
        assert panel.ghosts == 3
        # the readout shows base -> effective
        assert panel._eff_text(panel._view(bright.id)) == bright.fmt(bright.value)
        assert panel._eff_text(panel._view("shape.1.faces")) == "on"
        # the frame nothing holds, the base comes back and the ghosts go
        reg.apply()
        frame(panel)
        assert not bright.modulated and panel.ghosts == 0


def _compact_slider(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "acid.1") as (r, _d, _st):
        hold(r.reg, {"acid.1.speed": 0.1})   # a _row on an effect's strip
        frame(r.panel)
        assert r.panel.ghosts == 1


def _fader_in_a_table(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        # a half-width slider and a fader, both on the view page
        hold(r.reg, {"shape.1.points_alpha": 0.1, "shape.1.bright": -0.1})
        frame(r.panel, SHAPE_BODY)
        assert r.panel.ghosts == 2


def _meta_param_draws_none(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        # a meta param's own pane draws no ghost, since no lane may drive one
        list_analyzer(r.panel)
        hold(r.reg, {"band.analyzer.gain": -0.1})
        _selected_frame(r.panel, ANALYZER_NODE)
        assert r.panel.ghosts == 0


def _pad_axis(tmp_path, monkeypatch):
    """A lane on one axis: the pad draws where it has it now (a ghost) beside the bases."""
    with strip(tmp_path, monkeypatch, "wave.1") as (r, d, _st):
        p = r.reg["wave.1.cx"]
        r.panel.ghosts = 0
        p.modulate(0.5)            # a lane's offset this frame, as the Router writes it
        d.run(d.wait(1))
        assert p.modulated and r.panel.ghosts >= 2              # the pad's ghost and the knob's
        assert p.base == 0.0                                    # the base is where it was


def _faces_input(tmp_path, monkeypatch):
    with faces_page(tmp_path, monkeypatch) as faces:
        p = faces.reg["pattern.1.mod.0"]
        p.modulate(0.2)
        faces.reg.apply()
        settled(faces.panel, faces.frame)
        assert p.modulated and faces.panel.ghosts >= 1


def _macro(tmp_path, monkeypatch):
    """A macro scales a route as its depth subscriber, so the row's scale combo offers every
    other continuous param (an analyzer's gain among them) and no macro, and the row shows the macro as a
    read-only chip. The macros are still targets like any other: on its own panel the knob a
    hand positions reads the effective value and draws a ghost."""
    with build_rig(tmp_path) as r:
        panel, reg = r.panel, r.reg
        client = ui_client.of(panel)
        ids = [p["id"] for p in heard(client, lambda: ui_routing._scales(panel))]
        assert "band.analyzer.gain" in ids and not any(i.startswith("macro.") for i in ids)
        assert all(reg[i].kind is Kind.CONTINUOUS and not reg[i].alias for i in ids)
        targets = heard(client, lambda: ui_routing._targets(panel))
        assert {p["id"] for p in targets} >= {f"macro.{k}" for k in range(1, 9)}
        # never the row's own target (a self-scaled push strobes)
        own = heard(client, lambda: ui_routing._scales(panel, "shape.1.bright"))
        assert "shape.1.bright" not in {p["id"] for p in own}
        table = Bindings([
            Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5),
            Binding("hand:0", "macro.2", "position"),
        ])
        table.set_macros({"macro.2": {"subs": [
            {"depth": {"source": "lane@analyzer:0", "target": "shape.1.bright"}, "from": 0.0, "to": 1.0}]}})
        router = deck_of(panel).router = Router(reg, table)
        client.frame()
        (row, _) = heard(client, client.routing)["routes"]
        assert row["scaled"] == ["macro.2"]
        router.feed("hand", [0.6])
        router.labels["hand"] = ["R height"]
        shown_as: list[str] = []
        real = ui_fields.readout
        monkeypatch.setattr(ui_fields, "readout",
                            lambda words, value: (shown_as.append(value), real(words, value))[1])
        # the macro's panel, where its knob is
        monkeypatch.setattr(type(panel), "_page_system", lambda p, dt: ui_macro.draw(p, "macro.2"))
        frame(panel, "system")
        assert panel.ghosts == 0 and "100 %" in shown_as and "→ 60 %" not in shown_as
        router.modulate()
        reg.apply()
        ui_client.frame(panel)  # the engine's change reaches the panel's reads at its next frame
        macro = reg["macro.2"]
        shown = panel._eff_text(heard(client, lambda: panel._view(macro.id)))
        assert macro.modulated and macro.text() == "100 %" and shown == "60 %"
        shown_as.clear()
        frame(panel)
        assert "→ 60 %" in shown_as                        # the knob, under a performer
        assert panel.ghosts == 1                       # its ghost (no route row here) …
        rows(panel)
        assert panel.ghosts == 1                       # … and the row's live hairline, on GRAPH
        router.feed("hand", None)
        router.modulate()
        reg.apply()
        frame(panel)
        assert not macro.modulated and panel.ghosts == 0


def _live_route_row(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        panel, reg, chain = r.panel, r.reg, r.chain
        # one route only: the factory table's push rows on the rotation rates would each draw
        # a ghost bar under a live lane; one row keeps the count about this row
        router = deck_of(panel).router = Router(reg, Bindings([Binding("lane@analyzer:1", "shape.1.bright",
                                                              "push", 0.5)]))
        chain.out[:] = 0.0
        chain.out[1] = CEIL * 0.5
        feed(router, chain)
        router.modulate()
        reg.apply()
        bright = reg["shape.1.bright"]
        assert bright.modulated
        key = graphmodel.row_key(router.table.routes()[-1])
        route = heard(ui_client.of(panel), lambda: ui_routing._route_of(panel, key))
        assert route["reading"] == pytest.approx(0.5)
        # the row, as GRAPH's side pane draws it, its reads in
        settled(panel, lambda: (ui_client.frame(panel), rows(panel)))
        assert panel.ghosts == 1                    # the live bar's red hairline
        feed(router, None)                          # the analyzer's lanes let go
        reg.apply()
        ui_client.of(panel).frame()
        key = graphmodel.row_key(router.table.routes()[-1])
        assert ui_routing._route_of(panel, key)["reading"] is None
        rows(panel)
        assert panel.ghosts == 0


GHOSTS = {
    "fader_toggle_and_enum": _fader_toggle_and_enum,
    "compact_slider": _compact_slider,
    "table_fader": _fader_in_a_table,
    "meta_param": _meta_param_draws_none,
    "pad_axis": _pad_axis,
    "faces_input": _faces_input,
    "macro": _macro,
    "live_route_row": _live_route_row,
}


@pytest.mark.parametrize("case", GHOSTS)
def test_a_modulated_widget_keeps_its_base_and_draws_the_effective_as_a_ghost(
        case, tmp_path, monkeypatch):
    GHOSTS[case](tmp_path, monkeypatch)


# ---- the readout ----


def _readout_of_a_fader(tmp_path, monkeypatch):
    from hyperspace.routing import Router

    with build_rig(tmp_path) as r:
        panel, reg = r.panel, r.reg
        bright = reg["shape.1.bright"]
        hold(reg, {"shape.1.bright": 0.2})
        base_text, effective_text = bright.fmt(bright.base), bright.fmt(bright.value)
        assert base_text != effective_text
        client = ui_client.of(panel)
        v = heard(client, lambda: panel._view(bright.id))
        assert heard(client, lambda: panel._performer(v)) == ""     # nothing owns it yet
        shown_base, shown_effective = (s.strip() for s in panel._mod_text(v).split("→"))
        assert (shown_base, shown_effective) == (base_text, effective_text)
        line = panel._mod_line(v)
        assert base_text in line and effective_text in line
        assert panel._hint(v, v) == line
        tipped = ui_client.ParamView({**v.rec, "tip": "How bright."}, v.e)   # a tip goes first
        hint = panel._hint(tipped, v)
        assert hint.startswith(tipped.tip) and hint.endswith(line)
        deck_of(panel).router = Router(reg, Bindings([Binding("hand:0", "shape.1.bright", "push", 0.3)]))
        deck_of(panel).router.feed("hand", [1.0])
        deck_of(panel).router.modulate()
        reg.apply()
        ui_client.frame(panel)  # the engine's change reaches the panel's reads at its next frame
        v = panel._view(bright.id)
        performer = heard(client, lambda: panel._performer(v))
        assert "hand 0" in performer and "+0.3" in performer
        base_text, effective_text = bright.fmt(bright.base), bright.fmt(bright.value)
        line = panel._mod_line(v)                              # the push moved the effective
        assert performer in line and base_text in line and effective_text in line
        deck_of(panel).router.labels["hand"] = ["L height"]             # the adapter's name for it
        ui_client.frame(panel)  # the engine's change reaches the panel's reads at its next frame
        assert "L height" in panel._performer(v) and "hand 0" not in panel._performer(v)
        speed = panel._view("shape.1.speed")
        assert panel._performer(speed) == ""                   # owned by nothing
        assert panel._hint(tipped, speed) == tipped.tip         # not modulated: the tip
        frame(panel, SHAPE_BODY)                                   # draws with a router attached
        assert panel.ghosts == 1


def _readout_stays_in_its_column(tmp_path, monkeypatch):
    """`base -> effective` at its widest (-0.50 -> -0.25) is two lines, each inside the knob's
    column, never past the pane."""
    from hyperspace import ui_fields

    drawn = []
    real = ui_fields.text

    def rec(dl, x, y, h, s, font, size, col):
        w = real(dl, x, y, h, s, font, size, col)
        drawn.append((s, x, x + w))
        return w
    monkeypatch.setattr(ui_fields, "text", rec)
    with strip(tmp_path, monkeypatch, "prism.1") as (r, d, _st):
        p = r.reg["prism.1.cx"]
        p.set_value(-0.5)
        p.modulate(0.125)                            # a lane's offset: -0.50 -> -0.25
        drawn.clear()
        d.run(d.wait(1))
        kx0, _ky0, kx1, _ky1 = d.rect("prism.1.cx")
        cx = (kx0 + kx1) / 2
        lines = [t for t in drawn if "→" in t[0] or t[0] == "-0.50"]
        assert any(t[0].startswith("→") for t in lines), drawn
        for _s, a, b in lines:
            assert cx - ui.KNOB_COL / 2 - 1 <= a and b <= cx + ui.KNOB_COL / 2 + 1


READOUTS = {"fader": _readout_of_a_fader, "knob_column": _readout_stays_in_its_column}


@pytest.mark.parametrize("case", READOUTS)
def test_the_modulated_readout_is_base_then_effective_and_names_the_performer(
        case, tmp_path, monkeypatch):
    READOUTS[case](tmp_path, monkeypatch)


# ---- the kit's knobs, faders and pad ----


def _bipolar_fader(r, d):
    real = ui_client.ParamView.widget.fget
    with pytest.MonkeyPatch.context() as mp:                 # no effect ships a fader to drag
        mp.setattr(ui_client.ParamView, "widget", property(
            lambda v: Widget.SLIDER if v.id == "kaleido.1.swirl" else real(v)))
        swirl = r.reg["kaleido.1.swirl"]
        assert swirl.value == 0 and swirl.norm == 0.5        # at rest, the thumb is the detent
        d.run(d.wait(3), d.slide("kaleido.1.swirl", 0.9), d.park())
        assert swirl.value > 1.0
        d.run(d.slide("kaleido.1.swirl", 0.505), d.park())   # within the detent: on it
        assert swirl.value == 0.0
        d.run(d.enter("kaleido.1.swirl", 0.01))              # a typed value is not snapped
        assert swirl.value == pytest.approx(0.01)


def _double_click_held_into_a_drag(r, d):
    cx = r.reg["prism.1.cx"]
    cx.set_value(0.6)
    d.run(d.wait(1))
    x, y = d.centre("prism.1.cx")
    d.run(d.click((x, y)), d.press(True))       # the second press, held
    assert cx.value == 0.0
    d.run(d.move((x, y - 2)), d.press(False), d.park())
    assert cx.value == pytest.approx(0.02, abs=0.005)    # 2 px of a 200 px throw over -1...1


def _knob_turns_one_axis(r, d):
    cx, cy, amt = (r.reg[f"zoomblur.1.{k}"] for k in ("cx", "cy", "amount"))
    before = (cy.value, amt.value)
    x, y = d.centre("zoomblur.1.cx")
    d.run(d.move((x, y)), d.press(True), d.move((x, y - 100), 5), d.press(False), d.park())
    assert cx.value == pytest.approx(0.0 + 2 * 0.5, abs=0.05)    # half the throw up: +1
    assert (cy.value, amt.value) == before
    d.run(d.click("zoomblur.1.cx"), d.click("zoomblur.1.cx"), d.park())
    assert cx.value == 0.0
    # the volume's third knob: the tapered amount, turned up
    x, y = d.centre("zoomblur.1.amount")
    d.run(d.move((x, y)), d.press(True), d.move((x, y - 40), 4), d.press(False), d.park())
    assert amt.value > before[1]


def _pad_drag(r, d):
    cx, cy = r.reg["prism.1.cx"], r.reg["prism.1.cy"]
    for pid in ("prism.1.cx", "prism.1.cy"):
        d.rect(pid)                                          # each axis keeps its own knob
    x0, y0, x1, y1 = d.rect("pad.prism.1.cx")
    assert x1 - x0 >= 120 and abs((x1 - x0) - (y1 - y0)) < 1   # a square, stage-sized
    d.run(d.move("pad.prism.1.cx"), d.press(True),
          d.move((x0 + 0.75 * (x1 - x0), y0 + 0.25 * (y1 - y0)), 6), d.press(False), d.park())
    assert cx.value == pytest.approx(0.5, abs=0.02)        # right of centre
    assert cy.value == pytest.approx(0.5, abs=0.02)        # up is +
    d.run(d.click((x0 + 1, y1 - 1)), d.park())               # the bottom-left corner
    assert cx.value == pytest.approx(-1, abs=0.02) and cy.value == pytest.approx(-1, abs=0.02)


KITS = {
    "bipolar_fader": ("kaleido.1", _bipolar_fader),
    "double_click_into_a_drag": ("prism.1", _double_click_held_into_a_drag),
    "knob": ("zoomblur.1", _knob_turns_one_axis),
    "pad": ("prism.1", _pad_drag),
}


@pytest.mark.parametrize("case", KITS)
def test_a_drag_or_double_click_on_the_kits_knobs_faders_and_pad_writes_their_base(
        case, tmp_path, monkeypatch):
    sel, body = KITS[case]
    with strip(tmp_path, monkeypatch, sel) as (r, d, _st):
        body(r, d)


# ---- the kit's slider fields, on the shape's panel ----


def _drag_moves_each_slider(r, d):
    for pid in SLIDERS:
        p = r.reg[pid]
        p.set_value(p.lo + (p.hi - p.lo) * 0.25 if not p.log else math.sqrt(p.lo * p.hi) / 2)
        before = p.base
        d.run(d.wait(2))      # the controls where they are after the write
        x, y = d.centre(pid)
        d.run(d.move((x - 30, y)), d.press(True), d.move((x + 30, y), 6), d.press(False),
              d.park())
        assert p.base > before, pid


def _press_lands_where_the_thumb_is_drawn(r, d):
    """A press at a point of the track leaves the thumb's centre under it (to imgui's 2 px grab
    padding)."""
    p = r.reg["shape.1.points_alpha"]
    thumb = ui_kit.mod("tokens").SLIDER["thumb"]
    for u in (0.2, 0.75):
        d.run(d.wait(2))      # (a write dirties the patch: the strip above can move the body)
        x0, y0, x1, y1 = d.rect("shape.1.points_alpha")
        at = x0 + thumb / 2 + (x1 - x0 - thumb) * u
        d.run(d.click((at, (y0 + y1) / 2)), d.park())
        drawn = x0 + thumb / 2 + (x1 - x0 - thumb) * p.norm
        assert abs(drawn - at) <= 2.5, (u, drawn, at)


def _ctrl_click_types_a_value(r, d):
    d.run(d.enter("shape.1.points_alpha", 0.25), d.park())
    assert r.reg["shape.1.points_alpha"].base == pytest.approx(0.25)
    d.run(d.enter("shape.1.rate.XY", 0.5), d.park())
    assert r.reg["shape.1.rate.XY"].base == pytest.approx(0.5)


SLIDER_FIELDS = {
    "drag": _drag_moves_each_slider,
    "press_at_the_thumb": _press_lands_where_the_thumb_is_drawn,
    "ctrl_click_types": _ctrl_click_types_a_value,
}


@pytest.mark.parametrize("case", SLIDER_FIELDS)
def test_a_kit_slider_press_drag_or_typed_value_writes_its_base(case, tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        as_sliders(monkeypatch, *SLIDERS, "shape.1.points_alpha")
        d.run(d.wait(2))
        SLIDER_FIELDS[case](r, d)


# ---- tapers ----

ALL_TAPERS = {
    "T_TRIM": tapers.T_TRIM,
    "T_DEPTH": tapers.T_DEPTH,
    "T_DRIVE": tapers.T_DRIVE,
    "T_DYN": tapers.T_DYN,
    "T_BRIGHT": tapers.T_BRIGHT,
    "T_SPEED": tapers.T_SPEED,
    **{k.key: k.t for k in tapers.KNOBS},
}


@pytest.mark.parametrize("name", ALL_TAPERS, ids=str)
def test_every_taper_round_trips_a_fader_position(name):
    """The law: unmap(map(p)) == p over the whole throw, every taper."""
    t = ALL_TAPERS[name]
    for p in range(t.steps + 1):
        assert t.unmap(t.map(p)) == p, f"{name} walks sideways at position {p}"


# ---- a click on a section control in the pane ----


def _fake_pick(monkeypatch, pick: dict[str, int]) -> None:
    """Every enum in `pick` (param id -> index) is chosen the frame it is drawn: through imgui's
    combo, or, on the kit (`ui_fields.select`), its Select."""
    def chosen(label, cur, *a, **kw):
        pid = label.rpartition("##")[2]
        return (pid in pick, pick.get(pid, cur))
    monkeypatch.setattr(imgui, "combo", chosen)
    if ui_kit.ready() or ui_kit.enabled():
        interact = ui_kit.mod("interact")
        real = interact.select

        def select(ui, key, *a, **kw):
            out = real(ui, key, *a, **kw)
            return (str(pick[key]), out[1]) if key in pick else out
        monkeypatch.setattr(interact, "select", select)


def _pick_the_stick_feel_on_system(tmp_path, monkeypatch):
    """The stick feel stays the meta controller's, on SYSTEM: an enum, so a combo."""
    _fake_pick(monkeypatch, {"desk.pad.feel": 2})
    with build_rig(tmp_path) as r:
        r.panel.pad = ScriptedPad()
        frame(r.panel, "system")
        frame(r.panel, "system")                 # the choice lands in the slot after the frame
        assert r.reg["desk.pad.feel"].text() == "spring"


PANE = {"stick_feel_pick": _pick_the_stick_feel_on_system}


@pytest.mark.parametrize("case", PANE)
def test_a_click_on_a_section_control_in_the_pane_writes_the_base(case, tmp_path, monkeypatch):
    PANE[case](tmp_path, monkeypatch)


# ---- the copies' controls on the shape's panel ----


@pytest.mark.slow
def test_the_instancing_nodes_controls_answer_mouse_and_keys_by_param_id(
        tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        # the real route: the instancing node selected (the frame copies the
        # shape through it), its panel in the pane, the window tall enough to
        # hold the whole of it
        with_instances(r.loaded_patch)
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, TALL)
        d = Driver(step=lambda: frame(r.panel, INSTANCES_BODY))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        v, reg = r.view, r.reg
        d.run(d.enter("instances.1.count", 12))                 # Ctrl+click, type, Enter
        assert copies_of(v).count == 12
        assert not copies_of(v).fit
        d.run(d.click("instances.1.fit"), d.park())
        assert copies_of(v).fit
        d.run(d.pick("instances.1.layout", NAMES.index("fcc")))
        assert NAMES[copies_of(v).layout] == "fcc"
        d.run(d.wait(1))                                     # the lattice's depth slider appears
        d.run(d.slide("instances.1.perspective", 1.0), d.park())
        assert copies_of(v).perspective > 0.9
        d.run(d.enter("instances.1.perspective", 0.25))
        assert copies_of(v).perspective == pytest.approx(0.25)
        d.run(d.pick("instances.1.layout", NAMES.index("grid")))
        assert copies_of(v).layout == 0
        d.run(d.click("instances.1.fit"), d.park())
        assert not copies_of(v).fit
        assert reg["instances.1.count"].value == 12             # nothing else moved


# ---- the faces pattern panel's chips ----


def _a_mode_chip(faces, monkeypatch):
    p = faces.reg["pattern.1.mode"]
    for k in (7, 3, 0, 11):
        faces.click(f"mode.{k}")
        assert p.base == k
        faces.frame()
        # only the flat fill explains itself on the pane; a mode's line is its mark's hover
        assert (ui_pattern.FLAT_NOTE in faces.texts) == (k == 0), ui_pattern.MODES[k].name
        assert ui_pattern.MODES[k].about not in faces.texts


def _prev_and_next(faces, monkeypatch):
    p = faces.reg["pattern.1.mode"]
    p.set(len(ui_pattern.MODES) - 1)
    faces.frame()                   # the engine's change reaches the panel's reads at its next frame
    faces.click("next.pattern.1.mode")
    assert p.base == 0
    faces.click("prev.pattern.1.mode")
    assert p.base == len(ui_pattern.MODES) - 1


def _faces_off_mend(faces, monkeypatch):
    f = faces.reg["shape.1.faces"]
    f.set(False)
    faces.frame()
    assert ui_pattern.FACES_OFF in faces.texts
    faces.click("idle.shape.1.faces")
    assert f.base is True
    faces.frame()
    assert ui_pattern.FACES_OFF not in faces.texts


def _neutral_and_all_neutral(faces, monkeypatch):
    ps = [faces.reg[f"pattern.1.mod.{k}"] for k in range(ui_pattern.N_INPUTS)]
    for k, p in enumerate(ps):
        p.set_value(0.2 + 0.3 * k)
    faces.click("neutral.pattern.1.mod.2")
    assert ps[2].base == 1.0 and ps[0].base == pytest.approx(0.2)
    sent = []
    client = faces.panel.client
    real = client.send_batch
    monkeypatch.setattr(client, "send_batch", lambda b, *a: (sent.append(b), real(b, *a))[1])
    faces.click("neutral.all")
    assert [p.base for p in ps] == [1.0] * ui_pattern.N_INPUTS
    (batch,) = sent                                  # one batch: one undo step, named
    assert batch.label == ui_pattern.NEUTRAL_STEP
    assert [c.id for c in batch.commands] == [ps[k].id for k in range(ui_pattern.N_INPUTS) if k != 2]
    faces.click("neutral.all")                       # nothing to move: no step
    assert len(sent) == 1


CHIPS = {
    "mode_chip": _a_mode_chip,
    "prev_next": _prev_and_next,
    "faces_off_mend": _faces_off_mend,
    "neutral": _neutral_and_all_neutral,
}


@pytest.mark.parametrize("case", CHIPS)
def test_the_faces_page_chips_write_the_pattern_base_as_one_step(case, tmp_path, monkeypatch):
    with faces_page(tmp_path, monkeypatch) as faces:
        settled(faces.panel, faces.frame)           # the chips' reads in, as a pane open a frame before
        CHIPS[case](faces, monkeypatch)
