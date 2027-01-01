"""An OSC sender as the engine hears it: what the program that holds its port (`oscsource`) says.

Imports `channelnative` and `sources`."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from typing import Any

from .channelnative import MOVED, SAID, TURNED
from .sources import Hub

IN = "osc:in"


def number(args: Iterable[Any]) -> float | None:
    """The first number among a message's arguments (a bool is not one), or None."""
    for a in args:
        if isinstance(a, int | float) and not isinstance(a, bool) and math.isfinite(a):
            return float(a)
    return None


class Listener:
    """Listens at `host`:`port` for the device `who`, from now until `close`. `port` is the one held
    once the program says it, `error` why it holds none, `bad` the datagrams that were not OSC."""

    def __init__(self, hub: Hub, who: str, host: str, port: int, axes: list[str]):
        self.who, self.host, self.port, self.axes = who, host, port, list(axes)
        self.error, self.bad = "", 0
        self._asked = {"who": who, "open": True, "host": host, "port": port, "axes": self.axes}
        self._door, self._link = hub.link(IN), hub.link(f"osc:{who}")
        self._met = 0
        self.ask()

    def ask(self) -> None:
        """Have the program hold the port, if it is there and has not been asked."""
        if self._door.open and self._door.met != self._met and self._door.say(
                "settings", json.dumps(self._asked).encode()):
            self._met = self._door.met

    def read(self) -> tuple[list[tuple[str, list[Any]]], bool]:
        """Every message that has come since, in order, as (address, arguments), an axis's only its
        newest where it moved faster than this is asked; and whether anything came at all."""
        self.ask()
        out: list[tuple[str, list[Any]]] = []
        came = False
        for said in self._link.take():
            if said.port == "state" and said.what == SAID:
                m = json.loads(said.value)
                self.error, self.bad = m["error"], m["bad"]
                self.port = m["port"] or self.port
            elif said.port == "sent" and said.what == SAID:
                address, args = json.loads(said.value)
                out.append((address, args))
            elif said.port in self.axes and said.what == MOVED:
                out.append((said.port, list(said.value)))
            elif said.port == "alive" and said.what == TURNED:
                came = True
        return out, came or bool(out)

    def close(self) -> None:
        self._door.say("settings", json.dumps({"who": self.who, "open": False}).encode())
        self._link.take()
