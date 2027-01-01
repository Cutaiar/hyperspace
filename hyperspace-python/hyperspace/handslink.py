"""The hands as the engine has them: what the tracker's program (`leapsource`) says, as the source of
tracking frames that `hands.core.HandsIO` reads.

Imports `channelnative`, `sources` and the hands' frames."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from .channelnative import MOVED, SAID
from .hands import frames
from .hands.tape import STALE_S
from .sources import Link

LOST = "no tracker"


class RemoteHands:
    """The tracker at `link`, asked to track in `mode`. `status` is its own word, `LOST` while it is
    not there; `on` whether it gives frames."""

    def __init__(self, link: Link, mode: str = "desktop", clock: Callable[[], float] = time.monotonic):
        self.link, self.mode, self.clock = link, mode, clock
        self._status = "connecting"
        self._met = 0
        self._seq, self._last, self._t = 0, -1, -1.0
        self._hands: dict[str, Any] = {}
        self._skel: dict[str, Any] = {}

    def _take(self) -> None:
        link = self.link
        if link.open and link.met != self._met and link.say(
                "settings", json.dumps({"open": True, "mode": self.mode}).encode()):
            self._met = link.met
        for said in link.take():
            if said.port == "state" and said.what == SAID:
                self._status = json.loads(said.value)["status"]
            elif said.port == "frame" and said.what == MOVED:
                n, self._hands, self._skel = frames.read(said.value)
                if n != self._last:
                    self._seq, self._last, self._t = self._seq + 1, n, self.clock()

    def snapshot(self) -> tuple[int, float, dict, dict]:
        """(frame number, when it came, side → (features, confidence), side → skeleton): the newest,
        with no hands once it is `STALE_S` old."""
        self._take()
        if not self.link.open or self.clock() - self._t > STALE_S:
            return self._seq, self._t, {}, {}
        return self._seq, self._t, self._hands, self._skel

    @property
    def status(self) -> str:
        return self._status if self.link.open else LOST

    @property
    def on(self) -> bool:
        return self.status in ("connected", "tracking")

    def close(self) -> None:
        self.link.say("settings", json.dumps({"open": False}).encode())
