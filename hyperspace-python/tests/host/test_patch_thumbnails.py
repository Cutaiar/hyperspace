"""The deck off air is drawn for a thumbnail it waits for only on a frame nothing else draws it."""

from __future__ import annotations

from support.app_boundary import _Ctx, _rig_root, _rig_slots, _SwapGlfw

from hyperspace import app

from ._7 import _fade


class _Thumbs:
    """A `PatchThumbs` stand-in: says whether the deck off air waits for a snapshot."""

    def __init__(self, waits):
        self.waits, self.asked = waits, []

    def begin_frame(self, off_air=None):
        self.asked.append(off_air)
        return self.waits


def _frame(monkeypatch, fade, log, thumbs):
    g = _SwapGlfw(log, {"w1": (1600, 1000)})
    monkeypatch.setattr(app, "glfw", g)
    slots = _rig_slots("x")
    slots[0].switches.flip_x, slots[0].switches.dim = True, 0.4
    app._draw_render(fade.on_air.renderer, _Ctx(log), object(), slots, _rig_root(log, slots, g),
                     flush=lambda: None, fade=fade, thumbs=thumbs)
    return slots


def test_a_waiting_deck_off_air_is_drawn_once_at_the_previews_size(monkeypatch):
    log = []
    fade = _fade(log)
    thumbs = _Thumbs(True)
    _frame(monkeypatch, fade, log, thumbs)
    assert thumbs.asked == [fade.off_air]
    assert [x for x in log if x.startswith("draw")] == ["draw b", "draw a"]
    (views,) = fade.off_air.renderer.calls
    (view,) = views
    assert view.size == (1280, 800)                 # `draw_size`: the backdrop's, not the output's
    assert view.switches.dim == 1.0 and view.switches.flip_x     # its own picture, undimmed
    assert fade.shot_target.sizes == [(1280, 800)] and fade.error == ""
    # nothing waiting: the deck off air is left alone
    log.clear()
    _frame(monkeypatch, fade, log, _Thumbs(False))
    assert [x for x in log if x.startswith("draw")] == ["draw a"]
    # its target rests with the fade's other frame-sized ones
    target = fade.shot_target
    fade.close()
    assert target.released == 1 and fade.shot_target is None


def test_a_fade_already_drawing_the_deck_is_not_drawn_twice(monkeypatch):
    log = []
    fade = _fade(log, k=0.5)
    _frame(monkeypatch, fade, log, _Thumbs(True))
    assert [x for x in log if x.startswith("draw")] == ["draw b", "draw a"]
    assert fade.shot_target is None


def test_a_deck_that_will_not_draw_costs_the_one_on_air_nothing(monkeypatch):
    log = []
    fade = _fade(log, boom=True)
    _frame(monkeypatch, fade, log, _Thumbs(True))
    assert [x for x in log if x.startswith("draw")] == ["draw b", "draw a"]
    assert "deck 2 is broken" in fade.error
