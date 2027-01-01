"""The live feeds that come over the channel: a camera, an NDI sender. Their programs (`camerasource`,
`ndisource`, both by `feedsource`) connect to them and send their pictures; `HubKind` lists those whose
sources are there, and a feed's thread here takes its newest picture (`LinkReader`).

Imports `channelnative` and `sources`."""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from ..channelnative import SAID
from ..sources import Hub, Link, unit_name
from . import live

LISTED_S = 0.25         # how often what is there is read: a look over a dict
WAIT_S = 0.05           # one wait for a picture: how soon a close is seen
OFTEN = 1000.0          # wanted as often as the feed sends them


class LinkReader:
    """One feed at `link`, as `live.LiveSource` reads one, on its thread."""

    def __init__(self, link: Link):
        self.link = link
        self._met = 0
        self._port = ""

    def open(self) -> None:
        self._met, self._port = 0, ""

    def read(self) -> np.ndarray | None:
        link = self.link
        if not link.open:
            return None
        if link.met != self._met and link.say("settings", b'{"open": true}'):
            self._met, self._port = link.met, ""
        for said in link.take():
            if said.port == "state" and said.what == SAID:
                m = json.loads(said.value)
                if m["error"]:
                    raise live.Fault(m["error"])
                if m["port"] != self._port:
                    link.want(self._port, 0.0)
                    self._port = m["port"]
        if not self._port:
            return None
        link.want(self._port, OFTEN)
        got = link.picture(self._port, WAIT_S)
        return None if got is None else self.keep(got[0])

    def keep(self, px: np.ndarray) -> np.ndarray:
        """A picture of its own: what came lies in one of a few places the program writes."""
        return px.copy()

    def close(self) -> None:
        self.link.want(self._port, 0.0)
        self.link.say("settings", b'{"open": false}')


class HubKind(live.LiveKind):
    """The feeds of `kind` whose sources are there, on this computer and, where `afar`, any other."""

    afar = True

    def __init__(self, *a: Any, **kw: Any):
        super().__init__(*a, **kw)
        self.hub: Hub = self.ctx.sources if self.ctx.sources is not None else Hub()
        self._met: dict[str, int] = {}          # each program asked to look → how often it had come
        self._errors: dict[str, str] = {}

    def settings(self) -> dict[str, Any]:
        """What the program is told beside that it is to look."""
        return {}

    def _lookers(self) -> list[Link]:
        return [u for u in self.hub.units("feeds") if u.unit == self.kind and (self.afar or not u.machine)]

    def _look(self, now: float) -> None:
        if self._scanned is None or now - self._scanned >= LISTED_S:
            self._scanned = now
            self._scan()

    def discover(self) -> dict[str, object]:
        here = self._lookers()
        for u in here:
            if self._met.get(u.name) != u.met and u.say(
                    "settings", json.dumps({"open": True, **self.settings()}).encode()):
                self._met[u.name] = u.met
            for said in u.take():
                if said.port == "state" and said.what == SAID:
                    self._errors[u.machine] = json.loads(said.value)["error"]
        why = self._errors.get("", "") if any(not u.machine for u in here) else ""
        found: dict[str, object] = {f"{self.kind}:{unit_name(u.unit, u.machine)}": u for u in self.hub.units(self.kind)
                                    if self.afar or not u.machine}
        if why and not found:
            raise live.Fault(why)
        return found

    def source(self, sid: str) -> live.LiveSource:
        return live.LiveSource(sid, LinkReader(self.hub.link(sid)), kind=self.kind, clock=self.clock)

    def forget(self) -> None:
        for u in self._lookers():
            u.say("settings", b'{"open": false}')
        self._met.clear()
