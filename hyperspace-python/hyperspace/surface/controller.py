"""A controller's hand on the engine: what a desk, a pad, the hands or an OSC sender does to the
params, every write of it a command landed by the control API (`Surface.land`) in the ``controller``
role. What reads the hardware says what was done (`sources`); the device's own module says what that
means by its rows; and this is the one way from there to a param, a trigger or an armed Learn.

Nothing here knows a device."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..params import Param
from ..routing import held_by, let_go, move
from .clients import CONTROLLER
from .commands import Batch, Command
from .engine import Surface


class Bare:
    """The deck of a controller with no meta controller (a test's, a tool's): what a command reads
    of one. Each is a value or a call that gives it."""

    router = undo = clock = loaded_patch = None

    def __init__(self, reg: Any, table: Any = None, learn: Any = None):
        self._of = (reg, table, learn)

    def _at(self, i: int) -> Any:
        got = self._of[i]
        return got() if callable(got) else got

    reg = property(lambda self: self._at(0))
    table = property(lambda self: self._at(1))
    learn = property(lambda self: self._at(2))


class Hand:
    """One controller's session. `surface` is a call that gives the app's surface, or None while there
    is none; then, and with no `surface`, it has one of its own over `bare`. `said` is why the last
    command was refused, in words."""

    def __init__(self, name: str, surface: Callable[[], Any] | None = None, bare: Any = None):
        self.name, self.bare = name, bare if bare is not None else Bare(None)
        self._surface = surface
        self._client: tuple[Any, Any] | None = None
        self.said = ""

    def _session(self) -> tuple[Any, Any]:
        surface = self._surface() if self._surface is not None else None
        had = self._client
        if had is not None and (surface is None or had[0] is surface):
            return had
        surface = surface if surface is not None else Surface(deck=self.bare)
        self._client = surface, surface.hello(self.name, CONTROLLER)
        return self._client

    def do(self, verb: str, pid: str, deck: Any = None, **args: Any) -> dict[str, Any] | None:
        """`verb` on `pid` of `deck` (None: the surface's own): what it landed on, or None, refused."""
        surface, client = self._session()
        client.pointer = None if deck is None else _At(deck)
        got = self._land(surface, client, (Command(verb, pid, args),))
        return got[0] if got else None

    def _land(self, surface: Any, client: Any, commands: tuple[Command, ...]) -> list[dict[str, Any]] | None:
        reply = surface.land(Batch(client.id, commands), client)
        if reply.ok:
            return list(reply.results)
        self.said = reply.refusal.words
        return None

    def on(self, deck: Any) -> On:
        """This hand, kept to `deck`."""
        return On(self, deck)

    def move(self, p: Param, op: str, value: float = 1, deck: Any = None) -> None:
        """What a button's `op` does to `p` (`routing.move`)."""
        made = move(p, op, value)
        if made is not None:
            self.do(made[0], p.id, deck, **made[1])

    def press(self, p: Param, source: str, down: bool, deck: Any = None) -> None:
        """A `momentary` row's press or release (`routing.held_by`). Who records a press owes
        `let_go` when its source can no longer release."""
        on = held_by(p, source, down)
        if on is not None:
            self.do("set", p.id, deck, on=on)

    def let_go(self, reg: Any, lost: Callable[[str], bool], deck: Any = None) -> None:
        """Every press on `reg` whose source is `lost` forgotten, and what nothing holds any more off."""
        for p in let_go(reg, lost):
            self.do("set", p.id, deck, on=False)

    def nudge(self, *moves: tuple[Param, float], deck: Any = None) -> None:
        """Each param moved by so much in its own units, as one batch."""
        commands = tuple(Command("nudge", p.id, {"value": float(by)}) for p, by in moves if by)
        if commands:
            surface, client = self._session()
            client.pointer = None if deck is None else _At(deck)
            self._land(surface, client, commands)

    def bye(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            client[0].bye(client[1].id)


class On:
    """A `Hand` that stays on one deck."""

    def __init__(self, hand: Hand, deck: Any):
        self.hand, self.deck = hand, deck

    def to(self, deck: Any) -> On:
        """The same hand on another deck."""
        return On(self.hand, deck)

    def do(self, verb: str, pid: str, **args: Any) -> dict[str, Any] | None:
        return self.hand.do(verb, pid, self.deck, **args)

    def move(self, p: Param, op: str, value: float = 1) -> None:
        self.hand.move(p, op, value, self.deck)

    def press(self, p: Param, source: str, down: bool) -> None:
        self.hand.press(p, source, down, self.deck)

    def let_go(self, reg: Any, lost: Callable[[str], bool]) -> None:
        self.hand.let_go(reg, lost, self.deck)

    def nudge(self, *moves: tuple[Param, float]) -> None:
        self.hand.nudge(*moves, deck=self.deck)


class _At:
    """A pointer to one deck."""

    def __init__(self, deck: Any):
        self.deck = deck


class Door:
    """An armed Learn as a device sees it: everything of it to read, and its completion a command.
    `learn` is the deck's (`learn.Learn`), and `deck` where that is (None: known by the Learn alone)."""

    def __init__(self, hand: Hand, learn: Any, deck: Any = None):
        self._hand, self._learn = hand, learn
        self._deck = deck if deck is not None else Bare(getattr(learn, "reg", None), getattr(learn, "table", None), learn)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._learn, name)

    def _complete(self, source: str, **args: Any) -> None:
        if self._hand.do("complete", "", self._deck, source=source, **args) is None:
            self._learn.refuse(self._hand.said)

    def land_button(self, source: str) -> None:
        """`Learn.learn_pad_button`."""
        self._complete(source, how="button")

    def land_lane(self, source: str, when: str | None = None, *, centred: bool = False, depth: float | None = None,
                  fader: bool = False) -> None:
        """`Learn.learn_source`."""
        more = {k: v for k, v in (("when", when), ("depth", depth), ("fader", fader or None)) if v is not None}
        self._complete(source, how="lane", centred=centred, **more)
