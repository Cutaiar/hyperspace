"""The panel window's keys (`ui_keys.Reader`, `frame`): read by polling, the
panel's chords claimed, the rest sent to the engine as a ``keys`` message and
heard by the panel's own rows."""

from __future__ import annotations

from types import SimpleNamespace

import glfw
import pytest
from support.ui_shell import build_rig, landed

from hyperspace import ui_command, ui_keys
from hyperspace.surface import keys as K
from hyperspace.ui import PAGE_KEYS, PageHistory

SUPER, LB, H, TAB = glfw.KEY_LEFT_SUPER, glfw.KEY_LEFT_BRACKET, glfw.KEY_H, glfw.KEY_TAB


class Window:
    """A panel window's keys as GLFW's sticky mode reads them: a key held
    reads down, and one pressed and let go since the last read reads down once."""

    def __init__(self):
        self.held: set[int] = set()
        self.tapped: set[int] = set()

    def get_key(self, _win, key: int) -> int:
        down = key in self.held or key in self.tapped
        self.tapped.discard(key)
        return glfw.PRESS if down else glfw.RELEASE


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture()
def rig(tmp_path):
    with build_rig(tmp_path) as r:
        yield r


def _reader(win: Window, clock: Clock | None = None) -> ui_keys.Reader:
    return ui_keys.Reader("panel", get_key=win.get_key, seconds=clock or Clock())


def _io(typing: bool = False):
    return SimpleNamespace(want_capture_keyboard=typing)


def test_a_key_tapped_between_two_panel_frames_is_one_press_with_its_modifiers():
    win = Window()
    r = _reader(win)
    win.tapped |= {SUPER, glfw.KEY_R}
    r.poll(False, False)
    assert r.new == [(glfw.KEY_R, K.MOD_SUPER), (SUPER, K.MOD_SUPER)]
    assert r.super() and r.pressed(glfw.KEY_R) and not r.pressed(glfw.KEY_R)
    r.poll(False, False)
    assert r.new == [] and r.down == frozenset() and not r.super()


def test_a_key_pressed_while_typing_counts_for_neither_side_but_tab(rig):
    win = Window()
    r = _reader(win)
    win.held |= {H, TAB}
    r.poll(True, False)
    assert r.edges == {TAB}                         # Tab goes through a field…
    r.poll(True, True)
    assert r.edges == set()                         # …not through a menu's search
    win.held.clear()
    r.poll(False, False)
    win.held.add(H)
    r.poll(False, False)
    assert r.edges == {H}


def _page_back(panel) -> tuple[int, int]:
    """Two views the panel has been on, the second showing now."""
    a, b = PAGE_KEYS.index("graph"), PAGE_KEYS.index("system")
    panel.page = a
    panel.history = PageHistory(a)
    panel.page = b
    panel.history.note((b, None))
    return a, b


def test_cmd_bracket_steps_the_history_and_leaves_the_bracket_out_of_the_message(rig):
    """⌘[ goes back and the bracket's edge is the chord's: the engine's bare
    [ (brightness) never hears it."""
    panel = rig.panel
    a, _ = _page_back(panel)
    win = Window()
    win.held |= {SUPER, LB}
    r = _reader(win)
    r.poll(False, False)
    ui_keys.claim(panel, r)
    assert panel.page == a
    doc = r.message(panel)
    assert doc is not None and doc["down"] == sorted({SUPER, LB})
    assert [k for k, _ in doc["pressed"]] == [SUPER]              # the bracket's press is the chord's


def test_cmd_brackets_walk_the_pages_visited(rig):
    """⌘[ / ⌘] walk `ui.PageHistory` as a browser's back and forward do:
    a visit made after going back drops the forward run."""
    panel = rig.panel
    panel.page = 1
    panel.history = PageHistory(1)
    win = Window()
    r = _reader(win)

    def frame() -> None:
        r.poll(False, False)
        ui_keys.claim(panel, r)

    def press(key: int) -> int:
        win.held.clear()
        frame()
        win.held |= {SUPER, key}
        frame()
        return panel.page
    for page in (4, 8):                     # the rail: view → camera → routing
        panel.page = page
        frame()
    assert press(glfw.KEY_LEFT_BRACKET) == 4
    assert press(glfw.KEY_LEFT_BRACKET) == 1
    assert press(glfw.KEY_LEFT_BRACKET) == 1        # the oldest: nothing further back
    assert press(glfw.KEY_RIGHT_BRACKET) == 4
    panel.page = 2                                  # a new visit…
    assert press(glfw.KEY_RIGHT_BRACKET) == 2       # …and routing is no longer forward
    assert press(glfw.KEY_LEFT_BRACKET) == 4


def test_the_palettes_chord_gives_the_panels_window_the_keyboard(rig, monkeypatch):
    """A panel row's ⌘K asks for the palette, whose field and Esc are this
    window's: the window takes the keyboard."""
    focused: list[str] = []
    monkeypatch.setattr(glfw, "focus_window", focused.append)
    win = Window()
    r = _reader(win)
    win.held.add(glfw.KEY_K)                                      # bare K is no chord of the palette's
    ui_keys.frame(rig.panel, r, _io())
    assert focused == []
    win.held.clear()
    ui_keys.frame(rig.panel, r, _io())
    win.held |= {SUPER, glfw.KEY_K}
    ui_keys.frame(rig.panel, r, _io())
    assert focused == ["panel"]


def test_the_panel_process_sends_its_keys_and_its_own_rows_hear_the_same_press(rig):
    panel = rig.panel
    was = panel.open
    win = Window()
    r = _reader(win)
    win.held.add(H)
    ui_keys.frame(panel, r, _io(typing=True))                     # typed into a field: nothing
    assert panel.open == was
    landed(panel)
    [k] = rig.clients.panel_keys()
    assert k.typing and k.take_presses() == [] and k.held(k.at)[0] == frozenset()
    win.held.clear()
    ui_keys.frame(panel, r, _io())
    win.held.add(H)
    ui_keys.frame(panel, r, _io())                                # pressed on the panel
    assert panel.open != was                                      # its own row: H the panel
    landed(panel)                                                 # the engine's frame reads the message
    [k] = rig.clients.panel_keys()
    assert k.take_presses() == [(H, 0)] and H in k.held(k.at)[0]
    assert ("H", frozenset()) in k.chords                         # its rows, for the engine's chord
    assert k.where == panel.in_meta_section()                     # what ⌘Z goes by


def test_tab_is_the_palettes_while_it_is_up(rig, monkeypatch):
    panel = rig.panel
    win = Window()
    r = _reader(win)
    monkeypatch.setattr(ui_command, "is_open", lambda p: True)
    win.held.add(TAB)
    ui_keys.frame(panel, r, _io(typing=True))
    landed(panel)                                                 # the engine's frame reads the message
    [k] = rig.clients.panel_keys()
    assert k.menu and k.take_presses() == [] and TAB not in k.held(k.at)[0]


def test_a_message_goes_on_a_change_and_again_while_a_key_is_held(rig):
    panel = rig.panel
    win, clock = Window(), Clock()
    r = _reader(win, clock)
    r.poll(False, False)
    first = r.message(panel)
    assert first is not None and "chords" in first               # the rows, the first time
    r.poll(False, False)
    assert r.message(panel) is None                               # nothing new, nothing held
    win.held.add(glfw.KEY_B)
    r.poll(False, False)
    got = r.message(panel)
    assert got is not None and got["pressed"] == [[glfw.KEY_B, 0]] and "chords" not in got
    r.poll(False, False)
    assert r.message(panel) is None                               # held, sent a moment ago
    clock.t += K.RESEND_S * 1.5
    r.poll(False, False)
    again = r.message(panel)
    assert again is not None and again["down"] == [glfw.KEY_B] and again["pressed"] == []
    win.held.clear()
    r.poll(False, False)
    assert r.message(panel)["down"] == []                         # let go: said at once


def test_the_rows_are_said_again_after_a_while_and_after_a_refusal(rig, monkeypatch):
    panel = rig.panel
    win, clock = Window(), Clock()
    r = _reader(win, clock)
    r.poll(False, False)
    assert "chords" in r.message(panel)
    win.held.add(glfw.KEY_B)
    r.poll(False, False)
    assert "chords" not in r.message(panel)
    clock.t += K.CHORDS_S
    win.held.clear()
    r.poll(False, False)
    assert "chords" in r.message(panel)             # a new session hears them in time
    client = rig.panel.client
    monkeypatch.setattr(client, "keys", lambda doc: K.read([]))      # refused
    win.held.add(glfw.KEY_B)
    ui_keys.frame(panel, r, _io())
    assert r.chords is None
