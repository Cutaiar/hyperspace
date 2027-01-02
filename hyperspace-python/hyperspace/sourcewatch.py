"""The sources the engine starts for itself: a program that reads one live
input and says it to the engine as a client of the control API, run while it
is wanted.

The process's stdin is a pipe the engine holds: it goes at end of file, which
it reads when the engine stops it and when the engine ends however it ends.
A leaf: the standard library alone."""

from __future__ import annotations

import contextlib
import importlib.util
import subprocess
import sys
import time

REKORDBOX = "hyperspace.rekordboxsource"
REKORDBOX_NAME = "rekordbox"   # its client's name, which the engine takes a tempo from
LIGHTS = "hyperspace.lights.source"   # run while this Mac has a lighting rig (`lights.rig`)
LIGHTS_NAME = "lights"      # its client's name, which the engine keeps on the deck on air
RETRY_S = 2.0      # the wait before a source that ended is started again
STOP_S = 3.0       # how long a stop at exit waits before killing


def rekordbox_readable() -> bool:
    """Can Rekordbox's window be read here: macOS, with pyobjc's ApplicationServices."""
    return sys.platform == "darwin" and importlib.util.find_spec("ApplicationServices") is not None


class Source:
    """One source's process, started and stopped by `tick`, which never waits."""

    def __init__(self, module: str, folder, *, popen=subprocess.Popen, now=time.monotonic):
        self.command = [sys.executable, "-m", module, "--dir", str(folder)]
        self.popen, self.now = popen, now
        self.proc = None
        self.leaving: list = []
        self.started = float("-inf")

    def tick(self, wanted: bool) -> None:
        """Running while `wanted`, started again `RETRY_S` after its last start
        if it ended by itself."""
        self.leaving = [p for p in self.leaving if p.poll() is None]
        if not wanted:
            self._let_go()
            self.started = float("-inf")
        elif ((self.proc is None or self.proc.poll() is not None)
              and self.now() - self.started >= RETRY_S):
            self.started = self.now()
            try:
                self.proc = self.popen(self.command, stdin=subprocess.PIPE, start_new_session=True)
            except OSError as e:
                self.proc = None
                print(f"source: {self.command[2]} did not start: {e}", file=sys.stderr)

    def _let_go(self) -> None:
        proc, self.proc = self.proc, None
        if proc is not None:
            with contextlib.suppress(OSError):
                proc.stdin.close()
            self.leaving.append(proc)

    def close(self) -> None:
        """Stopped and reaped: at the engine's exit."""
        self._let_go()
        deadline = self.now() + STOP_S
        for proc in self.leaving:
            try:
                proc.wait(timeout=max(0.0, deadline - self.now()))
            except subprocess.TimeoutExpired:
                proc.kill()
        self.leaving = []
