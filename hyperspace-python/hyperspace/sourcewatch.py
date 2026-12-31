"""The program that reads this computer's MIDI controllers (`midisource`), supervised by the
engine as its panel is (`panelwatch.Watch`): in a process of its own, gone with the engine however
that ends, and started again after it crashes.

Two things differ from a panel. Nobody closes it by hand, so any end that was not asked for is a
crash; and it is never given up, since a show has no other way to hear its controllers: it is
started again after at most the longest wait in `panelwatch.BACKOFF_S`.

It follows the control server (`follow`), whose folder tells it where the engine is: a server
opened anew is another address, so the program is started again for it.

The event feed's ``source`` events are its, as ``panel``'s are the panel's."""

from __future__ import annotations

import math
import sys
import threading
from pathlib import Path
from typing import Any

from . import panelwatch

ENTRY = "hyperspace.midisource"
# a stop's waits, short of the panel's: both run within the engine's deadline on its quit
STOP_S = (1.0, 0.3, 0.5)


def command_for(folder: Path | str) -> list[str]:
    return [sys.executable, "-m", ENTRY, "--dir", str(folder), "--supervised"]


class Watch(panelwatch.Watch):
    WHAT = "source"
    CLOSES = False
    MODULE = "sourcewatch"

    def __init__(self, **how: Any):
        super().__init__(panelwatch.PROCESS, cap=(math.inf, panelwatch.CAP_S), stop_s=STOP_S, **how)
        self.server: Any = None

    def follow(self, server: Any) -> None:
        """Once a frame: `server` is the control server now open (`surface.wire.server.Server`), or
        None. Its program runs while there is one, started by the watch's own thread: a start on
        the frame thread would hold its frame, and any signal meant for it."""
        if server is None or server is self.server:
            return
        self.server = server
        self.command = command_for(server.folder)
        self._ask("restart")
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="source-watch", daemon=True)
            self.thread.start()
