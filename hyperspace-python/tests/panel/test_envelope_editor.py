"""The envelope editor's handles: a drag writes the params its point stands for, as one undo
step, and a bend's dot lands the stage under the mouse."""

import pytest
from imgui_bundle import imgui
from support.analyzer import engine
from support.local_client import local_client
from ui_driver import Driver

from hyperspace import envelope, sequencer, tempo, ui_client, ui_env, ui_seq
from hyperspace.adsr import shape
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.ui import Panel, apply_style, load_fonts
from hyperspace.view import ViewState


@pytest.fixture()
def editor(tmp_path):
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(800, 400)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    audio, _ = engine()
    control, view = Control(audio), ViewState()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(view, control, audio, lib.meta_state)
    clock = tempo.Clock(now=lambda: 0.0)
    envs, seq = envelope.Envelopes(), sequencer.Sequencer()
    envelope.register(reg, envs, clock)
    sequencer.register(reg, seq, clock)
    lib.attach(reg)
    panel = Panel(control, audio, bank=lib.meta_state, registry=reg, library=lib)
    local_client(panel)
    panel.clock, panel.view, panel.envs, panel.seq = clock, view, envs, seq

    def frame():
        ui_client.frame(panel)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(800, 400))
        imgui.begin("editor")
        s = ui_client.of(panel).sequencer()
        if s is not None:       # a panel in its own process: drawn once the read is in
            ui_env.editor(panel, s["envs"]["voices"][0], 1, 700.0, 250.0)
        imgui.end()
        imgui.render()

    try:
        yield panel, reg, frame
    finally:
        imgui.destroy_context(ctx)


@pytest.mark.parametrize("travelled, curve", [(0.5, 0.0), (0.5 ** 0.25, -1.0), (0.5 ** 4, 1.0),
                                              (0.99, -1.0), (0.001, 1.0)])
def test_a_bend_is_the_curve_that_passes_under_the_mouse(travelled, curve):
    assert ui_env.bend_for(travelled) == pytest.approx(curve)
    if abs(curve) < 1.0:
        assert shape(0.5, ui_env.bend_for(travelled)) == pytest.approx(travelled)


def test_dragging_a_corner_writes_decay_and_sustain_in_one_gesture(editor, monkeypatch):
    """One gesture is one undo step."""
    panel, reg, frame = editor
    d = Driver(step=frame)
    d.record(monkeypatch.setattr)
    d.run(d.wait(3))
    client = ui_client.of(panel)
    batches, send = [], client.send_batch
    monkeypatch.setattr(client, "send_batch", lambda b, *a: (batches.append(b), send(b, *a))[1])
    decay, sustain = reg["env.1.decay"].base, reg["env.1.sustain"].base
    x, y = d.centre("env.1.sustain.handle")
    d.run(d.move((x, y), 2), d.press(True), d.move((x + 60, y - 40), 8), d.press(False), d.wait(4))
    assert reg["env.1.decay"].base > decay and reg["env.1.sustain"].base > sustain
    writes = [b for b in batches if b.commands]
    assert len({b.gesture for b in writes}) == 1 and writes[0].phase == "begin"
    assert all({c.id for c in b.commands} == {"env.1.decay", "env.1.sustain"} for b in writes)


def test_a_click_on_a_seq_envelope_row_opens_the_editor_and_again_closes_it(editor, monkeypatch):
    panel, _reg, _frame = editor

    def frame():
        ui_client.frame(panel)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(320, 980))
        imgui.begin("seq")
        ui_seq.page(panel, 1 / 60)
        imgui.end()
        imgui.render()

    imgui.get_io().display_size = imgui.ImVec2(1200, 1000)     # the whole page on screen
    d = Driver(step=frame)
    d.record(monkeypatch.setattr)
    d.run(d.wait(3), d.click("env.2.row"), d.park())
    assert ui_seq.open_env(panel) == 2
    d.run(d.click("env.2.row"), d.park())
    assert ui_seq.open_env(panel) is None
