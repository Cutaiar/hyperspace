"""How the transport moves the playhead, and what it says about that motion."""

from __future__ import annotations

import pytest
from support.media_channels import EIGHT, FakeOpener, Here, _frame

from hyperspace.media.channels import MediaState
from hyperspace.media.transport import Transport

DT = 1 / 60


def run(t, n, rate=1.0, pos=0.0, jog=0.0, loop="loop", dt=DT):
    out = None
    for _ in range(n):
        out = t.step(dt, rate, pos, jog, loop)
    return out


def state(*files, **kw):
    op = FakeOpener(**kw)
    return MediaState(Here(*files), opener=op, letters=EIGHT), op


def test_the_playhead_moves_at_the_rate_from_the_step_it_changes():
    t = Transport(10.0)
    assert run(t, 60, rate=2.0) == pytest.approx(2.0, abs=1e-6)
    t = Transport(10.0)
    t.reset(0.5)
    assert run(t, 60, rate=-1.0, pos=0.5) == pytest.approx(4.0, abs=1e-6)
    t = Transport(10.0)
    t.step(DT, 1.0, 0.0, 0.0, "loop")
    t.step(DT, 3.0, 0.0, 0.0, "loop")
    assert t.speed == pytest.approx(3.0)


def test_rate_zero_holds_the_playhead():
    t = Transport(10.0)
    run(t, 30)
    h = t.playhead
    assert run(t, 60, rate=0.0) == pytest.approx(h)


# (loop, reset, [(dt, rate, pos, playhead, direction after or None)])
@pytest.mark.parametrize("loop, reset, steps", [
    ("loop", 0.99, [(0.2, 1.0, 0.99, 0.1, None)]),
    ("pingpong", 0.99, [(0.2, 1.0, 0.99, 9.9, None), (0.2, 1.0, 0.99, 9.7, -1.0)]),
    ("pingpong", None, [(0.5, -1.0, 0.0, 0.5, -1.0), (0.5, -1.0, 0.0, 1.0, None)]),
    ("once", 0.99, [(0.2, 1.0, 0.99, 10.0, None), (0.2, 1.0, 0.99, 10.0, None)]),
])
def test_loop_wraps_pingpong_reflects_and_once_parks(loop, reset, steps):
    t = Transport(10.0)
    if reset is not None:
        t.reset(reset)
    for dt, rate, pos, head, direction in steps:
        assert t.step(dt, rate, pos, 0.0, loop) == pytest.approx(head)
        if direction is not None:
            assert t.direction == direction


@pytest.mark.parametrize("loop", ["loop", "once"])
def test_leaving_pingpong_while_reflected_plays_forward(loop):
    t = Transport(10.0)
    t.reset(0.99)
    t.step(0.2, 1.0, 0.99, 0.0, "pingpong")
    t.step(0.2, 1.0, 0.99, 0.0, "pingpong")
    assert t.direction == -1.0
    before = t.playhead
    assert t.step(0.1, 1.0, 0.99, 0.0, loop) > before


def test_pos_is_a_latch_that_jumps_then_plays_on():
    t = Transport(10.0)
    assert t.step(DT, 1.0, 0.5, 0.0, "loop") == pytest.approx(5.0)
    assert t.scrubbing
    h = t.step(DT, 1.0, 0.5, 0.0, "loop")
    assert not t.scrubbing
    assert h == pytest.approx(5.0 + DT)
    assert run(t, 59, pos=0.5) == pytest.approx(6.0, abs=1e-6)
    # a pos moved every frame puts the playhead at pos x duration
    t = Transport(10.0)
    for i in range(1, 40):
        pos = (i * 0.013) % 1.0
        assert t.step(DT, 1.0, pos, 0.0, "loop") == pytest.approx(pos * 10.0)
    # a duration probed late starts the playhead at pos
    m, _ = state("shared:clip.mp4", timed=True, duration=0.0, kind="video")
    m.assign("a", 0, "shared:clip.mp4")
    m.channels["a"].pos = 0.5
    m.poll(1 / 60, 0.0)
    src = m.channels["a"].source
    src.duration = 8.0
    m.channels["a"].rate = 0.0
    m.poll(1 / 60, 0.1)
    assert src.wants[-1] == pytest.approx(4.0)


def test_jog_spins_the_speed_and_coasts_back_to_the_rate():
    t = Transport(1000.0)
    run(t, 30, jog=1.0)
    assert t.speed > 4.0
    run(t, 180, jog=0.0)
    assert abs(t.speed - 1.0) < 0.05


def test_a_clip_of_unknown_length_reads_zero():
    t = Transport(0.0)
    assert t.step(DT, 1.0, 0.7, 1.0, "loop") == 0.0
    assert t.step(DT, 1.0, 0.7, 0.0, "pingpong") == 0.0


def test_the_transport_drives_the_time_the_source_is_asked_for():
    m, _ = state("shared:clip.mp4", timed=True, duration=10.0, kind="video")
    m.assign("a", 0, "shared:clip.mp4")
    m.channels["a"].rate = 2.0
    for k in range(30):
        m.poll(1 / 30, k / 30)
    src = m.channels["a"].source
    assert src.wants[-1] == pytest.approx(2.0, abs=1e-6)
    sec, dur = m.playhead("a")
    assert sec == pytest.approx(2.0, abs=1e-6) and dur == 10.0


def test_the_transport_says_its_real_velocity_and_wrap():
    t = Transport(10.0)
    t.step(DT, 2.0, 0.0, 0.0, "loop")
    assert t.velocity == 2.0 and t.wrap == 10.0
    t.step(DT, -1.0, 0.0, 0.0, "once")
    assert t.velocity == -1.0 and t.wrap == 0.0
    t.reset(0.0)
    t.step(DT, -1.0, 0.0, 0.0, "once")
    assert t.velocity == 0.0, "parked at the start, pushing against it"
    t.reset(1.0)
    t.step(DT, 1.0, 1.0, 0.0, "once")
    assert t.velocity == 0.0 and t.speed == 1.0, "parked at the end"
    t.step(DT, -1.0, 1.0, 0.0, "once")
    assert t.velocity == -1.0, "and off it again"
    t.reset(0.999)
    t.step(DT, 1.0, 0.999, 0.0, "pingpong")
    assert t.direction == -1.0 and t.velocity == -1.0 and t.wrap == 0.0, "reflected"
    u = Transport(0.0)
    u.step(DT, 1.0, 0.0, 0.0, "loop")
    assert u.velocity == 0.0


def test_the_transport_tells_a_drag_of_pos_from_a_jump():
    t = Transport(10.0)
    t.step(DT, 1.0, 0.0, 0.0, "loop")
    was = t.playhead
    t.step(DT, 1.0, 0.0 + was / 10.0 + 0.2 * DT, 0.0, "loop")      # 2x the clip
    assert t.velocity == pytest.approx(2.0)
    t.step(DT, 1.0, 0.9, 0.0, "loop")                               # far: the rate
    assert t.velocity == 1.0
    t.step(0.0, 1.0, 0.1, 0.0, "loop")                              # no time: a jump too
    assert t.velocity == 1.0


@pytest.mark.parametrize("kind", ["camera", "syphon"])
def test_a_live_channel_at_rate_zero_holds_its_frame_and_says_frozen(kind):
    sid = f"{kind}:cam"
    m = MediaState(Here(live={sid: object()}), opener=FakeOpener(kind=kind), letters=EIGHT)
    m.assign("a", 0, sid)
    m.poll(1 / 60, 0.0)
    feed = m.channels["a"].source
    first = feed.frame
    assert m.frame("a") is first
    m.channels["a"].rate = 0.0
    m.poll(1 / 60, 0.1)
    feed.frame = _frame(5)                     # the feed moves on
    m.poll(1 / 60, 0.2)
    assert m.frame("a") is first               # frozen
    feed.status = "lost"                       # nobody reads it while frozen
    assert m.status("a") == "frozen"
    m.channels["a"].rate = 1.0
    m.poll(1 / 60, 0.3)
    assert m.frame("a") is feed.frame          # live again
    assert m.status("a") == "lost"
