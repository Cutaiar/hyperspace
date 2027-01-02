"""The person's own change: typing and keys in a field, a controller ridden while a field is
live, and every typing writer reporting the hand before it writes.

On real ImGui with the app's io, the real `Panel` and its real writers, over the real three
stacks. A text field stays live with nobody at it, so it is no hand; its writers report their
own write.
"""

import time

import pytest
from imgui_bundle import imgui
from support.local_client import local_client
from support.undo_stacks import go, here_is_meta, rig  # noqa: F401
from ui_driver import Driver

from hyperspace import ui_client, ui_loadable, ui_macro, ui_pane, ui_routing, undo
from hyperspace.library import LOADABLE
from hyperspace.surface import Command
from hyperspace.ui import MESSAGE_S, Panel, apply_style, load_fonts

# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument
BRIGHT = "shape.1.bright"
META = "hands.smooth"
RIDE = "desk.slew"
IDLE = 30
SETTLE = 40


def ctrl():
    """The key the app's imgui reads as Ctrl (`Driver.ctrl`): Cmd on a Mac."""
    return imgui.Key.mod_super if imgui.get_io().config_mac_osx_behaviors else imgui.Key.mod_ctrl


def click_for_text(step, at, *mods):
    """A click, with `mods` held; then the mouse goes and the cursor sits."""
    io = imgui.get_io()
    io.add_mouse_pos_event(*at)
    for m in mods:
        io.add_key_event(m, True)
    step()
    io.add_mouse_button_event(0, True)
    step()
    io.add_mouse_button_event(0, False)
    for m in mods:
        io.add_key_event(m, False)
    for _ in range(2 + IDLE):
        step()
    assert io.want_text_input and not undo._hand, "the text field, and nobody at it"


def tap(step, key):
    io = imgui.get_io()
    io.add_key_event(key, True)
    step()
    io.add_key_event(key, False)
    step()


def typed(step, text):
    for ch in text:
        imgui.get_io().add_input_character(ord(ch))
        step()


class Screen:
    """Frames as the app runs them: the stacks tick, then `left`, then `body`, in a window, on
    the real `Panel`. `Driver` is only here for where each control was drawn."""

    def __init__(self, rig, monkeypatch):
        self.rig = rig
        self.panel = Panel(rig.r.control, rig.r.audio, bank=rig.lib.meta_state,
                           registry=rig.one.reg, library=rig.lib)
        local_client(self.panel)
        self.panel.view = rig.r.view
        self.d = Driver()
        self.d.record(monkeypatch.setattr)
        self.body = lambda: None
        self.text = ""

    def frame(self, n: int = 1):
        for _ in range(n):
            go(self.rig, 1)
            imgui.new_frame()
            ui_client.frame(self.panel)
            ui_pane.left(self.panel)
            self.panel._fine_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.set_next_window_size(imgui.ImVec2(900, 700))
            imgui.begin("screen")
            self.body()
            imgui.end()
            imgui.end_frame()

    def field(self):
        """A find field: writes nothing, as ROUTING's filter and the media search."""
        def body():
            _, self.text = imgui.input_text_with_hint("##find", "find", self.text)
        self.body = body
        self.frame(2)
        click_for_text(self.frame, self.d.centre("find"))
        assert imgui.is_any_item_active(), "still live"

    def slider(self, pid):
        self.body = lambda: self.panel._slider(pid)
        self.frame(2)
        click_for_text(self.frame, self.d.centre(pid), ctrl())

    def enter(self, pid, value: str):
        self.slider(pid)
        typed(self.frame, value)
        tap(self.frame, imgui.Key.enter)
        assert not imgui.get_io().want_text_input, "committed: the field has gone"


@pytest.fixture()
def screen(rig, monkeypatch):
    ctx = imgui.create_context()
    imgui.set_current_context(ctx)
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    s = Screen(rig, monkeypatch)
    yield s
    s.panel.close()
    imgui.destroy_context(ctx)


def meta_has_the_focus(rig):
    undo.by_hand(True)
    rig.reg[META].step(2)
    go(rig)
    undo.by_hand(False)
    assert undo._focused is rig.meta.undo


def deck_has_the_focus(rig):
    undo.by_hand(True)
    rig.one.reg[BRIGHT].step(3)
    go(rig)
    undo.by_hand(False)
    assert undo._focused is rig.one.undo and not rig.one.undo.latched


def meta_latched_and_out_of_focus(rig):
    """A press at the meta stack latches it, a person's change on the deck takes focus off."""
    here_is_meta(rig)
    rig.reg["edit.undo"].fire()
    here_is_meta(rig, False)
    deck_has_the_focus(rig)
    assert rig.meta.undo.latched


@pytest.mark.parametrize("focus", ["deck", "meta"])
def test_a_controller_ridden_with_a_field_live_moves_no_focus(screen, focus):
    """The cursor left in a find field, a controller riding the other stack: focus stays
    where it was, and the stack in focus stays as it was."""
    rig = screen.rig
    if focus == "deck":
        deck_has_the_focus(rig)
        screen.field()
        q = rig.reg[RIDE]
        q.step(2)
        moved = q.base
        screen.frame(SETTLE)
        assert undo._focused is rig.one.undo, "a controller's change never moves focus"
        here_is_meta(rig)
        rig.reg["edit.undo"].fire()                     # coming here latches it: nothing opened it
        assert q.base == moved and "on the meta controller" in rig.meta.undo.status
    else:
        meta_has_the_focus(rig)
        screen.field()
        assert rig.one.undo.latched
        rig.one.reg[BRIGHT].step(3)
        screen.frame(SETTLE)
        assert undo._focused is rig.meta.undo and rig.one.undo.latched


@pytest.mark.parametrize("held", ["super", "shift", "characters"])
def test_keys_in_a_field_during_a_controller_ride_are_no_hand(screen, held):
    """A held ⌘ or ⇧, say on the way to ⌘Z, or characters typed in the field, while the
    controller rides: key activity is not a write, so no hand is raised and focus stays."""
    rig = screen.rig
    deck_has_the_focus(rig)
    screen.field()
    hands = []
    if held == "characters":
        for ch in "ab":
            rig.reg[RIDE].step(1)
            imgui.get_io().add_input_character(ord(ch))
            screen.frame()
            hands.append(undo._hand)
        assert screen.text == "ab" and not any(hands) and undo._focused is rig.one.undo
        return
    mod, side = {"super": (imgui.Key.mod_super, imgui.Key.left_super),
                 "shift": (imgui.Key.mod_shift, imgui.Key.left_shift)}[held]
    io = imgui.get_io()
    io.add_key_event(mod, True)
    io.add_key_event(side, True)
    rig.reg[RIDE].step(2)
    for _ in range(90):
        screen.frame()
        hands.append(undo._hand)
    io.add_key_event(mod, False)
    io.add_key_event(side, False)
    assert not any(hands)
    assert undo._focused is rig.one.undo


@pytest.mark.parametrize("pid", [BRIGHT, META], ids=["deck", "meta"])
@pytest.mark.parametrize("key", ["enter", "tab"])
def test_a_value_typed_into_a_slider_commits_at_enter_or_tab_and_takes_focus(screen, pid, key):
    """The keys typed before the commit write and move nothing; Enter or Tab commits, the
    value lands, focus goes to the param's own stack and opens it, and ⌘Z takes it back."""
    rig = screen.rig
    stack = rig.meta.undo if pid == META else rig.one.undo
    if pid == META:
        meta_latched_and_out_of_focus(rig)
    else:
        meta_has_the_focus(rig)
    before = undo._focused
    assert before is not stack and stack.latched
    p = rig.one.reg[pid]
    was = p.base

    def body():
        screen.panel._slider(pid)
        screen.panel._slider("shape.1.lines_alpha")
    screen.body = body
    screen.frame(2)
    click_for_text(screen.frame, screen.d.centre(pid), ctrl())
    typed(screen.frame, "0.7")
    screen.frame(SETTLE)
    assert p.base == was and undo._focused is before, "nothing written, nothing moved"
    tap(screen.frame, imgui.Key.enter if key == "enter" else imgui.Key.tab)
    screen.frame()                                      # it lands in the slot after the commit
    assert p.base != was, "the commit wrote it"
    if key == "enter":
        assert not imgui.get_io().want_text_input, "committed: the field has gone"
    screen.frame(SETTLE)
    if key == "tab":
        assert imgui.get_io().want_text_input, "and the next slider is the field now"
    assert undo._focused is stack and not stack.latched
    here_is_meta(rig, pid == META)
    rig.reg["edit.undo"].fire()
    assert p.base == pytest.approx(was), stack.status


@pytest.mark.parametrize("writer", ["fader", "raw_slider", "macro_label"])
def test_every_typed_writer_reports_the_hand_before_it_writes(screen, writer):
    """The strip fader, a raw slider with no `Param` whose caller writes through the
    client, and a macro label on the real macro panel: the typed commit takes focus to
    the deck and opens it."""
    rig = screen.rig
    if writer == "fader":
        pid = "shape.1.depth4"
        meta_has_the_focus(rig)
        p = rig.one.reg[pid]
        was = p.base
        screen.body = lambda: screen.panel._fader(pid)
        screen.frame(2)
        click_for_text(screen.frame, screen.d.centre(pid), ctrl())
        typed(screen.frame, "5")
        tap(screen.frame, imgui.Key.enter)
        assert p.base != was
        screen.frame(SETTLE)
        assert undo._focused is rig.one.undo and not rig.one.undo.latched
    elif writer == "raw_slider":
        pid = "shape.1.depth4"
        panel = screen.panel
        meta_has_the_focus(rig)
        p = rig.one.reg[pid]
        was = p.base

        def body():
            changed, v = panel._raw_slider("depth", 0.25, 0.0, 1.0, "%.2f", "a tip", -1)
            if changed:
                ui_client.of(panel).drag("depth", Command("set", pid, {"norm": v}), label="depth")
        screen.body = body
        screen.frame(2)
        click_for_text(screen.frame, screen.d.centre("depth"), ctrl())
        typed(screen.frame, "0.5")
        tap(screen.frame, imgui.Key.enter)
        screen.frame(SETTLE)
        assert p.base != was
        assert undo._focused is rig.one.undo and not rig.one.undo.latched
    else:
        meta_has_the_focus(rig)
        screen.panel.router = rig.one.router        # the page's table is the deck's
        screen.body = lambda: ui_macro.draw(screen.panel, "macro.1")
        screen.frame(2)
        click_for_text(screen.frame, screen.d.centre("macro_label"))
        assert undo._focused is rig.meta.undo
        typed(screen.frame, "kick")
        c = ui_client.of(screen.panel)
        late = c.seconds() + ui_routing.LABEL_LINGER
        c.seconds = lambda: late                    # the typing lingers past: its step lands
        screen.frame(SETTLE)
        assert undo._focused is rig.one.undo and not rig.one.undo.latched
        assert "kick" in [m.label for m in rig.one.table.macros.values()]


def test_the_status_line_says_what_an_undo_took_back_until_the_history_moves(screen):
    """⌘Z on a typed fader: the status line names the step, past the message's own
    time while nothing else has moved; a redo says it too; a new edit ends it."""
    rig, panel = screen.rig, screen.panel
    pid = "shape.1.depth4"
    meta_has_the_focus(rig)
    screen.body = lambda: panel._fader(pid)
    screen.frame(2)
    click_for_text(screen.frame, screen.d.centre(pid), ctrl())
    typed(screen.frame, "5")
    tap(screen.frame, imgui.Key.enter)
    screen.frame(SETTLE)
    panel._message()
    rig.reg["edit.undo"].fire()
    screen.frame(2)
    text, warn = panel._message()
    assert text == "undid: panel: 4D depth" and not warn
    assert panel._message(now=time.monotonic() + 3 * MESSAGE_S)[0] == text
    rig.reg["edit.redo"].fire()
    screen.frame(2)
    assert panel._message()[0] == "redid: panel: 4D depth"
    deck_has_the_focus(rig)
    screen.frame(2)
    assert panel._message(now=time.monotonic() + 3 * MESSAGE_S) == ("", False)


def _name_field(screen, commit):
    """The real save-as and rename field, opened by its own road."""
    panel = screen.panel
    ui_loadable._begin_naming(panel, "k", "")
    screen.body = lambda: ui_loadable._name_field(panel, "k", commit)
    screen.frame(IDLE)
    assert imgui.get_io().want_text_input and not undo._hand


def test_a_name_fields_commit_sent_through_the_client_takes_focus_and_steps_on_the_deck(screen):
    """A commit sends its write through the panel's client: the landing is the person's own
    change, so it takes the focus and its step is on the deck."""
    rig = screen.rig
    meta_has_the_focus(rig)
    client = ui_client.of(screen.panel)

    def commit(name):
        client.send(Command("nudge", BRIGHT, {"norm": 0.1}), label=f"rename {name}")
    _name_field(screen, commit)
    typed(screen.frame, "x")
    tap(screen.frame, imgui.Key.enter)
    screen.frame(SETTLE)
    assert undo._focused is rig.one.undo and not rig.one.undo.latched
    assert rig.one.undo.stack[-1].label.endswith("rename x")


def test_a_typed_commit_inside_a_controllers_open_step_still_counts(screen):
    """The APC moves this deck out of focus, and inside its settle time the person types a value
    into the deck. The step was begun by the controller and opened nothing, but the typed value
    is the person's, a step of its own: focus comes here, ⌘Z takes the typed value back, and
    the next ⌘Z the controller's move."""
    rig = screen.rig
    meta_has_the_focus(rig)
    p = rig.one.reg[BRIGHT]
    screen.slider(BRIGHT)
    was = p.base
    typed(screen.frame, "0.7")
    p.step(1)                                           # the APC, the field still open
    go(rig, 1)
    apc = p.base
    assert rig.one.undo._open is not None and not rig.one.undo._opens
    tap(screen.frame, imgui.Key.enter)
    screen.frame(SETTLE)
    assert undo._focused is rig.one.undo and not rig.one.undo.latched
    rig.reg["edit.undo"].fire()
    assert p.base == pytest.approx(apc), rig.one.undo.status
    rig.reg["edit.undo"].fire()
    assert p.base == pytest.approx(was), rig.one.undo.status


def test_a_save_as_by_enter_moves_nothing(screen):
    """A save writes a file and makes no step, by the chip or by Enter: nothing to open, and the
    stack in focus stays as it was."""
    rig = screen.rig
    deck_has_the_focus(rig)
    steps = len(rig.one.undo.stack)
    _name_field(screen, lambda name: rig.lib.save_as(LOADABLE, name))
    typed(screen.frame, "kept")
    tap(screen.frame, imgui.Key.enter)
    screen.frame(SETTLE)
    assert "kept" in rig.lib.list(LOADABLE)
    assert undo._focused is rig.one.undo and len(rig.one.undo.stack) == steps


def test_the_hand_lasts_the_ticks_of_the_frame_that_first_sees_it():
    undo.by_hand(True)
    try:
        undo._ticked(5.0)
        undo._ticked(5.0)                   # every stack ticks at the frame's time
        assert undo.hand_kept()[0]
        kept = undo.hand_kept()
        undo.by_hand(False)                 # another client's batch lands as no one's …
        undo.keep_hand(kept)                # … and the panel's hand is put back
        assert undo.hand_kept() == kept
        undo._ticked(5.1)                   # the next frame's ticks: gone
        assert not undo.hand_kept()[0]
    finally:
        undo.by_hand(False)
