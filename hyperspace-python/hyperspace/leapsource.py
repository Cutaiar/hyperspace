"""The source of an Ultraleap hand tracker: a program of its own that hears the tracking service, and
speaks only the channel.

    python -m hyperspace.leapsource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). While a camera is plugged in there is a
source ``leap:0`` (`TrackerSource`), which declares:

- ``settings`` (out): JSON, ``{"open", "mode"}``: say what the hands do, tracked in this mode
  (`hands.spec.TRACKING_MODES`), or nothing.
- ``state``: JSON, ``{"status"}``, as the tracker says it.
- ``frame``: the newest tracking frame, as numbers (`hands.frames`).

Where the ``leap`` bindings are not installed it offers nothing.
Imports nothing of the engine's but `channelnative` and the hands' own wire, words and frames."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from .channelnative import MESSAGE, SAID, VALUE
from .hands import frames
from .hands.leapwire import LeapSource

NAME = "leap:0"
TICK_S = 0.002              # how often a frame is looked for while the engine has it open
REST_S = 0.05
AGAIN_S = 5.0               # a service that is not there is looked for again after this long


class TrackerSource:
    """The tracker (`leapwire.LeapSource`, or what stands in for one) as a source over `link`."""

    def __init__(self, link: Any, tracker: Any):
        self.link, self.tracker = link, tracker
        self._settings = link.port("settings", MESSAGE, out=True)
        self._state, self._frame = link.port("state", MESSAGE), link.port("frame", VALUE, width=frames.WIDTH)
        self._said: str | None = None
        self._seq = 0
        self.open = tracker.wanted = False

    def step(self) -> None:
        self.listen()
        status = self.tracker.status
        if status != self._said:
            self._said = status
            self.link.say(self._state, json.dumps({"status": status}).encode())
        if self.open:
            seq, _, hands, skel = self.tracker.snapshot()
            if seq != self._seq:
                self._seq = seq
                self.link.set(self._frame, *frames.flat(seq, hands, skel))

    def listen(self) -> None:
        for h in self.link.received():
            if h.port == self._settings and h.what == SAID:
                m = json.loads(h.value)
                self.open = self.tracker.wanted = bool(m.get("open"))
                if self.open:
                    self.tracker.set_mode(str(m.get("mode", "desktop")))


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import Engine, run

    def work(engine: Engine, over: threading.Event, make: Callable[[], Any] = LeapSource) -> None:
        tracker: Any = None
        source: TrackerSource | None = None
        again = float("-inf")
        try:
            while not over.is_set():
                now = time.monotonic()
                if now >= again and (tracker is None or not (tracker.on or tracker.status in ("connecting", "no camera"))):
                    again = now + AGAIN_S
                    if tracker is not None:
                        tracker.close()
                    try:
                        tracker = make()
                    except ImportError as e:
                        print(f"hands: {e}: the hands group is not installed", file=sys.stderr, flush=True)
                        over.wait()
                        return
                    if source is not None:
                        source.tracker, tracker.wanted = tracker, source.open
                if tracker.there and source is None:
                    source = TrackerSource(engine.source(NAME), tracker)
                elif not tracker.there and source is not None:
                    source.link.close()
                    source = None
                if source is not None:
                    source.step()
                over.wait(TICK_S if source is not None and source.open else REST_S)
        finally:
            if source is not None:
                source.link.close()
            if tracker is not None:
                tracker.close()
    return run("leapsource", "this computer's Ultraleap tracker, as a source", work, argv)


if __name__ == "__main__":
    sys.exit(main())
