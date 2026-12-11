"""Opening the outputs, the hidden root, what a window presents, and pacing the loop."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.app_boundary import (
    _Ctx,
    _HintGlfw,
    _host,
    _Pres,
    _Renderer,
    _rig_root,
    _rig_slots,
    _SwapGlfw,
    _TwinGlfw,
)

from host._6 import (
    LAPTOP_,
    TV_LEFT,
    TV_RIGHT,
    _cfg,
    _launch,
    _open_twins,
    _OutGlfw,
    _screens_cfg,
)
from hyperspace import app, config, displays, pacing
from hyperspace.displays import CONTROL, row
from hyperspace.outputs import Slot
from hyperspace.pacing import Floor, Pacer


def test_one_window_per_listed_output_cascaded_off_output_1(monkeypatch, tmp_path, capsys):
    from hyperspace import config

    g = _OutGlfw()
    monkeypatch.setattr(app, "glfw", g)
    cfg = _screens_cfg({"name": "glass", "monitor": 0}, {"name": "projector", "monitor": 1},
                       {"monitor": -1, "picture": False, "dim": 0.5}, monitor=0)
    slots, ctrl = app._windows(True, cfg, tmp_path, "root")
    assert [s.n for s in slots] == [1, 2, 3] and all(s.opened for s in slots)
    out1, proj, third = slots
    assert (out1.win, ctrl, proj.win, third.win) == ("win1", "win2", "win3", "win4")
    assert out1.label == "output 1 (glass)" and third.label == "output 3"
    assert g.titles[proj.win] == "Hyperspace — projector" and g.titles["win4"] == (
        "Hyperspace — output 3")
    assert g.titles["win1"] == "Hyperspace"                         # as before
    assert g.shares == {"win1": "root", "win2": "root", "win3": "root", "win4": "root"}
    first, later = g.created[0], g.created[2:]
    assert first["SAMPLES"] == 0 and first["TRANSPARENT_FRAMEBUFFER"] is True   # overlay asked
    for hints in later:
        assert hints["SAMPLES"] == 0 and hints["TRANSPARENT_FRAMEBUFFER"] is False
        assert hints["AUTO_ICONIFY"] is False
    assert g.pos[proj.win] == (1728 + 16, 16)                       # the projector's default spot
    assert g.pos[third.win] == (16 + app.CASCADE, 54 + app.CASCADE)    # off output 1's spot
    # the launch switches ride on the slot: what draws each output's View
    assert third.switches == app.Switches(picture=False, dim=0.5) and proj.switches == app.Switches()
    assert "notes" not in cfg
    # no list: one slot (default switches, no name) and the control window, as before
    g = _OutGlfw()
    monkeypatch.setattr(app, "glfw", g)
    slots, ctrl = app._windows(False, {"output": dict(config.DEFAULTS["output"])}, tmp_path)
    assert len(slots) == 1 and slots[0].win == "win1" and ctrl == "win2" and len(g.created) == 2
    assert slots[0].switches == app.Switches() and slots[0].label == "output 1"


def test_a_later_output_whose_screen_is_absent_or_ambiguous_is_not_opened(
        monkeypatch, tmp_path, capsys):
    # a name no screen has, or a number past the ones of its name
    cfg = {"output": {**config.DEFAULTS["output"], "monitor": "MStar #1",
                      "screens": [{**config.SCREEN, "monitor": "MStar #1"},
                                  {**config.SCREEN, "name": "wall", "monitor": "MStar #2"},
                                  {**config.SCREEN, "monitor": "TV"},
                                  {**config.SCREEN, "monitor": "MStar", "window": False,
                                   "syphon": "x"}]}}
    _, (slots, _) = _open_twins(monkeypatch, cfg, tmp_path, LAPTOP_, TV_LEFT)
    assert slots[0].opened and slots[0].monitor == 1
    assert not slots[1].opened and slots[1].missing == 'screen "MStar #2" is not connected'
    assert not slots[2].opened and slots[2].missing == 'screen "TV" is not connected'
    assert slots[3].publish_only and not slots[3].missing          # looks for no screen
    first, wall, tv = cfg["notes"]              # each said once, output 1's too
    assert first.startswith("config: [output] monitor = 'MStar #1' asks for number 1")
    assert "only one is connected" in first
    assert wall == ("config: output 2 (wall): monitor = 'MStar #2' asks for number 2 of 'MStar', "
                    "and 1 connected (connected: Built-in, MStar) — not opened")
    assert tv == ("config: output 3: monitor = 'TV' matches no screen "
                  "(connected: Built-in, MStar) — not opened")
    assert wall in capsys.readouterr().err
    # a bare name on two screens opens, and says which
    cfg = {"output": {**config.DEFAULTS["output"],
                      "screens": [{**config.SCREEN},
                                  {**config.SCREEN, "monitor": "MStar"}]}}
    _, (slots, _) = _open_twins(monkeypatch, cfg, tmp_path, LAPTOP_, TV_RIGHT, TV_LEFT)
    assert slots[1].opened and slots[1].monitor == 2
    assert any("is 2 screens (MStar #1, MStar #2)" in n for n in cfg["notes"])

    # an index no screen has: output 1 still opens (−1), a later output is not, and keeps its number
    g = _OutGlfw()
    monkeypatch.setattr(app, "glfw", g)
    cfg = _screens_cfg({"monitor": 5}, {"name": "projector", "monitor": 2}, {"monitor": 1},
                       monitor=5)
    slots, _ = app._windows(False, cfg, tmp_path)
    one, two, three = slots
    assert one.opened and one.monitor == -1 and g.pos[one.win] == (16, 54)
    assert not two.opened and two.missing == "screen 2 is not connected"
    assert three.opened and three.n == 3 and len(g.created) == 3     # out 1, controls, out 3
    notes = cfg["notes"]
    assert "monitor = 5, but 2 screens are connected" in notes[0]
    assert notes[1] == ("config: output 2 (projector): monitor = 2, but 2 screens are "
                        "connected (0–1) — not opened")
    assert notes[1] in capsys.readouterr().err
    # monitor = −1 on a later output: a plain window where it was last
    placement = app.placement
    placement.save(tmp_path, None, [(100, 100, 800, 500), (900, 200, 640, 400)],
                   placement.screens(g))
    g = _OutGlfw()
    monkeypatch.setattr(app, "glfw", g)
    slots, _ = app._windows(False, _screens_cfg({}, {"monitor": -1}), tmp_path)
    assert g.pos[slots[1].win] == (900, 200) and g.size[slots[1].win] == (640, 400)
    # a window the system will not create: not opened, said, the launch goes on
    g = _OutGlfw()
    real = g.create_window
    g.create_window = lambda w, h, title, mon, share: (
        None if "two" in title else real(w, h, title, mon, share))
    monkeypatch.setattr(app, "glfw", g)
    cfg = _screens_cfg({}, {"name": "two"})
    slots, _ = app._windows(False, cfg, tmp_path)
    assert not slots[1].opened and "could not be created" in cfg["notes"][-1]


def test_a_later_output_that_cannot_build_is_closed_and_said(monkeypatch):
    log: list[str] = []
    monkeypatch.setattr(app, "glfw", _SwapGlfw(log))
    slots = _rig_slots("glass", "projector", "third")
    slots.append(app.Slot(4, missing="screen 4 is not connected"))
    made = iter([object(), object(), RuntimeError("no context")])

    def make():
        m = next(made)
        if isinstance(m, Exception):
            raise m
        return m

    destroyed: list = []
    app.glfw.destroy_window = destroyed.append
    notes: list[str] = []
    app._open_presenters(slots, "root", make, notes)
    assert log == ["current w1", "interval 0", "current w2", "interval 0", "current w3",
                   "interval 0", "current root", "current root"]
    assert isinstance(slots[0].presenter, app.Presenter)
    assert isinstance(slots[1].presenter, app.Presenter) and slots[2].presenter is None
    # one that will not build is closed and counts as not opened:
    # never drawn, it would show garbage and the watch would count it as live
    assert destroyed == ["w3"] and not slots[2].opened
    assert slots[2].missing == "its GL context would not open (presenter: RuntimeError: no context)"
    assert notes == [f"output: output 3 (third): {slots[2].missing} — not opened"]


def test_output_1s_presenter_failing_stops_the_launch(monkeypatch):
    log: list[str] = []
    monkeypatch.setattr(app, "glfw", _SwapGlfw(log))

    def make():
        raise RuntimeError("no context")

    with pytest.raises(RuntimeError, match="no context"):
        app._open_presenters(_rig_slots("glass"), "root", make)
    assert log[-1] == "current root"


def test_an_output_whose_display_is_away_says_so_on_its_block(monkeypatch):
    _, slots, *_ = _launch(monkeypatch, {"Built-in": row("output.1"), "Glass": row("output.2")})
    assert not slots[1].opened and slots[1].missing == "its display is not connected (Glass)"
    assert slots[2].missing == ""


def test_a_display_that_will_not_build_hands_its_output_on(monkeypatch):
    # a first display that won't build: the next takes over, flips and all, and the first's
    # window is destroyed
    log: list[str] = []
    monkeypatch.setattr(app, "glfw", _SwapGlfw(log))
    destroyed: list = []
    app.glfw.destroy_window = destroyed.append
    one = Slot(1, win="w1")
    two = Slot(2, win="w2", display="A")
    b, c = app.Also("B", 3, True, win="w3", flip_x=True), app.Also("C", 4, win="w4")
    two.also = [b, c]
    made = iter([object(), RuntimeError("no context"), object(), object()])

    def make():
        m = next(made)
        if isinstance(m, Exception):
            raise m
        return m

    notes: list[str] = []
    app._open_presenters([one, two], "root", make, notes)
    assert destroyed == ["w2"]
    assert two.win == "w3" and two.display == "B" and two.monitor == 3 and two.fullscreen is True
    assert two.switches.flip_x is True and isinstance(two.presenter, app.Presenter)
    assert two.missing == "" and two.also == [c] and c.presenter is not None
    assert app._slot_windows([one, two]) == ["w1", "w3", "w4"]

    # a further display that won't build is destroyed and said
    log = []
    monkeypatch.setattr(app, "glfw", _SwapGlfw(log))
    destroyed = []
    app.glfw.destroy_window = destroyed.append
    two = Slot(2, win="w2", display="A")
    two.also = [app.Also("B", 3, win="w3")]
    made = iter([object(), RuntimeError("no context")])
    notes = []
    app._open_presenters([two], "root", make, notes)
    assert destroyed == ["w3"] and two.also == [] and two.opened and "on B" in notes[0]

    # a further window that won't open goes and the first stands
    fake = _TwinGlfw({"TV|a": (0, 0, 1920, 1080), "TV|b": (1920, 0, 1920, 1080)})
    real = fake.create_window
    fake.create_window = lambda w, h, t, m, s: None if "TV #2" in t else real(w, h, t, m, s)
    _, slots, _, cfg, _ = _launch(monkeypatch, {"TV #1": row("output.2"), "TV #2": row("output.2")},
                                  fake=fake)
    assert slots[1].opened and slots[1].also == []
    assert any("could not be created" in n for n in cfg["notes"])


def test_a_render_on_two_displays_opens_a_window_on_each_with_its_flips(monkeypatch):
    fake = _TwinGlfw({"Built-in": (0, 38, 1728, 1041), "TV|b": (3648, 0, 1920, 1080),
                      "TV|a": (1728, 0, 1920, 1080)})
    fake.titles = {}
    rows = {"Built-in": row(CONTROL), "TV #1": row("output.1", flip_x=True),
            "TV #2": row("output.1", flip_y=True, fullscreen=True)}
    g, slots, ctrl, cfg, want = _launch(monkeypatch, rows, fake=fake)
    one = slots[0]
    assert one.display == "TV #1" and g.pos[one.win] == (1728 + 16, 16)
    assert (one.switches.flip_x, one.switches.flip_y) == (True, False), "its first display's"
    (also,) = one.also
    assert also.display == "TV #2" and g.pos[also.win] == (3648 + 16, 16)
    assert (also.flip_x, also.flip_y) == (False, True)
    assert app._also_output(also).fullscreen is True and also.monitor == 1
    assert app._slot_windows(slots)[:2] == [one.win, also.win]
    assert displays.opened_of(slots, want.control) == {
        "TV": "output.1", "TV #2": "output.1", "Built-in": CONTROL}
    assert g.pos[ctrl][0] < 1728
    assert not cfg.get("notes")


def test_the_root_window_is_hidden_and_shares_with_every_other(monkeypatch):
    g = _HintGlfw()
    g.VISIBLE = "VISIBLE"
    monkeypatch.setattr(app, "glfw", g)
    assert app._root_window() == "win1"
    assert g.created[0]["VISIBLE"] is False and g.created[0]["SAMPLES"] == 0
    assert g.created[0]["TRANSPARENT_FRAMEBUFFER"] is False
    assert g.hints["VISIBLE"] is True
    # every window of a launch is created in the root's share group
    o = _OutGlfw()
    monkeypatch.setattr(app, "glfw", o)
    cfg = _screens_cfg({}, {"monitor": -1})
    app._windows(False, cfg, None, "root")
    assert o.shares and set(o.shares.values()) == {"root"}


def test_output_1_with_no_display_still_draws_and_the_control_window_opens(monkeypatch):
    from hyperspace.params import Registry

    cfg = _cfg(monitor=1, fullscreen=True)
    g, slots, ctrl, cfg, _ = _launch(monkeypatch, {"Built-in": row(CONTROL)}, cfg)
    assert slots[0].win is None and ctrl and set(g.size) == {ctrl}
    assert g.pos[ctrl][0] < 1728
    assert cfg["output"]["monitor"] == -1 and cfg["output"]["fullscreen"] is False, "the rows say"
    out = app._make_output(slots[0].win, Registry(), cfg)
    out.apply()                     # no window: nothing to do, nothing raised
    assert out.windowed_rect() is None
    # a publisher with no display keeps publishing; an empty slot is not drawn
    cfg = _cfg(screens=[{**config.SCREEN}, {**config.SCREEN, "name": "td", "syphon": "RIG"}])
    _, slots, *_ = _launch(monkeypatch, {"Built-in": row("output.1")}, cfg)
    assert slots[1].publish_only and slots[1].drawn and slots[1].syphon == "RIG"
    assert not slots[2].drawn and not slots[2].publish_only and slots[2].missing == ""


def test_one_output_draws_what_renderer_draw_would():
    log: list[str] = []
    g = _SwapGlfw(log, {"w1": (800, 500)})
    app_glfw, app.glfw = app.glfw, g
    try:
        r = _Renderer(log)
        r.bg_alpha = 0.4
        shown: list = []
        slots = _rig_slots("x", presenter=lambda sl: _Pres(log, sl.name, handed=shown))
        root = _rig_root(log, slots, g)
        app._draw_render(r, _Ctx(log), object(), slots, root,
                         flush=lambda: log.append("flush"))
    finally:
        app.glfw = app_glfw
    (v,) = r.calls[0]
    assert v.switches == app.Switches() and v.size == (800, 500) and v.bg_alpha == 0.4
    assert v.viewport == (0, 0, 800, 500) and v.presenter is None
    # on the frame target, at the window's framebuffer, and shown 1:1 on the window
    assert v.target is root.frame.fbo and root.frame.asked == [(800, 500)]
    assert log == ["current root", "bind frame", "draw 1", "flush", "current w1", "present x",
                   "swap w1", "current root"]
    ((ho, size),) = shown
    assert ho.frame == root.frame.tex and ho.frame_size == size == (800, 500)
    assert ho.rect == (0, 0, 800, 500) and ho.bg_alpha == 0.4
    assert ho.mix is None and ho.factor == 1.0 and ho.flip == (False, False)
    # the frame is the whole picture: a presenter is handed no hands to lay on it
    assert not {"hands", "guide", "alpha", "guide_alpha", "blend"} & set(vars(ho))
    # the frame's MSAA: an offscreen target says 0 samples, so the view must say 4
    assert v.samples == app.FRAME_SAMPLES == 4


def test_the_root_draws_and_flushes_before_any_window_presents_output_1_last():
    log: list[str] = []
    g = _SwapGlfw(log, {"w1": (640, 400), "w2": (1920, 1080), "w3": (0, 0)})
    app_glfw, app.glfw = app.glfw, g
    try:
        slots = _rig_slots("glass", "projector", "min",
                           presenter=lambda sl: _Pres(log, sl.name))
        r = _Renderer(log)
        app._draw_render(r, _Ctx(log), object(), slots, _rig_root(log, slots, g),
                         flush=lambda: log.append("flush"))
    finally:
        app.glfw = app_glfw
    assert log == ["current root", "bind frame", "draw 3", "flush",
                   "current w2", "present projector", "swap w2",
                   # w3 has no framebuffer: nothing drawn, nothing swapped
                   "current w1", "present glass", "swap w1", "current root"]
    views = r.calls[0]
    assert [v.size for v in views] == [(640, 400), (1920, 1080), (0, 0)]
    assert views[1].presenter is slots[1].presenter and views[1].target is None
    assert slots[1].size == (1920, 1080)


def test_a_raising_present_leaves_that_window_on_its_last_frame():
    log: list[str] = []
    warned: list = []
    watch = SimpleNamespace(output_failed=lambda label, e: warned.append((label, str(e))),
                            stranded=lambda glo: warned.append(glo))
    g = _SwapGlfw(log)
    app_glfw, app.glfw = app.glfw, g
    try:
        slots = _rig_slots("glass", "projector", "third",
                           presenter=lambda sl: _Pres(log, sl.name, boom=sl.n == 2))
        root = _rig_root(log, slots, g)
        app._draw_render(_Renderer(log), _Ctx(log), object(), slots, root, watch,
                         flush=lambda: log.append("flush"))
        assert slots[1].error == "present: RuntimeError: lost the context"
        assert slots[2].error == ""
        assert warned == [("output 2 (projector)", "lost the context")]
        assert log[-7:] == ["current w3", "present third", "swap w3",
                            "current w1", "present glass", "swap w1", "current root"]
        # recovers: the next good present clears the error
        slots[1].presenter.boom = False
        log.clear()
        app._draw_render(_Renderer(log), _Ctx(log), object(), slots, root, watch,
                         flush=lambda: None)
        assert slots[1].error == ""
        # output 1's view caught a draw's error: the others still get their picture,
        # its half-drawn target is neither shown nor swapped, then it raises
        log.clear()
        root.pacer.end_frame()
        boom = RuntimeError("scene")
        with pytest.raises(RuntimeError, match="scene"):
            app._draw_render(_Renderer(log, raise_first=boom), _Ctx(log), object(), slots,
                             root, watch, flush=lambda: None)
        assert "present projector" in log and "present third" in log
        assert "present glass" not in log and "swap w1" not in log
        assert log[-1] == "current root" and not root.pacer._swapped
        assert slots[0].error == "SCENE: boom"
        # …and the next good frame clears it and shows
        app._draw_render(_Renderer(log), _Ctx(log), object(), slots, root, watch,
                         flush=lambda: None)
        assert slots[0].error == "" and root.pacer._swapped
        root.pacer.end_frame()
        # the whole draw raised: no window is swapped, each holds its last frame (a
        # swap would bring up an old back buffer), and the timer paces the loop
        log.clear()
        root.pacer.end_frame()
        r = _Renderer(log)
        r.draw_outputs = lambda *a, **k: (_ for _ in ()).throw(boom)
        with pytest.raises(RuntimeError, match="scene"):
            app._draw_render(r, _Ctx(log), object(), slots, root, watch, flush=lambda: None)
        assert not [e for e in log if e.startswith(("swap", "present"))]
        assert log[-1] == "current root" and not root.pacer._swapped
        # a stranded framebuffer is still the alarm…
        ctx = _Ctx(log)
        ctx.fbo = SimpleNamespace(glo=7)
        app._draw_render(_Renderer(log), ctx, object(), slots, root, watch, flush=lambda: None)
        assert 7 in warned
        # …and the frame target left bound by the last frame is not one (it is
        # bound at every frame's end now, not the window's framebuffer: glo 5, not 0)
        warned.clear()
        ctx = _Ctx(log)
        ctx.fbo = root.frame.fbo
        app._draw_render(_Renderer(log), ctx, object(), slots, root, watch, flush=lambda: None)
        assert warned == []
    finally:
        app.glfw = app_glfw

    # output 1's present raising reaches the red banner: the others still get their picture,
    # then it raises, and nothing marks the pacer as swapped
    from hyperspace.watchdog import RenderWatch

    log = []
    g = _SwapGlfw(log)
    app_glfw, app.glfw = app.glfw, g
    try:
        slots = _rig_slots("glass", "projector",
                           presenter=lambda sl: _Pres(log, sl.name, boom=sl.n == 1))
        root = _rig_root(log, slots, g)
        warned = []
        watch = SimpleNamespace(output_failed=lambda *a: warned.append(a))
        with pytest.raises(RuntimeError, match="lost the context"):
            app._draw_render(_Renderer(log), _Ctx(log), object(), slots, root, watch,
                             flush=lambda: None)
    finally:
        app.glfw = app_glfw
    assert "swap w2" in log and "swap w1" not in log       # the other went first, and got its frame
    assert slots[0].error == "present: RuntimeError: lost the context"
    assert warned == [] and not root.pacer._swapped
    # …and through `frame`'s own path, the banner up and no frame counted
    log2: list[str] = []
    h = _host(log2)
    seen = RenderWatch(SimpleNamespace(), info=dict)
    seen.warn = lambda *a, **k: None
    seen._once = lambda *a, **k: False
    h.render_watch = seen

    def draw(dt):
        raise RuntimeError("lost the context")

    h.draw_render = draw
    app.frame(h, 0.0, 1 / 60, 60.0)
    assert seen.frames == 0 and "render window stopped" in seen.error


def test_a_later_output_whose_view_failed_holds_its_last_frame():
    log: list[str] = []
    g = _SwapGlfw(log)
    app_glfw, app.glfw = app.glfw, g
    boom = RuntimeError("its pipeline")

    class Failing(_Renderer):
        def __init__(self, log, keep_handoff):
            super().__init__(log)
            self.keep_handoff = keep_handoff

        def draw_outputs(self, s, w, h, dpr, views, t_now=None):
            super().draw_outputs(s, w, h, dpr, views, t_now)
            views[1].error, views[1].exc = "output: RuntimeError: its pipeline", boom
            if not self.keep_handoff:
                views[1].handoff = None

    try:
        slots = _rig_slots("glass", "projector", "third", presenter=lambda sl: _Pres(log, sl.name))
        root = _rig_root(log, slots, g)
        slots[1].error = "stale"
        for keep in (False, True):
            log.clear()
            app._draw_render(Failing(log, keep), _Ctx(log), object(), slots, root,
                             flush=lambda: None)
            assert slots[1].error == "output: RuntimeError: its pipeline"
            assert "present projector" not in log and "swap w2" not in log
            assert "swap w3" in log and "swap w1" in log and root.pacer._swapped
            root.pacer.end_frame()
        log.clear()
        app._draw_render(_Renderer(log), _Ctx(log), object(), slots, root, flush=lambda: None)
        assert slots[1].error == "" and "swap w2" in log
    finally:
        app.glfw = app_glfw


def test_a_further_display_undoes_output_1s_flips_and_applies_its_own():
    from hyperspace.outputs import Handoff, Switches

    first = Slot(1, switches=Switches(flip_x=True))
    also = app.Also("TV #2", flip_x=False, flip_y=True, size=(1920, 1080))
    ho = app._also_handoff(first, None, also, first, "frame", (1280, 720))
    assert ho.flip == (True, True), "what's in the frame, undone, and its own"
    assert ho.rect == (0, 0, 1920, 1080) and ho.frame == "frame"
    other = Slot(2, switches=Switches(flip_y=True))

    view = SimpleNamespace(handoff=Handoff("t", (1280, 720), (0, 0, 800, 450), flip=(False, True),
                                           factor=0.5))
    also2 = app.Also("A", flip_x=True, size=(1000, 1000))
    got = app._also_handoff(other, view, also2, first, "frame", (1280, 720))
    assert got.flip == (True, False) and got.factor == 0.5 and got.mix_flip == (True, True)
    assert got.mix_viewport is None, "no fade on"
    assert got.rect == (0, 219, 1000, 562)
    assert app._also_handoff(other, SimpleNamespace(handoff=None), also2, first, "f", (1, 1)) is None


# ---------------------------------------------------------------- pacing the loop


class _Clock:
    """A clock a sleep moves; a spin moves it a little, so a spin ends."""

    def __init__(self):
        self.t = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        self.t += 1e-5
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


class _Glfw:
    def __init__(self, hz=(120, 60)):
        self.log: list[str] = []
        self.hz = hz

    def make_context_current(self, win):
        self.log.append(f"current {win}")

    def swap_interval(self, n):
        self.log.append(f"interval {n}")

    def get_monitors(self):
        return list(self.hz)

    def get_video_mode(self, mon):
        return SimpleNamespace(refresh_rate=mon)


def _pacer(hz=(120, 60)):
    clock, g = _Clock(), _Glfw(hz)
    return Pacer(g, clock, clock.sleep), g, clock


def _rate(pacer, clock, frames=2000, swap_s=0.0, swapped=True) -> float:
    """fps of a loop whose swap takes `swap_s`."""
    t0 = clock.t
    for _ in range(frames):
        clock.t += swap_s
        if swapped:
            pacer.swapped()
        pacer.end_frame()
    return frames / (clock.t - t0)


def test_the_first_live_window_paces_and_the_handover_touches_only_listed_windows():
    pacer, g, _ = _pacer()
    assert pacer.choose(["a", "b"], "root") is True
    assert g.log == ["current a", "interval 1", "current root"] and pacer.owner == "a"
    g.log.clear()
    assert pacer.choose(["a", "b"], "root") is False     # no change: no GL touched
    assert g.log == []
    assert pacer.choose(["b", "a"], "root") is True
    assert g.log == ["current a", "interval 0", "current b", "interval 1", "current root"]
    # a destroyed window can't be made current: the pacer hands over after closing
    pacer, g, _ = _pacer()
    pacer.choose(["a", "b"], "root")
    g.log.clear()
    pacer.choose(["b"], "root")
    assert g.log == ["current b", "interval 1", "current root"] and pacer.owner == "b"
    g.log.clear()
    pacer.choose([], "root")
    assert g.log == ["current root"] and pacer.owner is None


def test_a_handover_resets_the_floor_and_the_rate_follows():
    pacer, _, clock = _pacer()
    pacer.choose(["a"], "root")
    assert 235.0 < _rate(pacer, clock) < 245.0
    pacer.choose([], "root")
    assert 59.5 < _rate(pacer, clock) < 60.5
    pacer.choose(["c"], "root")
    assert 235.0 < _rate(pacer, clock) < 245.0


def test_a_swap_that_does_not_wait_is_held_to_240_hz_believing_no_refresh():
    pacer, _, clock = _pacer()
    pacer.choose(["w1"], "root")
    assert 235.0 < _rate(pacer, clock) < 245.0
    # a 120 fps loop on displays saying 60, 0 or nothing stays at 120, and they aren't asked
    for hz in ((60,), (0,), (60, 60)):
        pacer, g, clock = _pacer(hz)
        g.get_video_mode = None
        pacer.choose(["on-the-tv"], "root")
        assert 119.0 < _rate(pacer, clock, swap_s=1 / 120) < 120.5
    # a window system that will not say caps nothing real
    pacer, g, clock = _pacer()

    def gone():
        raise RuntimeError("no monitor")

    g.get_monitors = gone
    pacer.choose(["w1"], "root")
    assert 235.0 < _rate(pacer, clock) < 245.0


def test_a_healthy_loop_never_waits():
    for hz in ((120, 60), (60,), (60, 60), (0,)):
        pacer, _, clock = _pacer(hz)
        pacer.choose(["w1"], "root")
        for k in range(4000):
            clock.t += (0.001, 0.001, 0.001, 0.030)[k % 4]     # 13 ms on average, bursts of 3
            pacer.swapped()
            pacer.end_frame()
        assert clock.slept == [], hz
    # a burst up to `BURST`, at once, the same
    pacer, _, clock = _pacer()
    pacer.choose(["w1"], "root")
    clock.t += 1.0
    for _ in range(pacing.BURST - 1):
        clock.t += 0.0005
        pacer.swapped()
        pacer.end_frame()
    assert clock.slept == []
    # a stall is not paid back as a burst: it earned `BURST` frames, no more
    clock = _Clock()
    floor = Floor(100.0, clock, clock.sleep)
    floor.wait()
    clock.t += 5.0
    for _ in range(pacing.BURST):
        floor.wait()
    t0 = clock.t
    floor.wait()
    assert 0.008 < clock.t - t0 < 0.012


@pytest.mark.parametrize(("hz", "windows", "swapped", "drop"), [
    pytest.param((120, 60), [], True, False, id="no-live-window"),
    pytest.param((), ["w1"], True, False, id="no-display-connected-with-windows-alive"),
    pytest.param((120, 60), ["w1"], False, False, id="a-frame-that-swapped-nothing"),
    pytest.param((120, 60), ["w1"], True, True, id="displays-going-away-mid-run"),
])
def test_with_nothing_swapped_or_no_display_the_loop_runs_at_60_hz(hz, windows, swapped, drop):
    pacer, g, clock = _pacer(hz)
    pacer.choose(windows, "root")
    if not windows:
        assert pacer.owner is None
    if drop:
        # the displays go while the loop runs: noticed without a restart
        _rate(pacer, clock, frames=int(3.5 * 240))
        g.hz = ()
        clock.t += pacing.LOOK_EVERY_S
        pacer.swapped()
        pacer.end_frame()
        assert pacer.displays is False
    assert 59.5 < _rate(pacer, clock, swapped=swapped) < 60.5
