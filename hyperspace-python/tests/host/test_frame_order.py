# ruff: noqa: F811 — `fake` is support.app_boundary's fixture, taken as each test's argument
"""The one frame (`app.frame`), over the recording host: its documented order,
the guards that keep it going when a step raises, the deck off air's pass
and the bands handed to the renderer."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from support.analyzer import engine, feed
from support.app_boundary import ORDER, Stub, _boom, _host, fake  # noqa: F401
from support.undo import DT, boot

from hyperspace import app, devices, fractal, geometry, grip, lfo, routing, undo
from hyperspace import world as W
from hyperspace.bands import CEIL
from hyperspace.control import Control
from hyperspace.deck import Deck, MetaController
from hyperspace.params import build_registry
from hyperspace.routing import Binding
from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    mix = r.mix
    meta = MetaController(r.deck, two, mix=mix)
    yield SimpleNamespace(r=r, meta=meta, one=r.deck, two=two, mix=mix, chain=r.chain)
    undo.install(None)


def _pair(tmp_path):
    a = boot(tmp_path / "a")
    return a, Deck.beside(a.deck)


def _pass(*pairs, chain=None, t=100.0):
    """One frame's pass in `app.frame`'s order: the lead's, then each deck
    off air's, each with its apply; `chain`'s lanes fed as the analyzer's."""
    for router, reg in pairs:
        if chain is not None:
            feed(router, chain)
        router.modulate(DT, t)
        reg.apply()





class _Raising:
    @property
    def lanes(self):
        raise RuntimeError("an analyzer mid-swap")


# ---- the documented order

def test_the_frame_runs_in_the_documented_order_and_a_clean_frame_clears_the_toast():
    log: list[str] = []
    h = _host(log)
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is True
    assert log == ORDER
    assert not any(s.startswith("sources.") for s in log)   # fed, never asked
    assert h.renderer.bg_alpha == 0.5                # the output's ground, this frame
    assert h.renderer.dim == 0.4                     # and its master dim
    assert h.reloader.runtime_error == ""            # a clean frame clears the toast


def test_a_frame_with_no_devices_runs_the_same_order_without_their_steps():
    """No registry, or one with nothing listed: the frame runs the same
    order with no device step in it."""
    log: list[str] = []
    h = _host(log)
    h.devices = None
    app.frame(h, now=1.0, dt=1 / 60, fps=60.0)
    without = [s for s in ORDER
               if not s.startswith(("pad.", "router.pad", "router.claimed", "router.felt", "midi.",
                                    "hands.", "bridge.", "table.sinks", "clients."))]
    assert log == without
    log.clear()
    h.devices = devices.DeviceRegistry([])
    app.frame(h, now=1.0, dt=1 / 60, fps=60.0)
    assert log == without
    log.clear()
    h = _host(log, pad_on=False)                     # a pad polled for but not there:
    app.frame(h, now=1.0, dt=1 / 60, fps=60.0)       # its axis lanes go dark (router.pad),
    assert "pad.poll" in log and "router.pad" in log     # no stick writes anything
    assert "router.claimed" not in log and "router.felt" not in log


def test_the_sticks_and_depth_ride_write_camera_bases_between_the_key_rows_and_the_macros():
    """↑/↓ held and the pad's sticks are relative writers on the base
    (`nudge` / `scale`): each runs after the key rows and before the macros'
    base subscribers. Their order among themselves is not part of the order."""
    g = app.glfw
    log: list[str] = []
    h = _host(log, held={g.KEY_UP}, stick=0.5)
    app.frame(h, now=1.0, dt=1 / 60, fps=60.0)
    i = log.index
    assert app.gamepad.W_PLANES == ("XW", "YW", "ZW")
    writers = ["shape.1.depth4.nudge", "shape.1.orientation.x.set", "shape.1.orientation.y.set",
               "shape.1.orientation.z.set", "shape.1.scale.scale",
               *(f"shape.1.rate.{p}.nudge" for p in app.gamepad.W_PLANES)]
    for w in writers:
        assert i("router.keys") < i(w) < i("router.follow_macros"), w
    assert log.count("shape.1.depth4.nudge") == 1     # the triggers rest, so no second ride


def test_a_leads_row_offset_lands_in_the_same_pass_as_its_apply(tmp_path):
    a, b = _pair(tmp_path)
    a.table.set_routes([])               # (the startup loadable patch's own hand rows)
    p = a.reg["shape.1.bright"]
    p.set(p._value_of_norm(0.25))
    was = p.norm
    a.deck.sources.feed("hand", [1.0])
    a.table.add(Binding("hand:0", "shape.1.bright", "push", 0.25))
    _pass((a.router, a.reg), (b.router, b.reg), chain=a.chain)
    assert p.eff_norm == pytest.approx(was + 0.25)   # this frame, not the next


def test_every_output_is_applied_and_keys_poll_from_every_window(fake):
    """The later outputs follow their config entry each frame (`apply`), in
    order, and keys are read from every output window (even while imgui
    types: an output window has no imgui)."""
    log: list[str] = []
    h = _host(log)
    h.outputs = [h.output, Stub("output2", log), Stub("output3", log)]
    app.frame(h, 0.0, 1 / 60, 60.0)
    assert log.index("output.apply") < log.index("output2.apply") < log.index("output3.apply")
    assert log.count("output.apply") == 1
    g = app.glfw
    keys = app.Keys("render", "ctrl", ["out2", "out3"])
    keys.typing = True
    fake.keys.add(("out3", g.KEY_B))
    assert keys.pressed(g.KEY_B)


def test_the_palettes_chord_gives_the_panels_window_the_keyboard(monkeypatch):
    """Pressed in a render window, ⌘K leaves the keyboard there, and the
    palette's field and its Esc are the panel window's."""
    focused: list[str] = []
    monkeypatch.setattr(app.glfw, "focus_window", focused.append)
    h = _host([], pressed=(app.glfw.KEY_K,), super_=True)
    h.keys.ctrl_win = "ctrl"
    app.frame(h, 0.0, 1 / 60, 60.0)
    assert focused == ["ctrl"]
    h = _host([], pressed=(app.glfw.KEY_K,))        # bare K is no chord of the palette's
    h.keys.ctrl_win = "ctrl"
    app.frame(h, 0.0, 1 / 60, 60.0)
    assert focused == ["ctrl"]


def test_a_hot_reload_runs_with_the_render_context_current():
    """`reloader.poll()` runs with the render context current, so
    `on_reload`'s vertex arrays and framebuffers are built in it."""
    log: list[str] = []
    h = _host(log)
    h.render_current = lambda: log.append("render context current")
    app.frame(h, 0.0, 1 / 60, 60.0)
    assert log.index("render context current") < log.index("reloader.poll")


# ---- the guards

@pytest.mark.parametrize(("attr", "prefix", "tail", "absent"), [
    ("router.modulate", "step: RuntimeError: boom",
     ["view.integrate", "shape.reroot", "world.sync", "world.frame", "audio.controls",
      "render.draw", "panel.draw"],
     "reg.apply"),
    ("world.frame", "world: RuntimeError: boom",
     ["view.integrate", "shape.reroot", "world.sync", "audio.controls", "render.draw",
      "panel.draw"], None),
], ids=["modulate", "world"])
def test_a_raising_step_is_recorded_and_the_rest_of_the_frame_and_both_windows_still_run(
        attr, prefix, tail, absent):
    """The pass, the integrator and the world are each guarded on their own,
    so the turn, the field's motion and the media path keep moving through
    one that raised."""
    log: list[str] = []
    h = _host(log)
    owner, name = attr.split(".")
    setattr(getattr(h, owner), name, _boom)
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is False
    assert h.reloader.runtime_error.startswith(prefix)
    if absent:
        assert absent not in log                     # the pass stopped where it raised
    assert log[-len(tail):] == [s for s in tail if s != attr]
    assert log[-2:] == ["render.draw", "panel.draw"]


def test_a_raising_adapter_is_a_note_that_survives_the_frame_and_a_clean_frame_clears_it():
    """A MIDI or hands adapter that raises (hot-reloaded code with a bug)
    is recorded like a raising step, and stays recorded until a clean
    frame, rather than being wiped by the end-of-frame reset while the
    loop silently drops its input."""
    log: list[str] = []
    h = _host(log)
    midi, hands = h.devices.adapter("midi"), h.devices.adapter("hands")
    midi.poll = _boom
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is False
    assert h.reloader.runtime_error.startswith("midi: RuntimeError: boom")
    assert h.devices.get("apc40").status == "error: RuntimeError: boom"   # and on its line
    assert "hands.poll" in log and "reg.apply" in log and "render.draw" in log
    midi.poll = lambda: None
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is True
    assert h.reloader.runtime_error == ""            # …and a clean frame clears it
    assert h.devices.get("apc40").status == "connected"
    hands.poll = _boom
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is False
    assert h.reloader.runtime_error.startswith("hands: RuntimeError: boom")
    assert "bridge.receive" in log and "reg.apply" in log    # the next device still fed
    hands.poll = lambda *a, **k: None
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is True
    # a sink that raises after `reg.apply`: the toast, its
    # line, and the frame still draws
    h.devices.adapter("bridge").send_values = _boom
    log.clear()
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is False
    assert h.reloader.runtime_error.startswith("bridge: RuntimeError: boom")
    assert h.devices.get("bridge").status == "error: RuntimeError: boom"
    assert "view.integrate" in log and "render.draw" in log


# ---- the deck off air

def test_the_off_air_deck_runs_after_the_on_air_deck_and_its_raise_costs_nothing():
    log: list[str] = []
    h = _host(log)
    calls: list[str] = []

    def boom(*_a):
        calls.append("off.modulate")
        raise RuntimeError("deck 2 is broken")

    real = h.router.modulate
    h.router.modulate = lambda *a: (calls.append("on.modulate"), real(*a))
    real_apply = h.reg.apply
    h.reg.apply = lambda: (calls.append("on.apply"), real_apply())
    h.off_air = [SimpleNamespace(
        router=SimpleNamespace(modulate=boom, follow_macros=lambda: calls.append("off.macros")),
        reg=SimpleNamespace(apply=lambda: calls.append("off.apply")),
        view=SimpleNamespace(integrate=lambda dt: calls.append("off.integrate"), nodes={
            SHAPE: SimpleNamespace(reroot=lambda reg, off=None, dt=0.0, eye=None, sid=None:
                                   calls.append("off.reroot"))}))]
    assert app.frame(h, now=1.0, dt=DT, fps=60.0) is False      # said, the frame goes on
    assert calls == ["off.macros", "on.modulate", "on.apply", "off.modulate", "off.integrate",
                     "off.reroot"]
    assert "deck 2 is broken" in h.reloader.runtime_error
    assert "render.draw" in log and "panel.draw" in log


def test_the_frame_runs_the_parked_list_it_is_handed(rig):
    """`Host.off_air` is the meta controller's own list, so it reads the crossing."""
    parked = rig.meta.parked
    assert parked == [rig.two]
    rig.mix.xfade = 1.0
    rig.meta.follow_fader()
    assert parked == [rig.one]


def test_an_off_air_deck_reads_this_frames_meta_values_and_its_own_lfos(tmp_path):
    """A route of the deck off air scaled by a shared meta param the desk
    moved reads the value that landed this frame; and the rests and feeds a
    row reads are its own deck's: two decks with their LFOs apart each land
    what they would alone."""
    a, b = _pair(tmp_path / "meta")
    p = a.reg["output.alpha"]
    p.set(p._value_of_norm(0.5))
    a.chain.out = CEIL * np.ones_like(a.chain.out)
    b.table.add(Binding("lane@analyzer:0", "shape.1.bright", "push", 0.0625, scale="output.alpha"))
    q = b.reg["shape.1.bright"]
    q.set(q._value_of_norm(0.25))
    base = q.norm
    _pass((a.router, a.reg), (b.router, b.reg), chain=a.chain)
    assert q.eff_norm == pytest.approx(base + 0.0625 * float(p.value), rel=1e-6)

    solo = boot(tmp_path / "solo")
    a, b = _pair(tmp_path / "lfo")
    for bank in (solo.lfos, a.lfos, b.lfos):     # a patch's LFO, added as a node is
        bank.set([1])
    for r in (solo, a):
        r.table.add(Binding("lfo:0", "shape.1.bright", "push", 0.5))
        r.reg["lfo.1.depth"].set(1.0)
    b.table.add(Binding("lfo:0", "shape.1.bright", "push", 0.5))
    b.reg["lfo.1.depth"].set(0.0)        # at rest: its route adds nothing
    was = b.reg["shape.1.bright"].value
    moved = set()
    for k in range(40):
        t = 100.0 + k * DT
        solo.router.modulate(DT, t)
        solo.reg.apply()
        _pass((a.router, a.reg), (b.router, b.reg), chain=a.chain, t=t)
        assert a.reg["shape.1.bright"].value == pytest.approx(solo.reg["shape.1.bright"].value)
        assert b.reg["shape.1.bright"].value == pytest.approx(was)
        moved.add(round(a.reg["shape.1.bright"].value, 4))
    assert len(moved) > 3


def test_an_off_air_macro_never_writes_a_meta_base(tmp_path):
    """`follow_macros` runs off air, and a meta controller base is the
    lead's. Its own params still follow."""
    a, b = _pair(tmp_path)
    p, own = a.reg["output.alpha"], b.reg["shape.1.bright"]
    was, own_was = p.base, own.base
    b.table.macros = {"macro.1": routing.Macro("m", [routing.Sub(base="output.alpha"),
                                                     routing.Sub(base="shape.1.bright")])}
    b.reg["macro.1"].set(0.5)
    assert b.router.follow_macros(force=True) == ["shape.1.bright"]
    assert p.base == was and own.base != own_was


def test_no_deck_takes_a_row_on_a_meta_param(tmp_path):
    """No deck's door takes a row onto a shared meta param, so one
    loadable patch cannot reach through the room to the other. A hot reload can leave one
    in the live table until the next load: it stays dormant off air,
    and on the lead too since the param's flag says so."""
    a, b = _pair(tmp_path)
    for t in (a.table, b.table):
        with pytest.raises(ValueError, match="output.alpha is the meta controller's"):
            t.add(Binding("hand:0", "output.alpha", "push", 0.25))
        assert not t.routes_to("output.alpha")
    a.table.set_routes([])               # (the startup loadable patch's own hand rows)
    p = a.reg["output.alpha"]
    p.set(p._value_of_norm(0.25))
    was = p.norm
    a.deck.sources.feed("hand", [1.0])
    for t in (a.table, b.table):
        t.bindings.append(Binding("hand:0", "output.alpha", "push", 0.25))
    _pass((a.router, a.reg), (b.router, b.reg), chain=a.chain)
    assert p.eff_norm == pytest.approx(was) and not p.modulated


# ---- the bands handed to the renderer

def test_the_renderer_gets_this_frames_lanes_after_the_step_and_before_the_draw():
    log: list[str] = []
    h = _host(log)

    class Chain:                              # the lanes the step just made, read once
        @property
        def lanes(self):
            log.append("lanes")
            return np.array([CEIL, 0.0])
    h.audio.controls__returns = SimpleNamespace(live=True, chain=Chain())
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is True
    i = log.index
    assert i("audio.step") < i("view.integrate") < i("audio.controls") < i("lanes") < i("render.draw")
    assert log.count("lanes") == 1 and h.renderer.bands == (1.0, 0.0)


def _controlling(lst):
    """An engine whose desk controls `lst`."""
    return SimpleNamespace(controls=lambda: lst)


def test_the_bands_never_raise_whatever_the_audio_is():
    lanes = np.array([0.0, CEIL / 2, CEIL])
    live = lambda chain: _controlling(SimpleNamespace(live=True, chain=chain))
    assert app._bands(live(SimpleNamespace(lanes=lanes))) == (0.0, 0.5, 1.0)
    eng, lst = engine(live=True)
    assert app._bands(eng) == tuple(float(v) / CEIL for v in lst.chain.lanes)
    eng, _ = engine()
    for audio in (None, object(), eng, _controlling(None), SimpleNamespace(controls=_boom),
                  _controlling(SimpleNamespace(live=False, chain=SimpleNamespace(lanes=lanes))),
                  _controlling(SimpleNamespace(live=True)), live(None),
                  live(SimpleNamespace(lanes=None)), live(_Raising()),
                  live(SimpleNamespace(lanes=3)), live(SimpleNamespace(lanes=["loud"]))):
        assert app._bands(audio) == (), audio


def test_a_raising_step_still_hands_over_the_bands_and_draws():
    log: list[str] = []
    h = _host(log)
    h.audio.controls__returns = SimpleNamespace(live=True,
                                                chain=SimpleNamespace(lanes=np.array([CEIL])))
    h.router.modulate = _boom                 # where the LFOs step
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is False
    assert h.renderer.bands == (1.0,) and log[-2:] == ["render.draw", "panel.draw"]
    h.audio.controls__returns = SimpleNamespace(live=True, chain=_Raising())   # mid-swap: no bands
    app.frame(h, now=1.0, dt=1 / 60, fps=60.0)
    assert h.renderer.bands == () and "render.draw" in log


# ---- the crossing and the re-root

def _fractal_host(log, shape_name, zoom):
    """The recording host over a real view, world and grip: the calls the
    frame makes on them are logged, and `world.frame` notes what the shape
    was when it was handed the step."""
    h = _host(log)
    view = ViewState(nodes={SHAPE: ShapeState.at(form=geometry.shape_index(shape_name), zoom=zoom)})
    world = W.World.default()
    world.sync({"shape.1": W.Pose()})
    world.box = (2.9, 1.65, 1.0)
    audio, _ = engine()
    reg = build_registry(view, Control(audio), audio)
    reg.grip = grip.GripState(on=True)
    real_apply = reg.apply
    reg.apply = lambda: (log.append("reg.apply"), real_apply())
    h.view, h.world, h.reg = view, world, reg
    h.router.lane = lambda address: ("hand", 0)      # no lane is live: every clutch open
    h.router.feeds, h.router.names = {}, None
    h.seen = []
    shape = shape_of(view)
    for obj, name in ((view, "integrate"), (shape, "reroot"), (world, "sync")):
        real = getattr(obj, name)
        prefix = "view" if obj is view else "shape" if obj is shape else "world"

        def logged(*a, _real=real, _name=f"{prefix}.{name}", **k):
            log.append(_name)
            return _real(*a, **k)
        object.__setattr__(obj, name, logged)
    real_frame = world.frame

    def frame(dt, palms=None):
        shape = world.objects["shape.1"]
        log.append("world.frame")
        h.seen.append({"home_identity": shape.home.is_identity(), "bounded": shape.bounded,
                       "joint": "shape.1" in world.joints, "boxed": world.bodies["shape.1"].boxed})
        real_frame(dt, palms)
    world.frame = frame
    return h


def test_the_crossing_and_re_root_happen_only_inside_a_self_similar_shape_then_the_world_steps():
    log: list[str] = []
    h = _fractal_host(log, "Sierpinski tetrahedron", 3.0)
    ok = app.frame(h, now=1.0, dt=1 / 60, fps=60.0)
    assert ok, h.reloader.runtime_error
    # inside: the frame crossed, the view re-rooted after the integrator, the
    # world stepped last with the space's identity home and the on-air grip
    assert shape_of(h.view).dive.inside and not h.world.objects["shape.1"].bounded
    assert log.index("view.integrate") < log.index("shape.reroot") < log.index("world.frame")
    assert log.index("shape.reroot") < log.index("world.sync") < log.index("world.frame")
    assert h.seen == [{"home_identity": True, "bounded": False, "joint": True, "boxed": False}]

    # outside: nothing crossed and the dive stays put; the shape is an
    # object whose home is the shape node's pose as it landed this frame
    log.clear()
    h = _fractal_host(log, "Sierpinski tetrahedron", 1.0)
    shape_of(h.view).pan = [0.25, -0.5]
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is True
    assert not shape_of(h.view).dive.inside and shape_of(h.view).dive.path == []
    shape = h.world.objects["shape.1"]
    assert shape.bounded and shape.offset.is_identity()
    assert log.index("view.integrate") < log.index("world.sync") < log.index("world.frame")
    assert h.seen[0]["bounded"] and h.seen[0]["boxed"]
    home = ShapeState.at(zoom=1.0, pan=[0.25, -0.5]).pose
    assert shape.home.scale == home.scale and np.allclose(shape.home.position, home.position)

    # a shape that is not a self-similar one resets the dive
    log.clear()
    h = _fractal_host(log, "Sierpinski tetrahedron", 3.0)
    app.frame(h, now=1.0, dt=1 / 60, fps=60.0)
    assert shape_of(h.view).dive.inside
    shape_of(h.view).form = 3
    assert fractal.spec_of(3) is None
    log.clear()
    h.seen.clear()
    assert app.frame(h, now=2.0, dt=1 / 60, fps=60.0) is True
    assert not shape_of(h.view).dive.inside and h.world.objects["shape.1"].bounded
    assert "world.sync" in log and h.seen[0]["bounded"]
