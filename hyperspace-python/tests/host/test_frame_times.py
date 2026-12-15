"""The control loop's frame-time ring: the last seconds' frames, their mean, jitter and worst."""

from __future__ import annotations

import math

import pytest

from hyperspace.frametimes import BUDGET_MS, CAP, SPAN_S, FrameTimes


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
