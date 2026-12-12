"""Learn's verbs, as a client in the ``panel`` role sends them: arming a
param for the next gesture, letting it go, taking what is bound to it off,
sending it out on a sink port, and putting the picked desk control on it.

Each is a batch of its own and lands through the deck's `learn.Learn` by
its own call, so each keeps the Learn's rules and words:

- ``arm`` (`Learn.arm`): `id` waits for the next gesture; ``want``, one of
  `Learn.wants` or a device's own (`learn.only_want`), says what may
  complete it, none: anything. Arming forgets a held question, as the panel's
  own arm does. No undo step.
- ``disarm`` (`Learn.arm(None)`), named by no id: the armed learn lets go.
- ``unbind`` (`Learn.unbind`): what is bound to `id` in the loaded patch, its
  desk rows unless ``desk`` is false and its routes unless ``routes`` is;
  one undo step, the Learn's own (DEBT: learn-steps-unlabelled), named in
  `row_name`'s words. A meta row
  is never taken off: with nothing else to take, it is refused in the
  Learn's words.
- ``sink`` (`Learn.learn_sink`): `id` sent out on ``port``
  (``<role>:<channel>``), the meta controller's row, written at once, no
  undo step.
- ``map`` (`Learn.map_picked`): the picked desk control takes `id`, one undo
  step, the Learn's own; refused while no control is picked.

A deck with no Learn refuses them all. What a verb said (`Learn.last`) is
its result's ``said``, and a Learn that refused it once it landed
(`Learn.refused`: a meta row, a port that is no sink's) says ``refused``
there, nothing having changed.

Imports `apc40`; the Learn is duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import apc40
from .commands import Command
from .read import real
from .refusal import BAD_VALUE, NO_LEARN, NO_PARAM, Refusal

VERBS = ("arm", "disarm", "unbind", "sink", "map")


def row_name(b: Any, table: Any, router: Any) -> str:
    """A row in the words the menu and Learn's messages use: a desk row by
    its control ("K1 (track knob 1)": the glyph, then Akai's name, on an
    APC40's table), a route as its router describes it ("R height
    positions")."""
    if b.is_midi:
        named = apc40.named(b.source) if getattr(table, "profile", None) == "apc40" else None
        return named or b.describe()
    return router.describe(b) if router is not None else b.describe()


def _flag(cmd: Command, key: str) -> bool | Refusal:
    v = cmd.args.get(key, True)
    if not isinstance(v, bool):
        return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes {key} as true or false, not {v!r}")
    return v


def check(deck: Any, cmd: Command, words: str) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, one of `VERBS`, checked on `deck` (`words` the deck as the panel
    says it): its landing, or why not."""
    lrn = getattr(deck, "learn", None)
    if lrn is None:
        return Refusal(NO_LEARN, f"{words} has no learn")
    if cmd.verb == "disarm":
        return lambda: (lrn.arm(None), _said(lrn, cmd))[1]
    reg = deck.reg
    p = reg.get(cmd.id)
    if p is None:
        return Refusal(NO_PARAM, f"there is no param {cmd.id} on {words}")
    if cmd.verb == "arm":
        want = cmd.args.get("want")
        if want is not None and want not in lrn.wants() and lrn._only_device(want) is None:
            return Refusal(BAD_VALUE, f"nothing here completes a learn of {want!r}: "
                                      f"{', '.join(lrn.wants()) or 'no source'} can")
        return lambda: (lrn.arm(cmd.id, want), _said(lrn, cmd, want=want))[1]
    if cmd.verb == "unbind":
        desk, routes = _flag(cmd, "desk"), _flag(cmd, "routes")
        if isinstance(desk, Refusal):
            return desk
        if isinstance(routes, Refusal):
            return routes
        ids = tuple(dict.fromkeys((cmd.id, real(reg, p).id)))   # an alias and its band
        router = getattr(deck, "router", None)
        table = getattr(router, "table", None) or lrn.table       # the table the menu names from

        def unbind() -> dict[str, Any]:
            gone = lrn.unbind(ids, desk=desk, routes=routes,
                              name=lambda b: row_name(b, table, router))
            return _said(lrn, cmd, removed=len(gone))
        return unbind
    if cmd.verb == "sink":
        port = cmd.args["port"]
        return lambda: (lrn.learn_sink(cmd.id, port), _said(lrn, cmd, port=port))[1]
    if getattr(lrn, "control", None) is None:
        return Refusal(NO_LEARN, "no desk control is picked: pick one first")
    return lambda: (lrn.map_picked(cmd.id, apc40), _said(lrn, cmd))[1]


def _said(lrn: Any, cmd: Command, **more: Any) -> dict[str, Any]:
    out = {"verb": cmd.verb, "id": cmd.id, "said": getattr(lrn, "last", "") or "", **more}
    if getattr(lrn, "refused", False):
        out["refused"] = True
    return out

