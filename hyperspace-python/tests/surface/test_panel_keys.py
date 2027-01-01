# ruff: noqa: F811 — `fake` is support.app_boundary's fixture, taken as each test's argument
"""A panel's keys as the engine reads them: the ``keys`` message checked,
kept per panel session (latest wins for what is down, presses accumulate),
read by the host's key source ahead of the frame's key rows, and let go when
the session ends; in process and over the real socket."""

from __future__ import annotations

import time
from types import SimpleNamespace

import glfw
import pytest
from support.app_boundary import fake  # noqa: F401
from support.presses import press_keys
from support.undo import boot
from support.wire import Engine as Rig

from hyperspace import app, undo
from hyperspace.routing import Binding
from hyperspace.surface import PANEL, ClientsDevice, Refusal, Surface
from hyperspace.surface import keys as K
from hyperspace.surface.wire import server as wire_server
from hyperspace.surface.wire.client import Engine, EngineError

B, TAB, Z = glfw.KEY_B, glfw.KEY_TAB, glfw.KEY_Z
SUPER = glfw.KEY_LEFT_SUPER


def _msg(down=(), pressed=(), typing=False, menu=False, where=False, **more):
    return {"down": list(down), "pressed": [list(p) for p in pressed], "typing": typing,
            "menu": menu, "where": where, **more}


def test_the_message_names_glfws_keys_and_modifiers():
    assert K.TAB == glfw.KEY_TAB
    assert K.PANEL_CHORDS == (glfw.KEY_V, glfw.KEY_LEFT_BRACKET, glfw.KEY_RIGHT_BRACKET)
    assert (K.MOD_SHIFT, K.MOD_CONTROL, K.MOD_ALT, K.MOD_SUPER) == (
        glfw.MOD_SHIFT, glfw.MOD_CONTROL, glfw.MOD_ALT, glfw.MOD_SUPER)
    assert K.MODIFIER_KEYS[K.MOD_SUPER] == (glfw.KEY_LEFT_SUPER, glfw.KEY_RIGHT_SUPER)
    assert K.MODIFIER_KEYS[K.MOD_SHIFT] == (glfw.KEY_LEFT_SHIFT, glfw.KEY_RIGHT_SHIFT)
    assert K.KEY_LO == glfw.KEY_SPACE and K.KEY_HI == glfw.KEY_LAST
    assert K.mods_of({glfw.KEY_RIGHT_SUPER, B}) == K.MOD_SUPER


@pytest.mark.parametrize("bad", [
    [], {"down": [1]}, {"down": [B] * (K.MAX_DOWN + 1)}, {"down": [True]},
    {"pressed": [[B]]}, {"pressed": [[B, -1]]}, {"pressed": [[B, 1]] * (K.MAX_PRESSED + 1)},
    {"typing": 1}, {"menu": "yes"}, {"where": 3}, {"chords": [["B", ["HYPER"]]]},
])
def test_a_message_that_does_not_read_is_refused_in_words_and_keeps_nothing(bad):
    got = K.read(bad)
    assert isinstance(got, Refusal) and got.code == "bad-value" and "keys takes" in got.words


def test_latest_wins_for_what_is_down_and_presses_accumulate_until_taken():
    k = K.PanelKeys()
    k.take(K.read(_msg(down=[B], pressed=[(B, 0)])), now=1.0)
    k.take(K.read(_msg(down=[], pressed=[(Z, K.MOD_SUPER)])), now=1.01)
    assert k.held(1.02) == (frozenset(), frozenset())           # B let go
    assert k.take_presses() == [(B, 0), (Z, K.MOD_SUPER)]       # both, in order: a tap is not lost
    assert k.take_presses() == []
    for i in range(K.KEPT + 5):
        k.take(K.read(_msg(pressed=[(B, i % 8)])), now=2.0)
    assert len(k.presses) == K.KEPT                             # the oldest went first
    assert k.presses[-1] == (B, (K.KEPT + 4) % 8)


def test_typing_drops_a_press_and_a_held_key_by_the_flags_of_the_message_that_carried_it():
    k = K.PanelKeys()
    k.take(K.read(_msg(down=[B, TAB], pressed=[(B, 0), (TAB, 0)], typing=True)), now=1.0)
    assert k.held(1.0) == (frozenset({TAB}), frozenset({B, TAB}))   # Tab is read through a field
    assert k.take_presses() == [(TAB, 0)]
    k.take(K.read(_msg(down=[TAB], pressed=[(TAB, 0)], typing=True, menu=True)), now=1.1)
    assert k.held(1.1)[0] == frozenset() and k.take_presses() == []  # …not through a menu's
    k.take(K.read(_msg(down=[B], typing=False)), now=1.2)
    assert k.held(1.2)[0] == frozenset({B}) and k.take_presses() == []


def test_a_silent_session_holds_nothing_down():
    k = K.PanelKeys()
    k.take(K.read(_msg(down=[B])), now=10.0)
    assert k.held(10.0 + K.STALE_S - 0.01)[0] == {B}
    assert k.held(10.0 + K.STALE_S) == (frozenset(), frozenset())


def test_the_chords_are_kept_until_a_message_says_them_again():
    k = K.PanelKeys()
    k.take(K.read(_msg(chords=[["H", []], ["P", ["SUPER", "SHIFT"]]])), now=0.0)
    k.take(K.read(_msg()), now=0.1)
    assert k.chords == [("H", frozenset()), ("P", frozenset({"SUPER", "SHIFT"}))]


# ---- per session, on the clients device ----


@pytest.fixture()
def device(tmp_path):
    r = boot(tmp_path / "home")
    api = Surface(deck=r.deck)
    yield api, ClientsDevice(api)
    undo.install(None)


def test_only_a_panel_sends_its_keys_and_an_ended_session_holds_none(device):
    api, dev = device
    perf = api.hello("telephone", role="performer")
    got = dev.keys(perf, _msg(down=[B]))
    assert isinstance(got, Refusal) and got.code == "role"
    panel = api.hello("panel", role=PANEL)
    assert dev.keys(panel, {"down": "B"}).code == "bad-value"
    assert dev.panel_keys() == []                                # a refused message keeps nothing
    assert dev.keys(panel, _msg(down=[B], pressed=[(B, 0)]), now=time.monotonic()) is None
    keys = app.Keys(None, panels=dev.panel_keys)
    keys.begin()
    assert keys.down(B) and keys.pressed(B)
    api.bye(panel.id)                                            # the panel died with B held
    keys.begin()
    assert dev.panel_keys() == [] and not keys.down(B) and not keys.pressed(B)


# ---- the host's key source ----


class _Panels:
    """A panel session's keys, as `ClientsDevice.panel_keys` hands them."""

    def __init__(self):
        self.k = K.PanelKeys()

    def say(self, **msg):
        self.k.take(K.read(_msg(**msg)), now=time.monotonic())

    def __call__(self):
        return [self.k]


def test_a_tap_shorter_than_a_frame_is_one_press_with_the_modifiers_it_was_made_with(fake):
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(pressed=[(SUPER, K.MOD_SUPER), (glfw.KEY_R, K.MOD_SUPER)])   # down and up, between frames
    keys.begin()
    assert keys.super() and not keys.shift()
    assert keys.pressed(glfw.KEY_R) and not keys.pressed(glfw.KEY_R)        # once
    keys.begin()
    assert not keys.super() and not keys.pressed(glfw.KEY_R)


def test_a_held_panel_key_is_one_edge_and_counts_as_down_until_let_go(fake):
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(down=[B], pressed=[(B, 0)])
    keys.begin()
    assert keys.pressed(B)
    panels.say(down=[B])
    keys.begin()
    assert not keys.pressed(B) and keys.held(B, 5.0) == 0.0 and keys.held(B, 5.5) == 0.5
    panels.say(down=[])
    keys.begin()
    assert not keys.down(B) and keys.held(B, 6.0) == 0.0


def test_a_key_pressed_while_the_panel_typed_is_no_edge_when_it_stops(fake):
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(down=[B], pressed=[(B, 0)], typing=True)
    keys.begin()
    assert not keys.pressed(B) and not keys.down(B)
    panels.say(down=[B], typing=False)          # still held, the field let go: the field's press
    keys.begin()
    assert not keys.pressed(B) and keys.down(B)


def test_tab_goes_through_a_text_field_to_the_rows_but_not_through_the_palette(fake):
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(down=[TAB], pressed=[(TAB, 0)], typing=True, menu=True)
    keys.begin()
    assert not keys.pressed(TAB)
    panels.say(down=[], typing=True)
    keys.begin()
    panels.say(down=[TAB], pressed=[(TAB, 0)], typing=True)
    keys.begin()
    assert keys.pressed(TAB)


def test_a_held_panel_key_never_fires_again_after_a_stall_or_a_claim(fake):
    """A press is a panel's only edge: a key it holds past a stall (its
    session silent past `STALE_S`), or the ⌘V it claimed for itself and
    left out of its presses, is down and fires nothing."""
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(down=[B], pressed=[(B, 0)])
    keys.begin()
    assert keys.pressed(B)
    panels.k.at -= K.STALE_S                        # the engine stalled
    keys.begin()
    assert not keys.down(B) and not keys.pressed(B)
    panels.say(down=[B])                            # its resend, the key still held
    keys.begin()
    assert keys.down(B) and not keys.pressed(B)
    panels.say(down=[SUPER, glfw.KEY_V], pressed=[(SUPER, K.MOD_SUPER)])
    keys.begin()
    assert keys.super() and not keys.pressed(glfw.KEY_V)


def test_each_panel_press_reads_with_its_own_modifiers(fake):
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(pressed=[(B, 0), (glfw.KEY_C, K.MOD_SHIFT)])
    keys.begin()
    assert not keys.shift()                         # not every press held it
    assert keys.pressed(B) and not keys.shift()
    assert keys.pressed(glfw.KEY_C) and keys.shift()


def test_cmd_z_pressed_in_a_render_window_goes_by_where_the_panel_said(fake):
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    assert keys.where() is False                    # no panel heard
    panels.say(where=True)
    keys.begin()
    fake.keys.add(("render", Z))
    assert keys.pressed(Z) and keys.where() is True


def test_cmd_z_goes_by_where_the_panel_said_the_mouse_is(fake):
    """``where`` is the panel's `in_meta_section`, read by `undo.where`."""
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    deck, meta, dev = (SimpleNamespace(name=n) for n in ("deck", "meta", "kick"))
    undo.install(deck)          # type: ignore[arg-type]
    undo.install_meta(meta)     # type: ignore[arg-type]
    undo.install_device("kick", dev)    # type: ignore[arg-type]
    undo.where(keys.where)
    try:
        for where, stack in ((True, meta), (False, deck), ("device:kick", dev)):
            panels.say(where=where)
            keys.begin()
            assert undo.here() is stack, where
        panels.say(where=None)                  # over the playlist: no stack
        keys.begin()
        assert undo.here() is None
    finally:
        undo.install_device("kick", None)
        undo.install_meta(None)
        undo.install(None)


def test_what_a_panel_said_goes_with_its_session_though_it_held_no_key(fake):
    """An idle panel gone takes its rows and its ⌘Z place with it: the rows
    read at launch stand again, and ⌘Z goes by the deck."""
    panels = _Panels()
    sessions = [panels.k]
    keys = app.Keys("render", panels=lambda: sessions)
    panels.say(where=True, chords=[["B", ["SHIFT"]]])
    keys.begin()
    assert keys.chords() and keys.where() is True
    sessions.clear()
    keys.begin()
    assert keys.chords() == [] and keys.where() is False


def test_the_panels_own_rows_settle_the_engines_chord(fake):
    """A panel's row on ⇧B makes the engine's bare B stand down for ⇧B
    (`Router.keys(beside=)`)."""
    panels = _Panels()
    keys = app.Keys("render", panels=panels)
    panels.say(chords=[["B", ["SHIFT"]]])
    keys.begin()
    assert keys.chords() == [("B", frozenset({"SHIFT"}))]


# ---- over the real socket ----


@pytest.fixture()
def wired(tmp_path):
    r = Rig(tmp_path / "home", entry={"roles": ["performer", "plugin", "panel"]}).start()
    yield r
    r.close()


def _row(r, fired: list[str]) -> None:
    """A row on B (the house's tap, or one learned there), which says when it fires."""
    with r.held() as rr:
        if not any(b.source == "key:B" for b in rr.router.table.of("key")):
            rr.router.table.add(Binding("key:B", "tempo.tap"))
        assert [b.target for b in rr.router.table.of("key") if b.source == "key:B"] == ["tempo.tap"]
        rr.reg["tempo.tap"].fire = lambda: fired.append("tempo.tap")


def _step_1(r, keys) -> None:
    """The frame's key rows, between two of the engine's frames."""
    with r.held() as rr:
        keys.begin()
        press_keys(rr.router, keys)


def _until(r, cond, wait: float = 5.0) -> None:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if r.frames(1, lambda rr: cond()):
            return
    raise AssertionError("never")


def test_a_panel_over_the_wire_fires_a_learned_key_row_unless_it_was_typing(wired, fake):
    fired: list[str] = []
    _row(wired, fired)
    keys = app.Keys(None, panels=wired.clients.panel_keys)
    with Engine.connect(wired.dir, name="panel", role="panel", read=False) as eng:
        assert "keys" in eng.welcome["ops"]
        eng.keys(_msg(down=[B], pressed=[(B, 0)], typing=True))      # typed into a field
        _until(wired, lambda: wired.clients.panel_keys() != [])
        _step_1(wired, keys)
        assert fired == []
        eng.keys(_msg(down=[], typing=True))
        eng.keys(_msg(down=[B], pressed=[(B, 0)]))                    # pressed on the panel
        _until(wired, lambda: (wired.clients.panel_keys() or [K.PanelKeys()])[0].presses != [])
        _step_1(wired, keys)
        assert fired == ["tempo.tap"]
        _step_1(wired, keys)
        assert fired == ["tempo.tap"]                                 # held: one press
        with pytest.raises(EngineError) as e:                         # a bad one is refused in words
            eng.ask({"op": "keys", "keys": {"down": ["B"]}})
        assert e.value.code == "bad-value"


def test_a_performers_keys_are_refused(wired):
    with Engine.connect(wired.dir, name="telephone", read=False) as eng:
        assert "keys" not in eng.welcome["ops"]
        with pytest.raises(EngineError) as e:
            eng.ask({"op": "keys", "keys": _msg(down=[B])})
        assert e.value.code == "role"
    assert wired.clients.panel_keys() == []


def test_a_key_held_when_the_panel_dies_is_let_go(wired, fake):
    keys = app.Keys(None, panels=wired.clients.panel_keys)
    eng = Engine.connect(wired.dir, name="panel", role="panel", read=False)
    eng.keys(_msg(down=[B], pressed=[(B, 0)]))
    _until(wired, lambda: wired.clients.panel_keys() != [])
    with wired.held():
        keys.begin()
        assert keys.down(B)
    eng.ctx.destroy(linger=0)                       # no bye: the process is simply gone
    _until(wired, lambda: wired.clients.panel_keys() == [])
    with wired.held():
        keys.begin()
        assert not keys.down(B) and not keys.pressed(B)
    assert wire_server.OPS.index("keys") < wire_server.OPS.index("ping")
