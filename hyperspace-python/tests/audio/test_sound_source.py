"""A sound input captured by a program of its own (`audiosource`) and heard over the channel
(`soundin`): in order, whole, at the rate it was asked for, and again when its program is."""

from __future__ import annotations

import os
import signal

import numpy as np
import pytest
from devices._12 import until
from devices.test_kinect_source import run
from support.wire import Engine

from hyperspace import channelnative, sources
from hyperspace.audio import AudioEngine
from hyperspace.soundin import Inputs


@pytest.fixture()
def real(tmp_path):
    if not channelnative.built():
        if os.environ.get("CI"):
            pytest.fail(channelnative.WHY_NOT)
        pytest.skip(channelnative.WHY_NOT)
    e = Engine(tmp_path, patch=None, hub=sources.Hub())        # (its frames are the test's)
    running = []

    def start():
        running.append(run("sounds", e.dir))
        return running[-1]
    yield e, start
    for p in running:
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdin.close()
    e.close()


def _ramp(x: np.ndarray) -> bool:
    steps = np.diff(x[:, 0]) % 4096
    return bool((steps == 1).all() and np.array_equal(x[:, 1], -x[:, 0]))


def test_an_input_is_heard_whole_and_in_order_and_again_when_its_program_is(real):
    e, start = real
    audio = AudioEngine(inputs=Inputs(e.devices.ctx.sources))
    heard: list[np.ndarray] = []

    def frame() -> bool:
        e.frame()
        audio.step(1 / 60)
        block = audio.blocks.get("mic")
        if block is not None and len(block):
            heard.append(block)
        return True
    assert audio.devices == [] and not audio.start_mic(0)
    first = start()
    assert until(lambda: frame() and audio.devices, 20)
    assert audio.devices == [{"index": 0, "name": "Made Up 2ch", "loopback": False, "channels": 2}]
    assert audio.start_mic(0)
    assert until(lambda: frame() and sum(map(len, heard)) > 30_000, 10)
    x = np.concatenate(heard)
    assert x.shape[1] == 2 and _ramp(x) and audio._capture.missed == 0

    first.send_signal(signal.SIGKILL)
    assert until(lambda: frame() and not audio.devices, 5)
    assert audio.on, "the mic waits for its program"
    start()
    heard.clear()
    assert until(lambda: frame() and sum(map(len, heard)) > 5_000, 20)
    assert _ramp(np.concatenate(heard))
    audio.stop()
    heard.clear()
    frame()
    assert heard == [] and audio.inputs.captures == {}
