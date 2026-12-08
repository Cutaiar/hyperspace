"""Tones for the live-audio tests, played from a process of their own.

CoreAudio refuses an output stream on BlackHole from the process that is capturing from it
(``AUHAL -10863``, "cannot do in current context") — intermittently, and more often the more
streams that process has opened and closed — and the tone then comes back silent. So every
live test plays through `tools/tone.py` in a child process: `play` starts one, `wait` waits
for it, `stop` ends any still running. Channels 13–16 only (`tools/tone.py` refuses the rest).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DEVICE = "BlackHole 16ch"
TONE = Path(__file__).resolve().parents[2] / "tools" / "tone.py"
_running: list[subprocess.Popen] = []


def play(ch: int, hz: float, secs: float, level: float = 0.3) -> subprocess.Popen:
    """A sine of `hz` into output channel `ch` of BlackHole 16ch for `secs`, in a child process."""
    assert 13 <= ch <= 16, ch
    p = subprocess.Popen([sys.executable, str(TONE), "--device", DEVICE, "--ch", f"{ch}={hz}",
                          "--secs", str(secs), "--level", str(level)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    _running.append(p)
    return p


def wait(timeout: float = 15.0) -> None:
    """Wait for every tone started; a tone that failed to play fails the test with its words."""
    while _running:
        p = _running.pop(0)
        code = p.wait(timeout)
        if code != 0:
            err = p.stderr.read().decode(errors="replace") if p.stderr else ""
            raise AssertionError(f"tools/tone.py exited {code}: {err.strip()[-400:]}")


def open_input(engine, name: str):
    """BlackHole 16ch opened on `engine` as this Mac's input `name`
    (`inputs.Inputs`): every channel into a bus under that name, at the
    device's rate. The `Inputs`; `close` it when done."""
    import time

    from hyperspace.inputs import Inputs

    ins = Inputs(engine)
    first = ins.add(DEVICE)
    if first != name:
        assert ins.rename(first, name) is None
    ins.poll(time.monotonic())
    assert ins.inputs[name].status == "connected", ins.inputs[name].last
    return ins


def stop() -> None:
    """End every tone still playing."""
    while _running:
        p = _running.pop()
        if p.poll() is None:
            p.terminate()
            p.wait(5)
