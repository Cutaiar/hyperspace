"""A source's program run for real, and an engine for it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from hyperspace import sources
from support.wire import Engine


def source_program(tmp_path, entry: str) -> SimpleNamespace:
    """The program `entry` (a module, or ``hardware.<name>`` of the tests' made-up hardware) and an engine."""
    tests = Path(__file__).parents[1]
    hub = sources.Hub()
    e = Engine(tmp_path, patch=None, hub=hub).start(hz=120)
    how = ["-m", entry] if "hardware" not in entry else ["-c", f"from support import hardware; {entry}()"]
    p = subprocess.Popen([sys.executable, *how, "--dir", str(e.dir), "--supervised"], stdin=subprocess.PIPE,
                         env={**os.environ, "PYTHONPATH": f"{tests}{os.pathsep}{tests.parent}"})

    def close() -> None:
        p.stdin.close()
        try:
            p.wait(10)
        finally:
            p.kill()
            p.wait()
            e.close()
    return SimpleNamespace(hub=hub, program=p, engine=e, close=close)
