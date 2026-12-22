"""The Neural Engine's and GPU's load from IOReport (`hwload.py`): the
figures from a delta's channels, the sampler's thread while asked, and the
SYSTEM status read's ``vision``. IOReport itself runs only in the live test,
on a Mac."""

from __future__ import annotations

import sys
import time
from types import SimpleNamespace as NS

import pytest

from hyperspace import hwload
from hyperspace.surface import status


def until(fn, s: float = 3.0) -> bool:
    end = time.monotonic() + s
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.005)
    return False


def test_the_figures_are_power_over_the_second_and_the_gpu_s_share_out_of_off():
    load = hwload.figures([
        ("Energy Model", "ANE0", "mJ", 1500),
        ("Energy Model", "GPU Energy", "nJ", 500_000_000),
        ("Energy Model", "GPU0", "mJ", 999),                  # a part of the GPU's, not summed again
        ("Energy Model", "CPU Energy", "mJ", 4000),
        ("GPU Stats", "GPUPH", "", [("OFF", 750), ("P1", 200), ("P2", 50)]),
    ], 0.5)
    assert load.ane_w == pytest.approx(3.0) and load.gpu_w == pytest.approx(1.0)
    assert load.gpu_busy == pytest.approx(0.25) and load.said == ""


def test_with_no_channels_the_figures_are_unknown_and_say_why():
    load = hwload.figures([("Energy Model", "CPU Energy", "mJ", 10)], 1.0)
    assert (load.ane_w, load.gpu_w, load.gpu_busy) == (None, None, None)
    assert load.said == hwload.NO_IOREPORT


class FakeSource:
    def __init__(self):
        self.samples, self.closed = 0, False

    def sample(self):
        self.samples += 1
        return hwload.Load(ane_w=float(self.samples))

    def close(self):
        self.closed = True


def test_the_sampler_samples_on_its_own_thread_only_while_asked():
    src = FakeSource()
    s = hwload.Sampler(lambda: src, period=0.01, idle=0.1)
    assert s.load == hwload.Load() and src.samples == 0          # nothing until asked
    s.want()
    assert until(lambda: s.load.ane_w is not None and s.load.ane_w >= 2)
    assert until(lambda: src.closed, 2.0)                        # unasked, it stops
    n = src.samples
    time.sleep(0.05)
    assert src.samples == n


def test_a_sampler_that_cannot_read_says_why():
    def refuse():
        raise OSError(hwload.NOT_A_MAC)
    s = hwload.Sampler(refuse, period=0.01, idle=0.1)
    s.want()
    assert until(lambda: s.load.said == hwload.NOT_A_MAC)


def test_the_status_reads_vision_only_with_a_people_tracker_and_asks_the_load_then():
    class Asked:
        n = 0

        def want(self):
            self.n += 1
            return hwload.Load(ane_w=0.5, gpu_busy=0.1)

    asked = Asked()
    bare = NS(devices=[NS(role="leap")])
    assert status.vision(bare, asked) is None and asked.n == 0
    pt = NS(device="Neural Engine", ms=6.4, rate=30.0, wanted=True, error="", said="")
    v = status.vision(NS(devices=[NS(role="leap"), NS(role="room", people_tracker=pt)]), asked)
    assert asked.n == 1
    assert v["trackers"] == [{"role": "room", "device": "Neural Engine", "ms": 6.4, "rate": 30.0,
                              "wanted": True, "said": ""}]
    assert (v["ane_w"], v["gpu_w"], v["gpu_busy"], v["load_said"]) == (0.5, None, 0.1, "")


@pytest.mark.slow
@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="IOReport is macOS only")
def test_ioreport_gives_the_gpu_s_share_and_both_powers_without_root():
    s = hwload.Sampler(period=0.2, idle=1.0)
    assert until(lambda: (s.want(), s.load.gpu_busy)[1] is not None, 3.0), s.load
    load = s.load
    assert load.said == "" and 0.0 <= load.gpu_busy <= 1.0
    assert load.ane_w is not None and load.ane_w >= 0.0 and load.gpu_w is not None
