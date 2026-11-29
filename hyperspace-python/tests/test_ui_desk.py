# ruff: noqa: F811 — `rig` is test_ui_shell's fixture, taken as each test's argument
"""The APC40 drawn on screen (plan 14 WP7, decision 25 (a)).

The layout (`apc40.LAYOUT`): one entry per control the protocol names,
none overlapping, a unique short glyph each, and a glyph for every MIDI
row shipped. The diagram (ui_desk.py): what it lights is the layer that
is up — the loaded patch's desk plus the invariant controls, then the
global layer after SHIFT — read from the table with no MIDI device. The
ROUTING rows print the glyph. Headless imgui, a library on tmp_path.
"""


from imgui_bundle import imgui
from test_ui_shell import (
    NARROW_CONTROL,
    _click,
    _learn_over,
    frame,
    rig,  # noqa: F401 — the headless panel fixture
)

from hyperspace import apc40, routing, ui, ui_desk
from hyperspace.app import CONTROL_SIZE
from hyperspace.learn import Learn
from hyperspace.routing import Binding

# ---------------------------------------------------------------- the layout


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


def test_one_layout_entry_per_protocol_control():
    """137 controls: 80 per-track buttons, the scene column, 22 other
    buttons and SHIFT, nine faders, the crossfader, the cue knob, 16 knobs;
    every note constant of the protocol table is on the layout."""
    srcs = [c.source for c in apc40.LAYOUT]
    assert len(srcs) == len(set(srcs)) == 137
    assert set(srcs) == _protocol_sources()
    notes = {v for k, v in vars(apc40).items() if k.startswith("N_") and isinstance(v, int)}
    notes |= {n for k, v in vars(apc40).items() if k.startswith("N_") and isinstance(v, list)
              for n in v}
    assert notes <= {int(s.rsplit(":", 1)[1]) for s in srcs if s.startswith("note:")}
    for c in apc40.LAYOUT:
        assert c.kind in ("knob", "fader", "button", "grid"), c
        assert apc40.control_name(c.source) == c.name, c        # Akai's name for every one


def test_no_two_layout_entries_overlap():
    cs = apc40.LAYOUT
    for i, a in enumerate(cs):
        assert a.w > 0 and a.h > 0 and a.x >= 0 and a.y >= 0, a
        for b in cs[i + 1:]:
            apart = (a.x + a.w <= b.x or b.x + b.w <= a.x
                     or a.y + a.h <= b.y or b.y + b.h <= a.y)
            assert apart, f"{a} overlaps {b}"


def test_glyphs_are_unique_and_short():
    gs = [c.glyph for c in apc40.LAYOUT]
    assert len(set(gs)) == len(gs)
    assert max(map(len, gs)) <= 5
    # the scheme of decision 25 (a)
    assert {f"K{k}" for k in range(1, 9)} | {f"D{k}" for k in range(1, 9)} <= set(gs)
    assert {f"S{k}" for k in range(1, 9)} | {"SM", "X", "C", "⇧"} <= set(gs)
    assert {f"B{k}" for k in range(1, 23)} <= set(gs)
    assert {f"G{r}·{c}" for r in range(1, 11) for c in range(1, 9)} <= set(gs)
    assert {f"G{r}·9" for r in range(1, 8)} <= set(gs)


def test_the_glyph_resolves_a_row_on_any_channel():
    g = apc40.glyph
    assert g("cc:*:16") == g("cc:0:16") == g("cc:5:16") == "D1"        # a device knob
    assert g("cc:0:48") == g("cc:*:48") == "K1"                          # a track knob
    assert g("cc:3:7") == "S4" and g("note:2:50") == "G8·3" and g("note:0:82") == "G1·9"
    assert g("note:0:98") == "⇧" and g("note:0:99") == "B20" and g("cc:0:15") == "X"
    assert g("note:*:53") == "G1·*" and g("cc:*:7") == "S*"               # a whole strip row
    assert g("cc:0:99") is None and g("key:A") is None and g("note:0:1") is None
    assert apc40.named("cc:*:18") == "D3 (device knob 3)"


# ---------------------------------------------------------------- the diagram


def test_the_diagram_follows_an_edit_and_needs_no_midi_device(rig):
    """The panel has no MIDI adapter; a learn-like bind and a removal show
    at once (the cache keys on the table's serials and rows)."""
    panel, table = rig.panel, rig.router.table
    assert panel.midi is None
    frame(panel)
    assert "K6" in ui_desk.lit_cached(panel, table)           # the fresh loadable patch's view faders
    k6 = next(b for b in table.desk() if b.source == "cc:0:53")
    table.remove(k6)
    assert "K6" not in ui_desk.lit_cached(panel, table)
    table.bind(Binding("cc:0:53", "view.speed", "abs", feedback="ring", layer="preset"),
               write=False)
    assert ui_desk.lit_cached(panel, table)["K6"].target == "view.speed"


def test_the_hover_names_glyph_param_layer_and_akais_name(rig):
    table = rig.router.table
    c = next(c for c in apc40.LAYOUT if c.glyph == "K1")
    b = ui_desk.lit(table)["K1"]
    assert ui_desk.label(table, c, b) == f"K1 · {b.target} · patch layer\ntrack knob 1"
    dark = next(c for c in apc40.LAYOUT if c.glyph == "B7")        # device ◀: no row
    assert "B7" not in ui_desk.lit(table)
    assert "unmapped — dark" in ui_desk.label(table, dark, None)
    # the clip-stop row is free since 2026-10-09 (an empty bank pad held saves)
    # but for track 8's, the desk's SAVE since plan 24 C1 (decision 18)
    assert ui_desk.lit(table)["G6·8"].target == "desk.save"
    for k in range(1, 8):
        c = next(c for c in apc40.LAYOUT if c.glyph == f"G6·{k}")
        assert c.glyph not in ui_desk.lit(table)
        assert "unmapped — dark" in ui_desk.label(table, c, None)
    s = next(c for c in apc40.LAYOUT if c.glyph == "⇧")
    assert ui_desk.label(table, s, ui_desk.lit(table)["⇧"]).startswith("⇧ · desk.shift · invariant")


def test_the_diagram_draws_on_both_layers_and_hides(rig, monkeypatch):
    """It draws with the cheat sheet on and off, and `ui.desk` hides it;
    the only widget id it adds is its header chip (the controls are
    hit-tested, not buttons)."""
    panel = rig.panel
    calls = []
    real = ui_desk.diagram
    monkeypatch.setattr(ui_desk, "diagram", lambda p: (calls.append(1), real(p))[1])
    ids: list[int] = []
    for fn in ("button", "invisible_button", "checkbox", "selectable"):
        orig = getattr(imgui, fn)

        def rec(label, *a, _real=orig, **k):
            ids.append(label)
            return _real(label, *a, **k)
        monkeypatch.setattr(imgui, fn, rec)
    for sheet in (True, False):
        panel.reg["ui.cheatsheet"].set(sheet)
        for layer in ("preset", "global"):
            rig.router.table.set_layer(layer)
            frame(panel)
    assert len(calls) == 4
    ids.clear()
    imgui.new_frame()
    real(panel)
    imgui.end_frame()
    assert ids == ["big##desk", "×##desk"]
    panel.reg["ui.desk"].set(False)
    frame(panel)
    assert len(calls) == 4


def test_the_close_chip_closes_the_desk_and_never_leaves_the_window_empty(rig):
    """The header's × turns `ui.desk` off; a panel the `big` chip hid comes
    back with it, so the control window is never left blank."""
    panel = rig.panel
    panel.reg["ui.panel"].set(False)
    ui_desk._close(panel)
    assert not panel.desk
    assert panel.open


def test_the_desk_does_not_jump_when_the_sheet_comes_up(rig, monkeypatch):
    """Plan 16 WP7: the sheet is off at launch, and the frame `/` first
    brings it up the desk is already where it stays — above the sheet's
    real height, not the height imgui gives a window it has not laid out."""
    panel = rig.panel
    rects = []
    real = ui_desk._body

    def body(p, table):
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        rects.append((pos.x, pos.y, size.x, size.y))
        return real(p, table)
    monkeypatch.setattr(ui_desk, "_body", body)
    assert panel.cheatsheet is False
    for _ in range(2):
        frame(panel)
    off = rects[-1]
    panel.reg["ui.cheatsheet"].set(True)
    for _ in range(3):
        frame(panel)
    first, second, third = rects[-3:]
    assert first == second == third
    assert first[1] < off[1] - 100                     # it moved up by a whole sheet, at once
    # …and the height it stands on is the sheet window's own, once laid out
    imgui.new_frame()
    imgui.begin("##cheatsheet")
    laid_out = imgui.get_window_height()
    imgui.end()
    imgui.end_frame()
    assert abs(panel._sheet_h - laid_out) <= 1.0
    panel.reg["ui.cheatsheet"].set(False)
    frame(panel)
    assert rects[-1] == off


# ------------------------------------------- plan 17 WP4: the desk, big

def test_the_desk_takes_the_room_it_has():
    """`room` (fork 1): left of the panel and never under `MIN_W`; the
    whole window with the panel hidden; above the cheat sheet with the
    panel open, beside it with the panel hidden; a layout unit never
    taller than it is wide."""
    room, E = ui_desk.room, ui_desk.EDGE
    display = tuple(float(v) for v in NARROW_CONTROL)             # 960 × 900
    panel_x = display[0] - ui.PANEL_W - 12

    def unit(w, h):
        return ((w - 2 * ui_desk.PAD) / apc40.LAYOUT_W,
                (h - 2 * ui_desk.PAD - ui_desk.HEAD_H) / apc40.LAYOUT_H)
    # the panel open: it ends 12 px left of the panel, bottom-left, glyphs only
    x, y, w, h = room(display, panel_x, None)
    assert x == E and x + w == panel_x - E and w >= ui_desk.MIN_W
    assert y + h == display[1] - E and y >= E
    ux, uy = unit(w, h)
    assert uy <= ux + 1e-6 and ux < ui_desk.LABEL_UNIT
    # hidden: the whole window, units wide enough for labels
    x, y, w, h = room(display, None, None)
    assert (x, w) == (E, display[0] - 2 * E) and y == E and y + h == display[1] - E
    ux, uy = unit(w, h)
    assert uy <= ux + 1e-6 and ux >= ui_desk.LABEL_UNIT
    # a wide control window with the panel open: labelled beside the panel
    wide = (1512.0, 900.0)
    x, y, w, h = room(wide, wide[0] - ui.PANEL_W - 12, None)
    assert unit(w, h)[0] >= ui_desk.LABEL_UNIT and x + w == wide[0] - ui.PANEL_W - 12 - E
    # the sheet on, the panel open: above it
    sheet = (372.0, 620.0)
    x, y, w, h = room(display, panel_x, sheet)
    assert x == E and y + h == display[1] - E - sheet[1] - ui_desk.GAP
    assert h >= ui_desk.MIN_H
    # the sheet on, the panel hidden: beside it, full height
    x, y, w, h = room(display, None, sheet)
    assert x == E + sheet[0] + ui_desk.GAP and x + w == display[0] - E
    assert y + h == display[1] - E
    ux, uy = unit(w, h)
    assert uy <= ux + 1e-6
    # a panel dragged far left: never narrower than MIN_W
    assert room(display, 100.0, None)[2] == ui_desk.MIN_W
    # a short, wide window: the height is what there is, the unit flatter than wide
    x, y, w, h = room((1600.0, 400.0), None, None)
    assert h == 400.0 - 2 * E and unit(w, h)[1] < unit(w, h)[0]


class _Ink:
    """The window's draw list, recording the text drawn through it."""

    def __init__(self, dl, texts):
        self._dl, self._texts = dl, texts

    def add_text(self, pos, col, text):
        self._texts.append(text)
        return self._dl.add_text(pos, col, text)

    def __getattr__(self, name):
        return getattr(self._dl, name)


# ------------------------------------------- plan 17 WP4: the desk, clickable

def _control(glyph: str) -> apc40.Control:
    return next(c for c in apc40.LAYOUT if c.glyph == glyph)


def _pushes(monkeypatch) -> list[str]:
    """The undo steps pushed (the rig has no Undo installed: count the calls)."""
    from hyperspace import undo

    out: list[str] = []
    real = undo.push
    monkeypatch.setattr(undo, "push", lambda label, *a, **k: (out.append(label),
                                                              real(label, *a, **k))[1])
    return out


def test_a_click_completes_an_armed_desk_learn(rig, monkeypatch):
    """"Learn desk" armed, a click on D5: the row `learn_control` makes,
    one undo step, nothing picked — with no MIDI adapter anywhere. Armed
    for a hand: the click does nothing and the learn still waits. A click
    on an invariant control, or with the global layer up, is refused in
    the knob learn's words and the learn stays armed."""
    panel, table = rig.panel, rig.router.table
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    assert panel.midi is None
    pushes = _pushes(monkeypatch)
    d5, s3 = _control("D5"), _control("SM")       # MASTER: S1–S8 are layered (C2)
    for _ in range(3):
        frame(panel, "view")
    lrn.arm("view.depth4", "desk")
    _click(panel, ui_desk.rect(panel, d5))
    (row,) = [b for b in table.desk() if b.target == "view.depth4" and b.kind == "cc"]
    assert (row.source, row.op, row.layer, row.feedback) == (d5.source, "abs", "preset", "ring")
    assert lrn.learning is None and lrn.control is None
    assert lrn.last.startswith("learned view.depth4 ← D5 (device knob 5) (into the patch)")
    assert pushes == ["learn view.depth4"]
    assert ui_desk.lit_cached(panel, table)["D5"] is row      # the desk shows it at once
    # a hand learn: the desk's click is not what it waits for
    rows = [b.to_json() for b in table.bindings]
    lrn.arm("view.speed", "hand:left")
    _click(panel, ui_desk.rect(panel, d5))
    assert (lrn.learning, lrn.want, lrn.control) == ("view.speed", "hand:left", None)
    assert [b.to_json() for b in table.bindings] == rows and len(pushes) == 1
    # the refusals are the knob learn's, and leave it armed
    lrn.arm("view.speed", "desk")
    _click(panel, ui_desk.rect(panel, s3))
    assert lrn.refused and lrn.last == "SM (MASTER fader) is invariant (the meta controller's) — not learned"
    assert lrn.learning == "view.speed" and lrn.control is None
    table.set_layer("global")
    frame(panel)
    _click(panel, ui_desk.rect(panel, d5))
    assert lrn.refused and "is on the global layer (the meta controller's)" in lrn.last
    assert lrn.learning == "view.speed"
    assert [b.to_json() for b in table.bindings] == rows and len(pushes) == 1
    table.set_layer("preset")
    frame(panel)
    _click(panel, ui_desk.rect(panel, _control("D6")))
    assert lrn.learning is None and len(pushes) == 2
    assert any(b.source == "cc:*:21" and b.target == "view.speed" for b in table.desk())


def test_a_pick_lets_go_by_itself(rig, monkeypatch):
    """A picked control dims the page, so it never stands for long:
    `ui_desk.PICK_S` seconds with no click anywhere in the window and it
    lets go by itself, saying so. A click starts the count again; the
    header and the footer count the seconds down; it runs with the desk
    hidden too."""
    panel, table = rig.panel, rig.router.table
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    assert ui_desk.PICK_S == 20.0
    clock = [5000.0]
    monkeypatch.setattr(ui_desk.time, "monotonic", lambda: clock[0])
    d3 = _control("D3")
    for _ in range(3):
        frame(panel, "view")
    _click(panel, ui_desk.rect(panel, d3))
    assert lrn.control == d3.source
    assert ui_desk.footer_line(panel) == ("D3 picked (20 s): click a param to put it here", True)
    clock[0] += 12.4
    frame(panel)
    assert lrn.control == d3.source and ui_desk.picking(panel) is d3
    assert ui_desk.footer_line(panel)[0].startswith("D3 picked (8 s)")
    _click(panel, (2, 2, 4, 4))                              # a click anywhere: the count restarts
    assert ui_desk.footer_line(panel)[0].startswith("D3 picked (20 s)")
    clock[0] += ui_desk.PICK_S - 0.5
    frame(panel)
    assert lrn.control == d3.source
    clock[0] += 0.6                                          # 20 s with no click
    frame(panel)
    assert lrn.control is None and ui_desk.picking(panel) is None
    assert lrn.last == "D3 let go — no click for 20 s" and not lrn.refused
    assert ui_desk.footer_line(panel) is None
    # the desk hidden: a pick made before still lets go
    lrn.pick(d3.source)
    panel.reg["ui.desk"].set(False)
    frame(panel)                                             # the tick meets it: the count starts
    assert ui_desk.picking(panel) is d3
    clock[0] += ui_desk.PICK_S + 0.1
    frame(panel)
    assert lrn.control is None
    # an invariant pick (framed, dimming nothing) lets go the same way
    panel.reg["ui.desk"].set(True)
    lrn.pick(_control("SM").source)
    frame(panel)
    assert ui_desk.picking(panel) is None and ui_desk.picked(panel) is not None
    does = ui_desk.text(rig.reg, ui_desk.lit_cached(panel, table)["SM"])
    assert ui_desk.footer_line(panel) == (
        f"SM (MASTER fader) is invariant (the meta controller's): {does} (20 s)", False)
    clock[0] += ui_desk.PICK_S + 0.1
    frame(panel)
    assert lrn.control is None


def test_the_panel_opens_beside_a_four_by_three_desk():
    """The desk diagram gets a 4:3 slice of the window's height and the
    panel the rest (ui.panel_w): the two the same size on the default
    window, the panel wider on a wider one, never under PANEL_W — and the
    column never more than half the window, so the graph keeps room."""
    dw, dh = CONTROL_SIZE
    pw = ui.panel_w(CONTROL_SIZE)
    desk_w = dw - pw - 3 * ui_desk.EDGE
    assert abs(desk_w / (dh - 2 * ui_desk.EDGE) - 4 / 3) < 0.02
    assert abs(pw - desk_w) <= 2
    assert ui.panel_w((2932, 996)) == 2932 - 36 - int(4 / 3 * 972)
    assert ui.panel_w((960, 900)) == ui.PANEL_W
    assert ui.panel_w((1696, 900)) == int(1696 - 36 - (1696 - 36) / 2)   # half, not 4:3
    assert ui.panel_w((1100, 900)) == ui.PANEL_W


def test_the_pad_alone_takes_only_its_own_width():
    """With only the pad diagram up, the column is the pad's width, not
    the desk's slice: the panel takes everything right of it, and the pad
    window ends one gap short of the panel (the owner, 2026-11-07: the
    split for the pad left the graph too little room)."""
    from hyperspace import ui_pad
    for display in (CONTROL_SIZE, (1480, 900), (1000, 606)):
        pad_w = ui_pad.room(display, None)[2]
        x, _, w, _ = ui.panel_rect(display, desk=False, pad=True)
        assert w > ui.panel_w(display, desk=True, pad=False) or w == ui.PANEL_W
        px, _, pw, _ = ui_pad.room(display, x)
        assert pw == pad_w and abs(px + pw + ui_desk.EDGE - x) <= 1.0, (display, px, pw, x)


# ---------------------------------------------------------------- FINE (row 732)

def _fine_control() -> apc40.Control:
    number, ch = apc40.FINE
    return apc40.controls(f"note:{ch}:{number}")[0]


def test_send_b_is_drawn_as_fine_and_lit_while_held(rig):
    panel, table = rig.panel, rig.router.table
    c = _fine_control()
    b = ui_desk.lit(table)[c.glyph]
    assert b.target == routing.FINE_PARAM
    assert "Fine" in ui_desk.text(panel.reg, b)
    assert "unmapped" not in ui_desk.label(table, c, b, panel.reg)
    p = panel.reg[routing.FINE_PARAM]
    assert ui_desk._led(panel, b) is None
    p.set(True)
    assert ui_desk._led(panel, b) is not None
    p.set(False)


def test_fine_is_not_picked_or_learned_from_the_diagram(rig):
    panel, table = rig.panel, rig.router.table
    panel.learn = Learn(panel.reg, table)
    c = _fine_control()
    before = len(table.bindings)
    assert "tenth" in ui_desk.mappable(table, c)
    ui_desk.click(panel, table, c, ui_desk.lit(table)[c.glyph])
    assert panel.learn.control is None
    panel.learn.arm("view.speed", "desk")
    ui_desk.click(panel, table, c, ui_desk.lit(table)[c.glyph])
    assert len(table.bindings) == before and panel.learn.learning == "view.speed"
    panel.learn.arm(None)


def test_a_row_on_send_b_takes_the_button_as_the_adapter_says(rig):
    """The rule `midi.MidiIO._fine_control` acts on: a row of the table's is
    drawn instead, and an off one gives way."""
    table = rig.router.table
    c = _fine_control()
    assert ui_desk.is_fine(table, c)
    table.bind(Binding(c.source, "view.points", "toggle", feedback="led", layer="preset"),
               write=False)
    row = next(x for x in table.bindings if x.source == c.source)
    assert not ui_desk.is_fine(table, c) and ui_desk.lit(table)[c.glyph] is row
    row.enabled = False
    assert ui_desk.is_fine(table, c)
    assert ui_desk.lit(table)[c.glyph].target == routing.FINE_PARAM


def test_a_second_desks_row_on_the_same_note_leaves_fine_alone(rig):
    """The adapter's rule: `MidiIO.bindings` is this role's rows, and a
    qualified row of another desk's is that desk's."""
    table = rig.router.table
    c = _fine_control()
    number, ch = apc40.FINE
    table.bind(Binding(f"note@launch:{ch}:{number}", "view.points", "toggle", layer="preset"),
               write=False)
    assert ui_desk.is_fine(table, c)


def test_the_cached_map_follows_a_row_on_send_b_switched_off(rig):
    """`Bindings.enable` moves `rows_serial`, the only thing that changes."""
    panel, table = rig.panel, rig.router.table
    c = _fine_control()
    table.bind(Binding(c.source, "view.points", "toggle", feedback="led", layer="preset"),
               write=False)
    frame(panel)
    assert ui_desk.lit_cached(panel, table)[c.glyph].target == "view.points"
    table.enable(next(x for x in table.bindings if x.source == c.source), False)
    assert ui_desk.lit_cached(panel, table)[c.glyph].target == routing.FINE_PARAM


def test_desk_fine_stands_beside_desk_save_with_no_desk_attached(rig):
    """`register_desk` declares it: the panel draws it with no adapter."""
    assert rig.panel.midi is None
    p = rig.reg[routing.FINE_PARAM]
    save = rig.reg[routing.SAVE_PARAM]
    assert (p.kind, p.group, p.persist, p.modulatable) == (
        save.kind, save.group, save.persist, save.modulatable)
