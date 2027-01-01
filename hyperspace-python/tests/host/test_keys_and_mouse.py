# ruff: noqa: F811 — `fake` is support.app_boundary's fixture, taken as each test's argument
"""The keys (Q, Esc, Cmd+R, Cmd+[ ], the depth ride) and the mouse on
output 1's window, over fake GLFW state."""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest
from support.analyzer import engine
from support.app_boundary import _host, fake  # noqa: F401
from support.meta_controller import _pointed
from support.presses import hand_on, press_keys
from support.undo import boot

from hyperspace import app, gamepad, tapers, undo
from hyperspace.app import D4_RATE0, _zoom_about
from hyperspace.control import Control
from hyperspace.deck import MOUSE
from hyperspace.params import Registry, build_registry
from hyperspace.render import ViewState
from hyperspace.routing import Binding

OCT = tapers.OCT                                   # T_DEPTH: detents per octave of (depth − 1)


def _ride_depth(p, octaves):
    p.nudge(gamepad.depth_ride(p, octaves))


@pytest.fixture()
def rig(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


def _look(deck) -> dict:
    """What a loadable patch is, on one deck: nothing here may move when the other acts."""
    t = deck.table
    return {"bases": deck.reg.snapshot(part="patch"),
            "routes": [b.to_json() for b in t.routes()],
            "desk": [b.to_json() for b in t.desk()],
            "name": deck.loaded_patch.current,
            "landing": deck.loaded_patch.landing[1],
            "labels": dict(deck.loaded_patch.labels),
            "lit": deck.loaded_patch.active_slot,
            "steps": [s.label for s in deck.undo.stack]}


def _registry():
    audio, _ = engine()
    return build_registry(ViewState(), Control(audio), audio)


def _view():
    """A yaw (wrapping), a zoom (log), a pan and the real 4D depth taper on one object."""
    obj = SimpleNamespace(yaw=0.0, zoom=1.0, pan=[0.0, 0.0], depth4=tapers.T_DEPTH.map(80))
    reg = Registry()
    reg.continuous("shape.1.orientation.y", "Yaw", lambda: obj.yaw, lambda v: setattr(obj, "yaw", v),
                   lo=-math.pi, hi=math.pi, wrap=True)
    reg.continuous("shape.1.scale", "Zoom", lambda: obj.zoom, lambda v: setattr(obj, "zoom", v),
                   lo=0.05, hi=40.0, log=True)
    for i, axis in enumerate("xy"):
        reg.continuous(f"shape.1.position.{axis}", f"Pan {axis}", lambda i=i: obj.pan[i],
                       lambda v, i=i: obj.pan.__setitem__(i, v), lo=-4000.0, hi=4000.0)
    reg.continuous("shape.1.depth4", "4D depth", lambda: obj.depth4,
                   lambda v: setattr(obj, "depth4", v), taper=tapers.T_DEPTH)
    return obj, reg


def _frames(reg, p, offset: float, n: int, move) -> None:
    """n frames: the writer moves, the performer holds `offset`, apply() lands both."""
    for _ in range(n):
        move()
        p.modulate(offset)
        reg.apply()


# ---- the keys

def test_keys_fire_on_the_edge_from_any_render_window_with_their_modifiers(fake):
    g = app.glfw
    keys = app.Keys("render", ["out2"])
    assert not keys.pressed(g.KEY_B)
    fake.keys.add(("render", g.KEY_B))
    assert keys.pressed(g.KEY_B)
    assert not keys.pressed(g.KEY_B) and keys.down(g.KEY_B)   # held, not re-fired
    fake.keys.clear()
    assert not keys.pressed(g.KEY_B)
    fake.keys.add(("out2", g.KEY_B))                          # a later output's window counts too
    assert keys.pressed(g.KEY_B)
    # the control window's keys are its panel's to say (`ui_keys`), never read here
    fake.keys.clear()
    keys = app.Keys("render")
    fake.keys.add(("ctrl", g.KEY_B))
    assert not keys.pressed(g.KEY_B) and not keys.down(g.KEY_B)

    # the modifiers the table spells, read from any render window
    fake.keys.clear()
    keys = app.Keys("render", ["out2"])
    assert not keys.shift() and not keys.super() and not keys.control()
    fake.keys.add(("out2", g.KEY_RIGHT_SHIFT))
    fake.keys.add(("render", g.KEY_LEFT_SUPER))
    assert keys.shift() and keys.super() and not keys.control()
    fake.keys.add(("render", g.KEY_RIGHT_CONTROL))
    assert keys.control()
    # every modifier the table may spell is one the adapter reads
    from hyperspace.routing import MODIFIERS
    assert MODIFIERS == ("SHIFT", "SUPER", "CONTROL")
    assert all(callable(getattr(keys, m.lower())) for m in MODIFIERS)


def test_a_keys_hold_time_reads_the_frames_clock(fake):
    """held() is measured on the `now` the loop hands it, not a clock of
    its own: the same instant every other frame reader sees."""
    g = app.glfw
    keys = app.Keys("render")
    assert keys.held(g.KEY_UP, 10.0) == 0.0
    fake.keys.add(("render", g.KEY_UP))
    assert keys.held(g.KEY_UP, 10.0) == 0.0          # the press frame
    assert keys.held(g.KEY_UP, 10.25) == pytest.approx(0.25)
    assert keys.held(g.KEY_UP, 11.0) == pytest.approx(1.0)
    fake.keys.clear()
    assert keys.held(g.KEY_UP, 11.1) == 0.0
    fake.keys.add(("render", g.KEY_UP))
    assert keys.held(g.KEY_UP, 12.0) == 0.0          # a new press starts over


def test_no_bare_key_quits_and_cmd_r_restarts_and_claims_rs_edge():
    """No key the loop polls quits — neither Esc nor Q, which both used to
    be a keystroke away from ending a show; the close button, Ctrl+C and the
    window manager's own ⌘Q are what quit, and none comes through here. Cmd+R
    restarts the process, and the panel's restart button restarts too. R
    alone is a table row: the loop leaves its edge for `router.keys`; with ⌘
    held the loop claims the edge first, so the `key:R` row (shape.1.reset)
    never hears a restart."""
    g = app.glfw
    log: list[str] = []
    for key in (g.KEY_ESCAPE, g.KEY_Q):
        h = _host(log, pressed={key})
        app.frame(h, now=1.0, dt=1 / 60)
        assert "quit" not in log, key                           # no footgun
        log.clear()
    # and Q is free for a row of the table, as any other letter is
    assert "Q" not in app.LOOP_KEYS
    h = _host(log, pressed={g.KEY_R})
    app.frame(h, now=1.0, dt=1 / 60)
    assert "restart" not in log and h.reg.fired == []           # the loop leaves R alone…
    assert h.keys.pressed(g.KEY_R)                               # …its edge is the table's
    log.clear()
    h = _host(log, pressed={g.KEY_R}, super_=True)
    app.frame(h, now=1.0, dt=1 / 60)
    assert log.count("restart") == 1 and h.reg.fired == []
    assert log.index("restart") < log.index("router.keys")
    assert not h.keys.pressed(g.KEY_R)                           # claimed before the table
    log.clear()
    h = _host(log)
    h.stage.restart()                                           # app.restart, the panel's button
    app.frame(h, now=1.0, dt=1 / 60)
    assert log[-1] == "restart" and h.stage.restart_requested is False


def test_the_panels_chords_in_a_render_window_are_claimed_from_the_table():
    """⌘V and ⌘[ / ⌘] are the panel's chords: pressed with ⌘ in a render
    window their edges are taken before the table's rows, so brightness (the
    bare [ ]) never hears them; bare, they are the table's."""
    g = app.glfw
    for key in (g.KEY_V, g.KEY_LEFT_BRACKET, g.KEY_RIGHT_BRACKET):
        for sup in (True, False):
            h = _host([], pressed={key}, super_=sup)
            app.frame(h, now=1.0, dt=1 / 60)
            assert h.keys.pressed(key) is not sup, (key, sup)


def test_a_panels_chord_in_a_render_window_is_never_the_bare_keys_row_with_no_panel_attached(rig):
    """⌘K is the panel's command palette: pressed in a render window with no
    panel saying its rows, it leaves the table's bare K alone."""
    g = app.glfw
    rig.one.router.table.add(Binding("key:K", "shape.1.points", "toggle"))
    was = rig.one.reg["shape.1.points"].value
    for sup, fires in ((True, False), (False, True)):
        h = _host([], pressed={g.KEY_K}, super_=sup)
        h.stage.nav_chords = [("K", frozenset({"SUPER"}))]
        h.router.keys = lambda keys, beside, hand: press_keys(rig.one.router, keys, beside)
        app.frame(h, now=1.0, dt=1 / 60)
        assert (rig.one.reg["shape.1.points"].value != was) is fires, sup


def test_the_rows_a_panel_says_stand_in_place_of_the_ones_read_at_launch(rig):
    """A panel started after a row left ``navigation.json`` says its rows
    without it: the engine's bare key fires with that modifier held again."""
    g = app.glfw
    assert [b.target for b in rig.one.router.table.of("key") if b.source == "key:P"] == ["shape.1.points"]
    was = rig.one.reg["shape.1.points"].value
    h = _host([], pressed={g.KEY_P})
    h.keys.shift = lambda: True
    h.stage.nav_chords = [("P", frozenset({"SHIFT"}))]
    h.keys.panel_chords = [("P", frozenset({"SUPER"}))]
    h.router.keys = lambda keys, beside, hand: press_keys(rig.one.router, keys, beside)
    app.frame(h, now=1.0, dt=1 / 60)
    assert rig.one.reg["shape.1.points"].value != was


@pytest.mark.parametrize("performer", [True, False], ids=["performer", "no-performer"])
def test_riding_depth_moves_the_base_in_octaves_with_or_without_a_performer(performer):
    """↑ at the instant of the press: D4_RATE0 octaves/s is 0.0075 per
    frame at 60 Hz, well under T_DEPTH's 0.05-octave detent. The base
    must move on the very first frame and add up exactly — set_value's
    detent snap would have parked it for a second of hold. Under a
    performer only the base moves, and their share of depth is untouched;
    with none, the object takes the raw value each frame, and a gamepad
    trigger at 60 % (0.0024 oct/frame) moves it too."""
    obj, reg = _view()
    depth = reg["shape.1.depth4"]
    o, n, off = D4_RATE0 / 60, 40, 0.1
    assert o == pytest.approx(0.0075) and o * OCT < 0.5   # sub-detent, the case that stuck
    if performer:
        start = depth.base
        _frames(reg, depth, off, 1, lambda: _ride_depth(depth, o))
        assert depth.base > start                                 # it moved, this frame
        _frames(reg, depth, off, n - 1, lambda: _ride_depth(depth, o))
        want = tapers.T_DEPTH.map(80 + n * o * OCT)               # 80 detents + 0.3 octave
        assert depth.base == pytest.approx(want, rel=1e-9)
        assert obj.depth4 == pytest.approx(
            tapers.T_DEPTH.map(80 + n * o * OCT + off * 160), rel=1e-9)
        reg.apply()
        assert obj.depth4 == pytest.approx(want, rel=1e-9)
    else:
        for _ in range(n):
            _ride_depth(depth, o)
        assert obj.depth4 == pytest.approx(tapers.T_DEPTH.map(86), rel=1e-9)
        before = obj.depth4
        _ride_depth(depth, 0.6 * 2.4 / 60)
        assert obj.depth4 > before


# ---- the mouse

def test_the_mouse_turns_pans_and_zooms_on_the_base(fake):
    """Left drag turns the target, shift-drag or right-drag pans, the wheel zooms about
    the cursor — every one a relative move on the param's base."""
    g = app.glfw
    reg = _registry()
    view = ViewState()
    mouse = app.Mouse("render", reg, view)
    yaw, pitch, zoom = reg["shape.1.orientation.y"], reg["shape.1.orientation.x"], reg["shape.1.scale"]
    pan_x, pan_y = reg["shape.1.position.x"], reg["shape.1.position.y"]
    y0, p0, z0 = yaw.base, pitch.base, zoom.base
    # a press anchors the drag; the next frame's movement is the move
    fake.cursor, fake.buttons = (100.0, 100.0), {g.MOUSE_BUTTON_LEFT}
    mouse.poll(shift=False)
    fake.cursor = (140.0, 120.0)
    mouse.poll(shift=False)
    assert yaw.base == pytest.approx(y0 + 40 * 0.005)
    assert pitch.base == pytest.approx(p0 + 20 * 0.005)
    assert (pan_x.base, pan_y.base) == (0.0, 0.0)
    # shift turns the same drag into a pan (a trackpad has no right button)
    mouse.poll(shift=True)                            # re-anchors as a pan
    fake.cursor = (150.0, 110.0)
    mouse.poll(shift=True)
    # the pan is in world units — the cursor's px over the px a
    # unit spans at the origin through the default camera (no deck: no scene shown)
    unit = app._px_per_unit(None, *g.get_window_size("render"))
    assert (pan_x.base, pan_y.base) == pytest.approx((10.0 / unit, -10.0 / unit))
    # letting go ends it; the wheel zooms
    fake.buttons.clear()
    mouse.poll(shift=False)
    assert fake.scroll is not None
    fake.scroll("render", 0.0, 2.0)
    mouse.poll(shift=False)
    assert zoom.base == pytest.approx(min(z0 * 2.0 ** (2.0 * 0.15), zoom.hi))
    assert zoom.base > z0


@pytest.mark.parametrize("pinned", [False, True], ids=["free", "pinned"])
def test_a_wheel_zoom_keeps_the_point_under_the_cursor_even_with_the_zoom_pinned(pinned):
    obj, reg = _view()
    zoom, px, py = reg["shape.1.scale"], reg["shape.1.position.x"], reg["shape.1.position.y"]
    f = 2.0 ** 0.15
    if not pinned:
        # no performer: the picture zooms by the wheel's factor about the
        # projection centre, and the pan moves so the cursor's point stays put
        _zoom_about(zoom, px, py, obj, 1.0, 100.0, 500.0, 800.0,
                    600.0, hand=hand_on(reg))
        assert obj.zoom == pytest.approx(f)
        # the pan in world units, 0.3 × 600 = 180 px a unit here
        assert obj.pan[0] == pytest.approx((400 - 100) / 180 * (f - 1))
        assert obj.pan[1] == pytest.approx((300 - 500) / 180 * (f - 1))
        return
    # base 30×, a performer pushing the effective past 40× — the picture
    # is pinned at the stop. Wheeling in moves the base (what shows when the
    # performer leaves) and nothing on screen, so the pan must not move.
    obj.zoom = 30.0
    zoom.modulate(0.5)
    reg.apply()
    assert obj.zoom == pytest.approx(40.0) and zoom.base == pytest.approx(30.0)
    _zoom_about(zoom, px, py, obj, 1.0, 100.0, 500.0, 800.0, 600.0, hand=hand_on(reg))
    assert zoom.base == pytest.approx(30.0 * f)
    assert obj.pan == pytest.approx([0.0, 0.0], abs=1e-9)
    assert (px.base, py.base) == pytest.approx((0.0, 0.0), abs=1e-9)
    # off the stop, the pan follows the ratio the picture actually moves by:
    # a base ×f under a performer's ratio K lands at min(30·K·f, 40)
    reg.apply()                                    # the performer lets go
    obj.zoom = 30.0
    zoom.modulate(0.03)                            # 36.7×: the wheel's ×1.11 hits the stop
    reg.apply()
    eff = obj.zoom
    assert 36.0 < eff < 40.0 and eff * 2.0 ** 0.15 > 40.0
    _zoom_about(zoom, px, py, obj, 1.0, 100.0, 500.0, 800.0, 600.0, hand=hand_on(reg))
    factor = min(eff * 2.0 ** 0.15, 40.0) / eff
    assert 1.0 < factor < 2.0 ** 0.15
    assert obj.pan[0] == pytest.approx((400 - 100) / 180 * (factor - 1))


def test_the_mouse_drives_the_deck_its_pointer_is_on(rig, fake):
    meta, one, two = rig.meta, rig.one, rig.two
    g = app.glfw
    mouse = app.Mouse("render", one.reg, one.view, pointer=meta.pointer(MOUSE))
    assert mouse.turn[1] is one.reg["shape.1.orientation.y"]
    meta.point(MOUSE, two)
    before, was = _look(one), two.reg["shape.1.orientation.y"].base
    fake.cursor, fake.buttons = (100.0, 100.0), {g.MOUSE_BUTTON_LEFT}
    mouse.poll(shift=False)
    fake.cursor = (160.0, 100.0)
    mouse.poll(shift=False)
    assert mouse.turn[1] is two.reg["shape.1.orientation.y"] and mouse.view is two.view
    assert two.reg["shape.1.orientation.y"].base != was
    assert _look(one) == before


def test_the_wheel_zooms_about_the_picture_point_under_the_cursor_on_a_surface(fake, monkeypatch):
    """Output 1's picture pinned onto the window's left half: the wheel zooms about the
    picture point the cursor is over, not about the window point."""
    from hyperspace.surfaces import Slice, Surface
    reg = _registry()
    mouse = app.Mouse("render", reg, ViewState())
    left = Surface(slices=(Slice(dst=((0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0))),))
    mouse.surface = lambda: left
    about = []
    monkeypatch.setattr(app, "_zoom_about", lambda *a, hand: about.append(a[5:7]))
    w, _ = app.glfw.get_window_size("render")
    fake.cursor, fake.buttons = (w / 4, 100.0), set()
    mouse._wheel = 1.0
    mouse.poll(shift=False)
    assert about == [pytest.approx((w / 2, 100.0))]
