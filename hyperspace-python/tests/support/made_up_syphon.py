"""A Mac made up, as Syphon's program and the engine see one: servers that draw into surfaces, the
clients the program connects to them, and the calls on a surface (`media.iosurface.Calls`)."""

from __future__ import annotations

import contextlib
import itertools
import sys
from types import SimpleNamespace as NS

import numpy as np

from hyperspace import feedsource, sources
from hyperspace.media import iosurface, syphonlist
from tools.local_source import WHOSE, Wire


class Said(Wire):
    over = False

    def close(self):
        self.over = True


class Hub(sources.Hub):
    """What the program `program` declares and says, brought by `pump`."""

    def __init__(self, program):
        super().__init__()
        self.wires, self.program = {}, program
        self.running = program(self.make)

    def make(self, name):
        self.wires[name] = wire = Said()
        wire.source = NS(step=lambda: None)
        return wire

    def pump(self):
        for name, wire in self.wires.items():
            link = self.link(name)
            link.stands(WHOSE, sources.Standing(name, not wire.over, tuple(wire.ports)), wire)
            said, wire.said = wire.said, []
            link.hear(WHOSE, said)

    def cut(self):
        for wire in self.wires.values():
            wire.over = True
        self.running = None
        self.pump()

    def again(self):
        self.running = self.program(self.make)


class Server:
    def __init__(self, mac: Mac, name: str, app: str, size: tuple[int, int]):
        self.mac, self.uuid, self.alive = mac, f"u{next(mac.numbers)}", True
        self.desc = NS(uuid=self.uuid, name=name, app_name=app)
        self.clients: list[Client] = []
        self.drawn = 0
        self.resize(size)

    @property
    def memory(self) -> np.ndarray:
        return self.mac.surfaces[self.surface]

    def resize(self, size: tuple[int, int]) -> None:
        self.surface = next(self.mac.numbers)
        self.mac.surfaces[self.surface] = np.zeros((size[1], size[0], 4), np.uint8)
        self.mac.seeds[self.surface] = 0
        self.draw()

    def draw(self, signal: bool = True) -> None:
        self.drawn += 1
        self.mac.seeds[self.surface] += 1
        for c in self.clients if signal else ():
            c.heard(c)

    def retire(self) -> None:
        self.alive = False
        self.mac.servers.remove(self)
        self.mac.say()

    def killed(self) -> None:
        """It never retires: its port alone is gone."""
        self.alive = False


class Client:
    def __init__(self, mac: Mac, desc: NS, new_frame_handler):
        self.server = next(s for s in mac.servers if s.desc is desc)
        self.heard, self.seen, self.stopped = new_frame_handler, 0, False
        self.server.clients.append(self)
        mac.clients.append(self)

    @property
    def is_valid(self) -> bool:
        return not self.stopped and self.server.alive

    @property
    def has_new_frame(self) -> bool:
        return self.seen != self.server.drawn

    @property
    def new_frame_image(self) -> NS:
        self.seen = self.server.drawn
        return NS(iosurface=lambda at=self.server.surface: NS(pointerAsInteger=at))

    def stop(self) -> None:
        self.stopped = True


class Mac:
    """Its surfaces' numbers stand for their pointers. `held` is what the engine holds, `textures` its
    textures, by name, and `broken` how a surface fails it: ``gone``, ``form`` or ``refused``."""

    def __init__(self, monkeypatch):
        self.numbers = itertools.count(1)
        self.servers: list[Server] = []
        self.clients: list[Client] = []
        self.surfaces: dict[int, np.ndarray] = {}
        self.seeds: dict[int, int] = {}
        self.held: list[int] = []
        self.textures: dict[int, int] = {}
        self.broken = ""
        self.pixels_read = 0
        self._told: list = []
        observers = NS(add_observer=lambda _what, heard: self._told.append(heard), close=self._told.clear)
        listed = NS(sharedDirectory=lambda: NS(servers=lambda: [s.desc for s in self.servers]))
        monkeypatch.setitem(sys.modules, "syphon", NS(
            SyphonServerDirectory=lambda: observers, SyphonServerNotification=("changed",),
            SyphonServerDescription=NS(from_native=lambda raw: raw),
            SyphonMetalClient=lambda desc, new_frame_handler: Client(self, desc, new_frame_handler)))
        monkeypatch.setitem(sys.modules, "objc", NS(
            lookUpClass=lambda _name: listed, autorelease_pool=contextlib.nullcontext))
        monkeypatch.setattr(syphonlist, "_port_lookup",
                            lambda: lambda uuid: any(s.uuid == uuid and s.alive for s in self.servers))
        monkeypatch.setattr(feedsource, "run_loop", lambda: None)
        monkeypatch.setattr(iosurface, "calls", lambda: self)

    def server(self, name: str, app: str, size: tuple[int, int] = (64, 32)) -> Server:
        self.servers.append(Server(self, name, app, size))
        self.say()
        return self.servers[-1]

    def say(self) -> None:
        for heard in list(self._told):
            heard(None)

    # ---- the calls on a surface ----

    def look_up(self, number: int) -> int | None:
        if self.broken == "gone":
            return None
        self.held.append(number)
        return number

    def let_go(self, surface: int) -> None:
        self.held.remove(surface)

    def number(self, surface: int) -> int:
        return surface

    def size(self, surface: int) -> tuple[int, int]:
        h, w = self.surfaces[surface].shape[:2]
        return w, h

    def form(self, _surface: int) -> int:
        return 0 if self.broken == "form" else iosurface.BGRA

    def seed(self, surface: int) -> int:
        return self.seeds[surface]

    def texture(self, surface: int) -> int:
        if self.broken == "refused":
            raise RuntimeError("CGLTexImageIOSurface2D: error 10008")
        name = next(self.numbers)
        self.textures[name] = surface
        return name

    def delete(self, texture: int) -> None:
        del self.textures[texture]

    def pixels(self, surface: int) -> np.ndarray:
        self.pixels_read += 1
        return self.surfaces[surface].copy()
