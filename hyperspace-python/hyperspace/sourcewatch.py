"""The programs that read this computer's hardware, and the one that publishes over Syphon (`PROGRAMS`), each supervised by the engine as its
panel is (`panelwatch.Watch`): in a process of its own, gone with the engine however that ends, and
started again after it crashes. One that crashes takes no other with it.

Two things differ from a panel. Nobody closes one by hand, so any end that was not asked for is a
crash; and it is never given up, since a show has no other way to hear what it reads: it is
started again after at most the longest wait in `panelwatch.BACKOFF_S`.

They follow the control server (`follow`), whose folder tells them where the engine is: a server
opened anew is another address, so they are started again for it.

The event feed's ``source`` events are theirs, as ``panel``'s are the panel's; ``of`` says whose."""

from __future__ import annotations

import math
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from . import machinestore, panelwatch
from .lights import rig


class Afar(NamedTuple):
    """What to `follow` where no engine runs: the one that the machine home `folder` is paired with."""

    folder: Path
    afar: bool = True


class Program(NamedTuple):
    """One to keep running: its module, what it reads in words, and a stop's waits, which all end
    within the engine's deadline on its quit."""

    entry: str
    words: str
    stop_s: tuple[float, float, float] = (1.0, 0.3, 0.5)
    afar: bool = True           # of use to an engine on another computer


PROGRAMS = (
    Program("hyperspace.midisource", "MIDI controllers"),
    # (libfreenect2 takes 4.1 to 4.3 s to close a sensor on macOS, and one left streaming may need its power pulled)
    Program("hyperspace.kinectsource", "Kinects", (4.4, 0.2, 0.2)),
    Program("hyperspace.audiosource", "sound inputs"),
    Program("hyperspace.oscsource", "OSC"),
    Program("hyperspace.leapsource", "hands"),
    Program("hyperspace.padsource", "pads"),
    # (a read of its window is waited for as it stops, and the copy of its library deleted)
    Program("hyperspace.rekordboxsource", "Rekordbox", (2.3, 0.2, 0.3)),
    Program("hyperspace.camerasource", "cameras"),
    Program("hyperspace.ndisource", "NDI"),
    Program("hyperspace.syphonsource", "Syphon in"),
    Program("hyperspace.syphonsink", "Syphon out", afar=False),
)
# a client of the control API and not a source of hardware's: run while this Mac has a lighting rig
LIGHTS = Program("hyperspace.lights.source", "stage lights")
RIG_LOOK_S = 1.0           # how often that is asked


def command_for(entry: str, folder: Path | str, afar: bool = False) -> list[str]:
    """For the engine serving from `folder`; or `afar`, the one on another computer that the machine
    home `folder` is paired with."""
    return [sys.executable, "-m", entry, "--paired" if afar else "--dir", str(folder), "--supervised"]


class Watch(panelwatch.Watch):
    WHAT = "source"
    CLOSES = False
    MODULE = "sourcewatch"

    def __init__(self, program: Program, **how: Any):
        super().__init__(panelwatch.PROCESS, cap=(math.inf, panelwatch.CAP_S), stop_s=program.stop_s, **how)
        self.program, self.words = program, program.words
        self.server: Any = None

    def follow(self, server: Any) -> None:
        """Once a frame: `server` is the control server now open (`surface.wire.server.Server`), or
        None. Its program runs while there is one, started by the watch's own thread: a start on
        the frame thread would hold its frame, and any signal meant for it."""
        if server is None or server is self.server:
            return
        self.server = server
        self.command = command_for(self.program.entry, server.folder, getattr(server, "afar", False))
        self._ask("restart")
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="source-watch", daemon=True)
            self.thread.start()

    def _say(self, state: str, **what: Any) -> None:
        super()._say(state, of=self.words, **what)


class LightsWatch(Watch):
    """`LIGHTS`, running while the machine home `home` has a lighting rig (`lights.rig`)."""

    def __init__(self, home: Path, **how: Any):
        super().__init__(LIGHTS, **how)
        self.home = home
        self.looked = -math.inf
        self.stamp: int | None = None
        self.wanted = False

    def follow(self, server: Any) -> None:
        now = self.clock()
        if now - self.looked >= RIG_LOOK_S:
            self.looked, was = now, self.stamp
            self.stamp = machinestore.stamp(self.home)
            if self.stamp != was:
                self.wanted = bool(rig.read(self.home))
        if self.wanted:
            super().follow(server)
        elif self.server is not None:
            self.server = None
            self._ask("stop")

    def targets(self) -> list[tuple]:
        return [(self, self.MODULE, "LightsWatch")]


class Watches:
    """Every program's watch, as one; with this Mac's own `home`, its lights' too."""

    def __init__(self, programs: tuple[Program, ...] = PROGRAMS, home: Path | None = None, **how: Any):
        self.all = [Watch(p, **how) for p in programs]
        if home is not None:
            self.all.append(LightsWatch(home, **how))

    def follow(self, server: Any) -> None:
        for w in self.all:
            w.follow(server)

    def tick(self, surface: Any = None, log: Callable[[str], None] | None = None) -> None:
        for w in self.all:
            w.tick(surface, log)

    def read(self) -> list[dict[str, Any]]:
        """Each one's `panelwatch.Watch.read`, and ``of``, what it reads."""
        return [{**w.read(), "of": w.words} for w in self.all]

    def going(self) -> None:
        for w in self.all:
            w.going()

    def close(self) -> None:
        """Every program stopped, all at once."""
        self.going()
        for w in self.all:
            w.close()

    def targets(self) -> list[tuple]:
        return [(self, "sourcewatch", "Watches"), *(t for w in self.all for t in w.targets())]
