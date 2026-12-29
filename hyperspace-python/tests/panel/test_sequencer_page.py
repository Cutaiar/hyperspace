# ruff: noqa: F811 — `rig` is support.midi's fixture, taken as each scenario's argument
"""The APC40's sequencer page and the on-screen SEQ grid.

SEND A latches a surface page whose rows shadow clip rows 1-5, the clip stops and scene launch
1-5, invariant rows included, and are never saved or learned. The on-screen grid is the same
palette, every cell an ordinary param write.
"""

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui, implot
from support.analyzer import engine
from support.local_client import local_client
from support.meta_controller import DESK, _pointed
from support.midi import note, push, rig, shift  # noqa: F401 — `rig` is a fixture
from support.ui_shell import page_frame
from support.undo import boot
from support.wire import heard

from hyperspace import (
    apc40,
    envelope,
    learn,
    lfo,
    midi,
    routing,
    seq_page,
    sequencer,
    tempo,
    ui,
    ui_client,
    ui_desk,
    ui_graph,
    ui_seq,
    undo,
)
from hyperspace.app import CONTROL_SIZE
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.routing import Bindings
from hyperspace.surface import desks
from hyperspace.ui import PAGE_KEYS, Panel, apply_style, load_fonts
from hyperspace.view import ViewState

from ._8 import run_scenario

CLIP, SCENE, STOP, SEND_A = apc40.N_CLIP, apc40.N_SCENE, apc40.N_CLIPSTOP, apc40.N_SEND_A


def _register(rig) -> sequencer.Sequencer:
    s = sequencer.Sequencer()
    sequencer.register(rig.reg, s, rig.clock)
    return s


@pytest.fixture()
def seq(rig):
    return _register(rig)


@pytest.fixture()
def meta(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


@pytest.fixture()
def ui_rig(tmp_path):
    ictx = imgui.create_context()
    pctx = implot.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(*CONTROL_SIZE)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    audio, _ = engine()
    control = Control(audio)
    view = ViewState()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(view, control, audio, lib.meta_state)
    clock = tempo.Clock(now=lambda: 0.0)
    lfos = lfo.LFOs(seed=2)
    envs = envelope.Envelopes()
    seq = sequencer.Sequencer()
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    envelope.register(reg, envs, clock)
    sequencer.register(reg, seq, clock)
    lib.attach(reg)
    panel = Panel(control, audio, bank=lib.meta_state, registry=reg, library=lib)
    local_client(panel)
    panel.clock, panel.view, panel.envs, panel.seq = clock, view, envs, seq
    try:
        yield SimpleNamespace(panel=panel, reg=reg, clock=clock, envs=envs, seq=seq)
    finally:
        implot.destroy_context(pctx)
        imgui.destroy_context(ictx)


def tap(r, n, channel=0):
    push(r, note(n, channel=channel), note(n, 0, channel=channel))


def state(r, since=0) -> dict[tuple[int, int], int]:
    """Each note LED's last velocity in what was sent from `since` on."""
    return {(m.channel, m.note): m.velocity for m in r.out.sent[since:] if m.type == "note_on"}


def notes(r, since) -> list[tuple[int, int, int]]:
    return [(m.channel, m.note, m.velocity) for m in r.out.sent[since:] if m.type == "note_on"]


def enter(r):
    tap(r, SEND_A)
    assert seq_page.page_of(r.midi.table) is not None


def frame(panel):
    panel.go_page(PAGE_KEYS.index("seq"))
    imgui.new_frame()
    panel.draw(1 / 60, 60.0)
    imgui.end_frame()


def _read(ui_rig) -> dict:
    """The sequencer as the panel's client reads it, a frame on (what it sent landed)."""
    c = ui_client.of(ui_rig.panel)
    c.frame()
    return heard(c, c.sequencer)


def _undo(rig):
    u = undo.Undo(rig.reg, Bindings([]), banks=lambda: {"env": rig.envs})
    undo.install(u)
    t = [0.0]

    def settle():
        for _ in range(3):
            t[0] += 1.0
            u.tick(t[0])
    settle()
    return u, settle


def _cell_rects(monkeypatch):
    """Where each grid cell was drawn this frame: label -> (x, y, w, h)."""
    rects: dict[str, tuple] = {}
    real = imgui.invisible_button

    def rec(label, size, *a, **k):
        p = imgui.get_cursor_screen_pos()
        rects[label] = (p.x, p.y, size.x, size.y)
        return real(label, size, *a, **k)
    monkeypatch.setattr(imgui, "invisible_button", rec)
    return rects


def _click(panel, x, y):
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    page_frame(panel)
    io.add_mouse_button_event(0, True)
    page_frame(panel)
    io.add_mouse_button_event(0, False)
    page_frame(panel)
    io.add_mouse_pos_event(-1, -1)
    page_frame(panel)


def _named(*fns):
    return pytest.mark.parametrize("scenario", fns, ids=lambda f: f.__name__.lstrip("_"))


# ---------------------------------------------------------------- entering

def _send_a_does_nothing_until_the_sequencer_is_there(rig):
    tap(rig, SEND_A)
    assert rig.midi.table.page is None and not rig.reg["seq.page"].value


def _the_sequencer_page_goes_with_the_desk(meta):
    """`Bindings.page` is the meta controller's: SEND A works with the desk on deck 2, a
    page up stays up across a move, and its steps land on the desk's deck."""
    mc, one, two, mid = meta.meta, meta.one, meta.two, meta.r.midi

    def send(*msgs):
        meta.r.inp.queue.extend(msgs)
        mid.poll()

    mc.point(DESK, two)
    page = seq_page.of(two.reg)
    send(note(apc40.N_SEND_A), note(apc40.N_SEND_A, 0))
    assert seq_page.page_of(two.table) is page and seq_page.page_of(one.table) is page
    assert mid._page_rows()
    step, other = two.reg["seq.1.1"], one.reg["seq.1.1"]
    assert step is not other
    was, was_other = step.base, other.base
    send(note(apc40.N_CLIP[0]), note(apc40.N_CLIP[0], 0))
    assert step.base != was and other.base == was_other
    mc.point(DESK, one)
    mid.poll()
    assert seq_page.page_of(one.table) is page and page.reg is one.reg


@_named(_send_a_does_nothing_until_the_sequencer_is_there, _the_sequencer_page_goes_with_the_desk)
def test_send_a_enters_only_with_the_sequencer_and_follows_the_desk(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- pads, stops, scenes

def _clip_stop_sets_the_length_and_clip_stop_8_does_not_save(rig, seq):
    seq.lanes[0].steps[5] = 1.0
    enter(rig)
    tap(rig, STOP, channel=2)
    assert seq.length == 3
    assert state(rig)[(5, CLIP[0])] == 0                       # past the length: dark…
    tap(rig, CLIP[0], channel=6)
    assert seq.lanes[0].steps[6] == 0.0                        # …and inert
    push(rig, note(STOP, channel=7))                           # SAVE's button, held
    assert not rig.reg[routing.SAVE_PARAM].value and seq.length == 8
    mark = len(rig.out.sent)
    tap(rig, CLIP[0], channel=1)                               # a pad while it is down: a step
    push(rig, note(STOP, 0, channel=7))
    assert seq.lanes[0].steps[1] == 1.0 and notes(rig, mark)[0] == (1, CLIP[0], apc40.GREEN)
    assert state(rig)[(5, CLIP[0])] == apc40.GREEN             # in the length again


def _a_bank_pad_held_across_send_a_never_saves(rig, seq):
    t = [0.0]
    rig.midi.clock = lambda: t[0]
    pr = rig.loaded_patch
    pr.clear_slot(5)
    push(rig, note(CLIP[0], channel=5))                        # the empty pad, held…
    push(rig, note(SEND_A), note(SEND_A, 0))                   # …across the switch
    t[0] = midi.HOLD_S + 0.1
    push(rig)
    assert pr.bank[5] is None
    push(rig, note(CLIP[0], 0, channel=5))                     # the release: nothing
    assert pr.bank[5] is None and seq.lanes[0].steps[5] == 0.0


def _right_shows_steps_9_to_16_only_when_the_span_has_them(rig, seq):
    enter(rig)
    page = seq_page.page_of(rig.midi.table)
    tap(rig, apc40.N_RIGHT)                                    # 4/4: eight steps, ▶ is dead
    assert page.offset() == 0 and rig.reg["seq.columns"].value == 8
    rig.clock.set_meter(tempo.METERS.index("5/4"))             # a bar of eighths is ten
    assert rig.reg["seq.columns"].value == 10 and page.length() == 10
    tap(rig, apc40.N_RIGHT)
    assert page.offset() == 8 and page.header().endswith("· 9–16")
    tap(rig, CLIP[0], channel=1)                               # column 2 is step 10
    assert seq.lanes[0].steps[9] == 1.0
    tap(rig, CLIP[0], channel=2)                               # column 3 is step 11: past the span
    assert seq.lanes[0].steps[10] == 0.0
    assert state(rig)[(2, CLIP[0])] == 0
    tap(rig, STOP, channel=0)                                  # clip stop 1 here is length 9
    assert seq.length == 9 and page.length() == 9
    tap(rig, apc40.N_LEFT)
    assert page.offset() == 0
    tap(rig, CLIP[0], channel=1)                               # column 2 is step 2 again
    assert seq.lanes[0].steps[1] == 1.0
    rig.clock.set_meter(tempo.METERS.index("4/4"))             # the length outlives a short bar
    assert page.length() == 8 and seq.length == 9


@_named(_clip_stop_sets_the_length_and_clip_stop_8_does_not_save,
        _a_bank_pad_held_across_send_a_never_saves,
        _right_shows_steps_9_to_16_only_when_the_span_has_them)
def test_a_pad_toggles_its_step_and_clip_stop_sets_the_length(request, scenario):
    run_scenario(request, scenario)


def _scene_1_selects_then_mutes_and_leaves_the_render_toggles(rig, seq):
    points = rig.reg["shape.1.points"].value
    seq.lanes[0].steps[0] = 1.0
    enter(rig)
    tap(rig, SCENE[1])
    assert rig.reg[seq_page.SELECT_PARAM].value == 1 and not seq.lanes[1].mute
    tap(rig, SCENE[0])                                         # selects lane 1…
    assert rig.reg[seq_page.SELECT_PARAM].value == 0 and not seq.lanes[0].mute
    assert state(rig)[(0, SCENE[0])] == 1
    tap(rig, SCENE[0])                                         # …and again mutes it
    assert seq.lanes[0].mute and rig.reg[seq_page.SELECT_PARAM].value == 0
    got = state(rig)
    assert got[(0, SCENE[0])] == 2 and got[(0, CLIP[0])] == apc40.RED     # blink · red
    assert rig.reg["shape.1.points"].value == points
    assert rig.midi.table.page.header() == "SEQ · lane 1 · L=8"
    tap(rig, SCENE[0])
    assert not seq.lanes[0].mute and state(rig)[(0, CLIP[0])] == apc40.GREEN


def _the_render_toggle_comes_back_on_leaving(rig, seq):
    p = rig.reg["shape.1.points"]
    enter(rig)
    v = p.value
    tap(rig, SCENE[0])
    assert p.value == v
    tap(rig, SEND_A)
    tap(rig, SCENE[0])
    assert p.value != v


def _shift_inside_the_page_moves_the_knobs_not_the_grid(rig, seq):
    seq.lanes[1].steps[0] = 1.0
    enter(rig)
    grid = {k: v for k, v in state(rig).items() if k[1] in (*CLIP, *SCENE, STOP)}
    mark = len(rig.out.sent)
    shift(rig)
    assert rig.midi.table.layer == "global"
    assert any(m.type == "control_change" for m in rig.out.sent[mark:])   # the rings redrawn
    now = state(rig)
    assert {k: now[k] for k in grid} == grid
    preset = rig.reg["band.preset"].value
    tap(rig, CLIP[1], channel=0)                               # the analyzer presets' row: a step
    assert seq.lanes[1].steps[0] == 0.0 and rig.reg["band.preset"].value == preset


@_named(_scene_1_selects_then_mutes_and_leaves_the_render_toggles,
        _the_render_toggle_comes_back_on_leaving,
        _shift_inside_the_page_moves_the_knobs_not_the_grid)
def test_a_scene_selects_then_mutes_and_leaves_render_toggles(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- the lights

def _an_advancing_playhead_sends_only_the_diff(rig, seq):
    for si in (0, 1, 2):
        seq.lanes[0].steps[si] = 1.0
    seq.lanes[2].steps[1] = 1.0
    seq.lanes[2].mute = True                                   # a muted step: no hit
    enter(rig)
    seq.playhead = 0
    push(rig)
    assert state(rig)[(0, CLIP[0])] == apc40.YELLOW and state(rig)[(0, STOP)] == 1
    mark = len(rig.out.sent)
    seq.playhead = 1
    push(rig)
    assert sorted(notes(rig, mark)) == sorted([
        (0, CLIP[0], apc40.GREEN), (1, CLIP[0], apc40.YELLOW),   # the lit steps
        (0, STOP, 0), (1, STOP, 1)])                              # the playhead's column
    mark = len(rig.out.sent)
    push(rig)
    assert notes(rig, mark) == []                              # nothing moved, nothing sent
    seq.playhead = 3                                           # an unlit column: the stop only
    push(rig)
    assert sorted(notes(rig, mark)) == sorted([(1, CLIP[0], apc40.GREEN), (1, STOP, 0),
                                              (3, STOP, 1)])


def _a_power_cycle_with_the_page_up_resends_the_page(rig, seq):
    seq.lanes[0].steps[0] = 1.0
    enter(rig)
    mark = len(rig.out.sent)
    rig.midi._enter()
    got = state(rig, mark)
    assert got[(0, CLIP[0])] == apc40.GREEN and got[(0, SEND_A)] == 1


def _the_cells_use_the_apc_palette():
    for led, col in ((apc40.GREEN, ui_seq.GREEN), (apc40.YELLOW, ui_seq.YELLOW)):
        assert ui_desk._LED[led] == pytest.approx((col.x, col.y, col.z))
    assert ui_seq.fill(ui_seq.MUTED_S) is ui.RED and ui_seq.fill(ui_seq.OFF_S) is None


def _the_playhead_column_follows_the_sequencer(ui_rig):
    seq = ui_rig.seq
    seq.lanes[0].steps[3] = 1.0
    seq.lanes[1].steps[3] = 1.0
    seq.lanes[1].mute = True
    seq.playhead = None
    s = _read(ui_rig)
    assert all(not ui_seq.cell_state(s, li, si)[1] for li in range(5) for si in range(8))
    assert ui_seq.cell_state(s, 0, 3) == (ui_seq.ON_S, False)
    for ph in range(8):
        seq.playhead = ph
        s = _read(ui_rig)
        heads = {si for li in range(5) for si in range(8) if ui_seq.cell_state(s, li, si)[1]}
        assert heads == {ph}
        frame(ui_rig.panel)
    seq.playhead = 3
    s = _read(ui_rig)
    assert ui_seq.cell_state(s, 0, 3) == (ui_seq.PLAY_S, True)      # yellow
    assert ui_seq.cell_state(s, 1, 3) == (ui_seq.MUTED_S, True)     # muted stays red
    assert ui_seq.cell_state(s, 2, 3) == (ui_seq.OFF_S, True)
    # and it is the engine's playhead: a running step moves it
    seq.playhead = None
    ui_rig.reg["seq.run"].set(True)
    seq.step(0.0, ui_rig.clock, lambda *a: None)
    assert seq.playhead == 0 and ui_seq.cell_state(_read(ui_rig), 0, 0)[1]


@_named(_an_advancing_playhead_sends_only_the_diff,
        _a_power_cycle_with_the_page_up_resends_the_page,
        _the_cells_use_the_apc_palette,
        _the_playhead_column_follows_the_sequencer)
def test_the_lights_follow_one_rule_and_send_only_the_diff(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- never learned, never saved

def _learn_never_takes_a_page_control(rig, seq):
    enter(rig)
    m, table = rig.midi, rig.midi.table
    assert learn.blocked(table, f"note:3:{CLIP[2]}") == "invariant"
    m.learner.arm("shape.1.lines")
    tap(rig, CLIP[2], channel=3)
    assert seq.lanes[2].steps[3] == 1.0                        # dispatched, not a candidate
    assert m.learner.learning == "shape.1.lines"
    assert not [b for b in table.bindings if b.target == "shape.1.lines" and b.kind == "note"
                and b.number == CLIP[2]]
    assert not [b for b in table.bindings if getattr(b, "shade", None)]   # never in the table
    assert "seq." not in table.dumps().replace("seq.page", "")                 # nor in the file


def _leaving_restores_the_bank_the_toggles_and_save(rig, seq):
    lib = rig.loaded_patch.lib
    before = state(rig)
    enter(rig)
    tap(rig, CLIP[3], channel=2)
    tap(rig, SCENE[2])
    tap(rig, STOP, channel=4)
    tap(rig, SEND_A)
    assert rig.midi.table.page is None
    assert state(rig) == before                                # every light as it was
    push(rig, note(STOP, channel=7))                           # SAVE is back
    assert rig.reg[routing.SAVE_PARAM].value
    push(rig, note(STOP, 0, channel=7))
    tap(rig, CLIP[0], channel=0)                               # and the bank loads
    assert lib.current("loadable") == rig.loaded_patch.bank[0]


@_named(_learn_never_takes_a_page_control, _leaving_restores_the_bank_the_toggles_and_save)
def test_learn_never_takes_a_page_control_and_leaving_restores_all(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- the on-screen grid

def _a_click_toggles_a_step_and_is_undoable(ui_rig):
    u, settle = _undo(ui_rig)
    depth = len(u.stack)
    c = ui_client.of(ui_rig.panel)
    heard(c, lambda: (ui_seq.reading(ui_rig.panel), c.view("seq.3.5")))    # the grid's reads, as drawn
    try:
        assert ui_seq.toggle_step(ui_rig.panel, 2, 4)
        _read(ui_rig)
        settle()
        assert ui_rig.seq.lanes[2].steps[4] == 1.0 and ui_rig.reg["seq.3.5"].value
        assert u.undo() and ui_rig.seq.lanes[2].steps[4] == 0.0
        assert u.redo() and ui_rig.seq.lanes[2].steps[4] == 1.0
        assert len(u.stack) == depth + 1            # the click is one step
        ui_rig.reg["seq.length"].set(4)
        _read(ui_rig)
        assert not ui_seq.toggle_step(ui_rig.panel, 0, 5)     # past the length: nothing sent
        frame(ui_rig.panel)
    finally:
        undo.install(None)


def _a_mouse_click_on_a_cell_toggles_it(ui_rig, monkeypatch):
    """The real road: a press and release over the cell, through imgui."""
    rects = _cell_rects(monkeypatch)
    page_frame(ui_rig.panel, "seq")
    page_frame(ui_rig.panel, "seq")
    x, y, w, h = rects["##seq.4.2"]
    _click(ui_rig.panel, x + w / 2, y + h / 2)
    assert ui_rig.seq.lanes[3].steps[1] == 1.0
    # a column past the length takes no click
    ui_rig.reg["seq.length"].set(4)
    page_frame(ui_rig.panel, "seq")
    x, y, w, h = rects["##seq.4.6"]
    _click(ui_rig.panel, x + w / 2, y + h / 2)
    assert ui_rig.seq.lanes[3].steps[5] == 0.0
    # a step number sets the length
    x, y, w, h = rects["##seq.head.7"]
    _click(ui_rig.panel, x + w / 2, y + h / 2)
    assert ui_rig.seq.length == 7


def _the_grid_is_as_wide_as_the_span_in_the_clocks_meter(ui_rig, monkeypatch):
    """A bar of 7/8 is seven cells across, of 12/8 twelve; the thirteenth is never drawn."""
    rects = _cell_rects(monkeypatch)
    for meter, cells in (("7/8", 7), ("12/8", 12), ("4/4", 8)):
        ui_rig.clock.set_meter(tempo.METERS.index(meter))
        rects.clear()
        page_frame(ui_rig.panel, "seq")
        drawn = {k for k in rects if k.startswith("##seq.1.") and k.rsplit(".", 1)[1].isdigit()}
        assert drawn == {f"##seq.1.{s}" for s in range(1, cells + 1)}, meter
        heads = {k for k in rects if k.startswith("##seq.head.")}
        assert len(heads) == cells
    ui_rig.clock.set_meter(tempo.METERS.index("12/8"))
    page_frame(ui_rig.panel, "seq")
    x, y, w, h = rects["##seq.2.11"]
    _click(ui_rig.panel, x + w / 2, y + h / 2)
    assert ui_rig.seq.lanes[1].steps[10] == 1.0


@_named(_a_click_toggles_a_step_and_is_undoable, _a_mouse_click_on_a_cell_toggles_it,
        _the_grid_is_as_wide_as_the_span_in_the_clocks_meter)
def test_the_on_screen_grid_writes_steps_as_ordinary_params(request, scenario):
    run_scenario(request, scenario)


def test_the_on_screen_desk_shows_the_page(rig, seq):
    table = rig.midi.table
    assert desks.lit(table)["G1·3"].target == "preset.select"
    seq.lanes[0].steps[2] = 1.0
    enter(rig)
    tap(rig, STOP, channel=3)                                  # L=4
    shown = desks.lit(table)
    b = shown["G1·3"]
    assert b.target == "seq.1.3" and ui_desk.text(rig.reg, b) == "L1·3"
    assert routing.led_shade(b, rig.reg["seq.1.3"]) == "on"
    assert "G1·6" not in shown                                 # past the length: dark
    assert shown["G6·8"].target == "seq.length" and shown["G1·9"].target == "seq.1.mute"
    assert shown["G2·9"].target == seq_page.SELECT_PARAM
    c = next(c for c in apc40.LAYOUT if c.glyph == "G1·3")
    assert desks.PAGE_OWNS in desks.mappable(table, c.source)
    d = {"layer": table.layer, "layer_words": {}}
    now = {"says": desks.says(rig.reg, b), "empty": False}
    assert "sequencer page" in ui_desk.label(d, c, ui_desk.row_of(desks.row_table(b)), now)
    assert table.page.header() == "SEQ · lane 1 · L=4"
    tap(rig, SEND_A)
    assert desks.lit(table)["G1·3"].target == "preset.select"
    assert desks.mappable(table, c.source) is not None and desks.PAGE_OWNS not in \
        desks.mappable(table, c.source)


@pytest.mark.parametrize("avail, lane_w, floor", [
    (ui_graph.SIDE_MIN - ui_graph.GRIP_W - 16.0, ui_seq.LANE_W_NARROW, ui_seq.CELL_MIN),
    (ui_seq.ROOMY, ui_seq.LANE_W, 16.0)])
def test_every_step_of_the_span_fits_the_width_the_grid_is_given(avail, lane_w, floor):
    for steps in range(1, sequencer.STEPS + 1):
        cw, cg = ui_seq.cell_w(avail, lane_w, floor, steps)
        assert lane_w + ui_seq.GAP + steps * cw + (steps - 1) * cg <= avail + 1e-6, steps
        assert cw > 0 and (cw >= floor or cg == ui_seq.GAP_TIGHT)
    assert ui_seq.cell_w(1000.0, lane_w, floor, 8) == (ui_seq.CELL, ui_seq.GAP)
