"""The panel's client as a client in another process would be: every call
it makes into the control API, and every answer, put through the wire's
JSON (`surface.wire.codec`) on the way.

`Encoded` stands in for a `Surface` and `EncodedDevice` for a
`ClientsDevice`. A call's arguments are encoded and decoded before the
surface sees them, and its answer before the panel does: a `Batch` as its
`to_json` and read back with `from_json`, a `Reply` and a `Refusal` the same
way, anything else as the JSON the server would send. The client's session
(a `Client`) is not sent: over the wire the connection is the session.
What JSON has no form for (`codec.unfit`: a set, a dataclass, an enum
member, a callable, a key that is not words) fails the call, naming the
call and where in it.

A read of an attribute that is no call fails: a client in another process
can only ask. A test that reaches the engine itself reads `inner(api)`; one
that writes an attribute (a spy) writes the surface's. `EXEMPT` names the calls that cannot cross yet, each with the
DEBT entry that says so; they reach the surface as they are.

`install(monkeypatch)` makes every `PanelClient` built while it holds speak
through these (`tests/panel/conftest.py`, under ``HYPERSPACE_ENCODED``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from hyperspace import ui_client
from hyperspace.surface import Batch, Client, Refusal, Reply
from hyperspace.surface.wire import codec

ENV = "HYPERSPACE_ENCODED"

# call → the DEBT entry that says why it cannot cross the wire yet
EXEMPT = {
    "hello": "panel-hello-in-process",
    "graph": "graph-read-dataclasses",
}


class Unfit(TypeError):
    """A call or its answer holds what JSON cannot carry."""


class Traffic:
    """The bytes the encoded calls carried, both ways, and how many calls."""

    def __init__(self) -> None:
        self.bytes = 0
        self.calls = 0
        self.by: dict[str, int] = {}

    def add(self, name: str, n: int) -> None:
        self.bytes += n
        self.by[name] = self.by.get(name, 0) + n


def crossed(x: Any, where: str, traffic: Traffic | None = None, name: str = "") -> Any:
    """`x` as the other side of the wire reads it."""
    if isinstance(x, Batch):
        doc = x.to_json()
        got = Batch.from_json(_through(doc, where, traffic, name))
        if isinstance(got, Refusal):
            raise Unfit(f"{where}: the batch does not read back: {got.words}")
        return got
    if isinstance(x, Reply):
        return Reply.from_json(_through(x.to_json(), where, traffic, name))
    if isinstance(x, Refusal):
        return Refusal.from_json(_through(x.to_json(), where, traffic, name))
    return _through(x, where, traffic, name)


def _through(doc: Any, where: str, traffic: Traffic | None, name: str) -> Any:
    bad = codec.unfit(doc)
    if bad is not None:
        raise Unfit(f"{where}: JSON cannot carry {bad}")
    data = codec.encode(doc)
    if traffic is not None:
        traffic.add(name, len(data))
    return codec.decode(data)


class Encoded:
    """A `Surface` reached as over the wire (see the module)."""

    def __init__(self, api: Any, traffic: Traffic | None = None):
        self.__dict__["_api"] = api
        self.__dict__["traffic"] = traffic if traffic is not None else Traffic()

    def __getattr__(self, name: str) -> Any:
        got = getattr(self._api, name)
        if name in EXEMPT:
            return got
        if not callable(got):
            raise Unfit(f"Surface.{name} is no call: a client in another process cannot read it")
        return lambda *args, **kwargs: self._call(name, got, args, kwargs)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._api, name, value)     # a test changing the engine's side (a spy)

    def _call(self, name: str, fn: Callable[..., Any], args: tuple, kwargs: dict[str, Any]) -> Any:
        t = self.traffic
        t.calls += 1
        sent = [a if isinstance(a, Client) else crossed(a, f"Surface.{name} argument {i}", t, name)
                for i, a in enumerate(args)]
        named = {k: v if isinstance(v, Client) else crossed(v, f"Surface.{name} argument {k}", t, name)
                 for k, v in kwargs.items()}
        return crossed(fn(*sent, **named), f"Surface.{name}'s answer", t, name)


class EncodedDevice:
    """A `ClientsDevice` reached as over the wire: a batch sent, its reply
    and a refusal read back (see the module). `poll` is the engine's frame,
    which the test stands in for, and passes as it is."""

    def __init__(self, device: Any, traffic: Traffic):
        self.device, self.traffic = device, traffic

    def send(self, by: Client, batch: Batch, answer: Callable[[Reply], object] | None = None) -> Any:
        t = self.traffic
        t.calls += 1
        heard = None if answer is None else (
            lambda r: answer(crossed(r, "a batch's reply", t, "reply")))
        got = self.device.send(by, crossed(batch, "a batch", t, "batch"), heard)
        return None if got is None else crossed(got, "a batch's refusal", t, "batch")

    def poll(self, dt: float, now: float) -> None:
        self.device.poll(dt, now)


def inner(api: Any) -> Any:
    """The `Surface` itself behind `api`, for a test that reads the engine's side."""
    return api._api if isinstance(api, Encoded) else api


def install(monkeypatch: Any) -> None:
    """Every `PanelClient` built while `monkeypatch` holds speaks through
    `Encoded` and `EncodedDevice`."""
    made = ui_client.PanelClient.__init__

    def init(self: Any, api: Any, device: Any, *args: Any, **kwargs: Any) -> None:
        if not isinstance(api, Encoded):
            traffic = Traffic()
            api, device = Encoded(api, traffic), EncodedDevice(device, traffic)
        made(self, api, device, *args, **kwargs)

    monkeypatch.setattr(ui_client.PanelClient, "__init__", init)
