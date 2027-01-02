"""A source's program run for real, and an engine for it."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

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


@contextlib.contextmanager
def syphon_kind(tmp_path) -> Iterator[Any]:
    """The engine's Syphon feeds (`media.syphon.SyphonKind`, open), by the real program."""
    from hyperspace import devices
    from hyperspace.media.syphon import SyphonKind
    running = source_program(tmp_path, "hyperspace.syphonsource")
    kind = SyphonKind("syphon", {}, devices.Context(sources=running.hub))
    kind.open()
    try:
        yield kind
    finally:
        kind.close()
        running.close()
