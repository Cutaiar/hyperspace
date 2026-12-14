"""The recorder on output 1's view: its start and stop carried out at the
top of the frame, then a publisher on output 1's view while it records,
through its own tap when output 1 publishes nothing; idle, output 1's view
is as ever."""

from __future__ import annotations

from support.app_boundary import _Ctx, _Pres, _Renderer, _rig_root, _rig_slots, _SwapGlfw

from hyperspace import app


class _Rec:
    """A recorder stand-in: `take` turns it on or off as asked."""

    def __init__(self, log):
        self.log, self.on, self.asked, self.tap = log, False, None, object()

    def take(self, ctx):
        self.log.append("take")
        if self.asked is not None:
            self.on, self.asked = self.asked, None


def test_a_recording_rides_on_output_1_from_the_frame_it_is_asked_on():
    log: list[str] = []
    g = _SwapGlfw(log, {"w1": (800, 500)})
    app_glfw, app.glfw = app.glfw, g
    rec = _Rec(log)
    try:
        r = _Renderer(log)
        slots = _rig_slots("x", presenter=lambda sl: _Pres(log, sl.name))
        root = _rig_root(log, slots, g)

        def draw():
            app._draw_render(r, _Ctx(log), object(), slots, root, flush=lambda: None,
                             recorder=rec)
        draw()
        rec.asked = True
        draw()
        rec.asked = False
        draw()
    finally:
        app.glfw = app_glfw
    (idle,), (recording,), (stopped,) = r.calls
    assert not idle.publish and idle.tap is None
    assert recording.publish == [rec] and recording.tap is rec.tap
    assert not stopped.publish and stopped.tap is None
    assert log.count("take") == 3
