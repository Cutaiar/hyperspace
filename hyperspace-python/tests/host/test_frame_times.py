"""The frame-time ring: the last seconds' frames, their mean, jitter and worst; and a panel
process's record of its own loop: a frame's parts, its hitches, its report."""

from __future__ import annotations

import math
import time

import pytest

from hyperspace import frametimes
from hyperspace.frametimes import BUDGET_MS, CAP, SPAN_S, Changed, FrameTimes, PanelFrames, blamed


def test_an_empty_ring_reads_zeros():
    got = FrameTimes().read()
    assert got == {"ms": [], "mean_ms": 0.0, "sd_ms": 0.0, "worst_ms": 0.0, "span_s": 0.0,
                   "fps": 0.0}


def test_the_read_is_the_mean_the_population_deviation_and_the_worst_in_ms():
    ring = FrameTimes()
    for took in (0.010, 0.020, 0.030):
        ring.add(took)
    got = ring.read()
    assert got["ms"] == pytest.approx([10.0, 20.0, 30.0])
    assert got["mean_ms"] == pytest.approx(20.0)
    assert got["sd_ms"] == pytest.approx(math.sqrt(200 / 3))
    assert got["worst_ms"] == pytest.approx(30.0)
    assert got["span_s"] == pytest.approx(0.060)
    assert got["fps"] == pytest.approx(50.0)


def test_only_the_last_span_of_seconds_is_read_oldest_first():
    ring = FrameTimes(span_s=1.0)
    ring.add(0.5)                       # older than the span once a second has followed
    for _ in range(100):
        ring.add(0.010)
    ring.add(0.040)
    got = ring.read()
    assert got["ms"][-1] == pytest.approx(40.0)
    assert 0.5 * 1000 not in got["ms"]
    assert 1.0 <= got["span_s"] < 1.0 + 0.010 + 1e-9


def test_the_ring_keeps_its_cap_and_drops_a_time_that_is_no_time():
    ring = FrameTimes(cap=4)
    for took in (0.01, 0.02, 0.03, 0.04, 0.05, -1.0, float("nan"), float("inf")):
        ring.add(took)
    assert len(ring) == 4
    assert ring.read()["ms"] == pytest.approx([20.0, 30.0, 40.0, 50.0])


def test_the_defaults_hold_ten_seconds_at_120_fps_and_the_budget_is_60_fps():
    assert SPAN_S == 10.0 and CAP >= SPAN_S * 120
    assert BUDGET_MS == pytest.approx(16.667, abs=1e-3)


# ---- a panel process's own record ----

class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def _loop(rec, clock, draw: float = 0.004, pictures: float = 0.0, n: int = 1) -> None:
    """`n` panel frames: a sleep to 16 ms, a draw of `draw` s that looks a picture up in `pictures` s."""
    def look() -> None:
        clock.t += pictures

    look = rec.timed(frametimes.PICTURES, look)
    for _ in range(n):
        rec.frame()
        rec.at(frametimes.PACE)
        clock.t += 0.012
        rec.at(frametimes.DRAW)
        clock.t += draw / 2
        look()
        clock.t += draw / 2


def test_a_panels_frame_is_split_into_its_parts_and_a_call_inside_one_is_its_own():
    clock = _Clock()
    rec = PanelFrames(clock)
    _loop(rec, clock, pictures=0.001, n=11)
    rec.frame()
    got = rec.report()
    assert got["frames"] == 11 and got["mean_ms"] == pytest.approx(17.0)
    assert {k: v["mean_ms"] for k, v in got["parts"].items() if v["mean_ms"]} == pytest.approx(
        {"pace": 12.0, "pictures": 1.0, "draw": 4.0})
    assert got["hitches"] == []


def test_a_hitch_names_the_part_that_took_it_and_the_worst_come_first():
    clock = _Clock()
    rec = PanelFrames(clock)
    _loop(rec, clock, pictures=1.0)
    _loop(rec, clock, n=50)
    _loop(rec, clock, draw=0.040)
    _loop(rec, clock)
    rec.frame()
    worst = rec.report()["hitches"]
    assert [(h["part"], h["ms"]) for h in worst] == [("pictures", 1016.0), ("draw", 52.0)]
    assert worst[0]["parts"]["pictures"] == 1000.0 and worst[0]["ago_s"] == pytest.approx(0.9, abs=0.06)


def test_a_hitch_says_whether_its_part_worked_waited_for_a_cpu_or_waited_on_something_else():
    clock, cpu, forced = _Clock(), [0.0], [0]
    rec = PanelFrames(clock, cpu=lambda: cpu[0], forced=lambda: forced[0], load=lambda: 35.25)

    def frame(swap: float, used: float, switches: int, draw_cpu: float = 0.0) -> None:
        rec.frame()
        rec.at(frametimes.DRAW)
        clock.t += 0.004 + draw_cpu
        cpu[0] += draw_cpu
        forced[0] += 7                              # the draw's: never the swap's
        rec.at(frametimes.SWAP)
        clock.t += swap
        cpu[0] += used
        forced[0] += switches

    frame(0.150, 0.140, 1)        # worked: its CPU near its length
    frame(0.120, 0.003, 60)       # preempted: a loaded machine
    frame(0.200, 0.002, 0, draw_cpu=0.090)   # waited on the GPU or the window server, after a long draw
    frame(0.004, 0.004, 0)
    rec.frame()
    got = {h["ms"]: (h["part"], h["cpu_ms"], h["preempted"], h["frame_cpu_ms"], h["load"]) for h in rec.worst()}
    assert got == {154.0: ("swap", 140.0, 1, 140.0, 35.2), 124.0: ("swap", 3.0, 60, 3.0, 35.2),
                   294.0: ("swap", 2.0, 0, 92.0, 35.2)}
    assert {h["preempted_of"] for h in rec.worst()} == {frametimes.FORCED_OF}


def test_a_real_record_reads_its_threads_cpu_its_switches_and_the_load():
    rec = PanelFrames()
    rec.frame()
    end = time.thread_time() + 0.06                 # this thread's own CPU, however busy the machine
    while time.thread_time() < end:
        pass
    rec.frame()
    h = rec.worst(1)[0]
    assert h["cpu_ms"] > 30 and h["preempted"] >= 0 and h["load"] >= 0.0


def test_a_sleep_within_the_frames_budget_is_not_blamed_and_a_longer_one_is():
    assert blamed({"pace": 15.0, "draw": 12.0}) == "draw"
    assert blamed({"pace": 60.0, "draw": 12.0}) == "pace"


def test_the_hitches_kept_are_the_longest_and_go_after_their_span():
    clock = _Clock()
    rec = PanelFrames(clock)
    _loop(rec, clock, pictures=1.0)
    _loop(rec, clock, draw=0.030, n=3 * frametimes.HITCH_KEEP)
    rec.frame()
    assert len(rec.hitches) == frametimes.HITCH_KEEP and rec.worst(1)[0]["part"] == "pictures"
    clock.t += frametimes.HITCH_SPAN_S + 0.1
    assert rec.worst() == []


def test_a_call_that_raises_leaves_the_frames_time_where_it_was_spent():
    clock = _Clock()
    rec = PanelFrames(clock)

    def boom() -> None:
        clock.t += 0.1
        raise RuntimeError

    rec.frame()
    rec.at(frametimes.DRAW)
    with pytest.raises(RuntimeError):
        rec.timed(frametimes.WIRE, boom)()
    clock.t += 0.01
    rec.frame()
    assert rec.worst()[0]["parts"] == {"wire": 100.0, "draw": 10.0}


def test_a_report_is_due_once_a_second():
    clock = _Clock()
    rec = PanelFrames(clock)
    assert rec.due() and not rec.due()
    clock.t += frametimes.REPORT_S
    assert rec.due() and not rec.due()


def test_a_value_that_stands_still_ages_and_one_that_moves_is_new():
    clock = _Clock()
    c = Changed(clock)
    assert c.age((1, 2)) == 0.0
    clock.t += 3.0
    assert c.age((1, 2)) == 3.0 and c.age((1, 3)) == 0.0


def test_a_timed_method_is_the_one_its_object_has_after_a_reload():
    """A wrapped method is looked up on the object's class at each call, so a
    re-classed object runs the new class's; a function set on the object itself
    stays as it is."""
    from hyperspace import frametimes

    class Old:
        def pump(self):
            return "old"

    class New:
        def pump(self):
            return "new"

    times = frametimes.PanelFrames()
    obj, own = Old(), Old()
    own.pump = lambda: "own"
    times.wrap(obj, frametimes.WIRE, "pump")
    times.wrap(own, frametimes.WIRE, "pump")
    assert (obj.pump(), own.pump()) == ("old", "own")
    obj.__class__ = New
    assert (obj.pump(), own.pump()) == ("new", "own")
