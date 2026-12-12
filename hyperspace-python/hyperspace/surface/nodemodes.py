"""Node mode as a client in the ``panel`` role reads and drives it: the
controllers a patch can point at a node, and the verbs that point one there
and take it off.

**Read** (`read`), as data, None on a deck with no node desk
(`node_desk.NodeDesk`, which `node_desk.install` puts on each deck's table):

- ``node``: the node asked about; ``pointable``: whether node mode may point
  at it at all (`NodeDesk.pointable`);
- ``controllers``, empty when it is not pointable, else every controller
  the patch can point (`NodeDesk.held`: a player's first desk, then its first
  pad), in the desk's order, each its ``role``, its ``kind`` (``midi`` or
  ``gamepad``), its ``player``, the ``node`` it is on here (None: none),
  whether its player's pointer is on this deck (``on_here``), why it may not
  enter node mode on the node asked about (``refusal``, None: it may), and,
  while it is on that node, its ``map`` in words (each row as "<control> →
  <what it moves>" in control order, then the params mapped already and what
  did not fit; empty on any other node) and the params its rows hold
  (``targets``).

**Verbs**, each a batch of its own, the ``panel`` role's alone:

- ``enter_node_mode``: controller ``role`` onto node `id` of the deck's
  patch (`NodeDesk.enter`, landing through `LoadedPatch.point_node_mode`),
  its pointer brought to this deck; on another node it moves.
- ``leave_node_mode``: controller `id` off its node here
  (`NodeDesk.leave`, landing through `LoadedPatch.leave_node_mode`). Refused
  when it is on none.

Each is one undo step on the deck's stack, labelled with the client, and
waits while a step is held on the deck, as a graph verb does. A refusal is
the node desk's words; a controller the patch cannot point is refused as an
unknown one.

The deck and its node desk are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import undo
from ..nodemode import NODE_GONE
from .commands import Command
from .refusal import BAD_VALUE, BUSY, NO_NODE, REFUSED, Refusal

VERBS = ("enter_node_mode", "leave_node_mode")
NO_DESK = "{deck} has no node desk: no controller can point at a node here"
NO_SUCH = "no controller {role} can point at a node of this patch"
ON_NONE = "{role} is on no node here"
HELD = "a change is held on {deck} (a drag, a chase); node mode waits until it is let go"

Landing = Callable[[], dict[str, Any]]


def desk_of(deck: Any) -> Any:
    """`deck`'s node desk, None for none."""
    return getattr(getattr(deck, "table", None), "node_desk", None)


def read(deck: Any, node: str) -> dict[str, Any] | None:
    """Node mode on `node` of `deck`'s patch (see the module)."""
    nd = desk_of(deck)
    if nd is None:
        return None
    pointable = bool(nd.pointable(node))
    return {"node": node, "pointable": pointable,
            "controllers": [_controller(nd, h, node) for h in nd.held()] if pointable else []}


def _controller(nd: Any, h: Any, node: str) -> dict[str, Any]:
    here = h.node == node
    return {"role": h.role, "kind": h.kind, "player": h.player, "node": h.node,
            "on_here": h.on_here, "refusal": nd.refusal(h.role, node),
            "map": _map(nd, h, node) if here else [],
            "targets": [b.target for b in h.rows] if here else []}


def _map(nd: Any, h: Any, node: str) -> list[str]:
    out = [f"{nd.control_word(h.role, b)} → {b.words}" for b in h.rows]
    if h.fit.kept:
        out.append("mapped already: " + ", ".join(h.fit.kept))
    said = h.fit.too_many(node)
    if said:
        out.append(said)
    return out


def check(deck: Any, cmd: Command, words: str) -> Landing | Refusal:
    """`cmd`, one of `VERBS`, checked against `deck` (named `words`): its
    landing, or why not."""
    nd = desk_of(deck)
    if nd is None:
        return Refusal(REFUSED, NO_DESK.format(deck=words))
    role = cmd.args["role"] if cmd.verb == "enter_node_mode" else cmd.id
    held = {h.role: h for h in nd.held()}
    if role not in held:
        return Refusal(BAD_VALUE, NO_SUCH.format(role=role))
    stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
    if stack is not None and stack.keeping:
        return Refusal(BUSY, HELD.format(deck=words))
    if cmd.verb == "leave_node_mode":
        if held[role].node is None:
            return Refusal(REFUSED, ON_NONE.format(role=role))
        return lambda: (nd.leave(role), {"verb": cmd.verb, "id": role})[1]
    node = cmd.id
    if not deck.loaded_patch.pointable(node):     # (asked afresh: the node desk's answer is kept)
        return Refusal(NO_NODE, NODE_GONE.format(node=node.removeprefix("render:")))
    why = nd.refusal(role, node)
    if why is not None:
        return Refusal(REFUSED, why)

    def land() -> dict[str, Any]:
        said = nd.enter(role, node)
        if said:
            raise RuntimeError(said)
        return {"verb": cmd.verb, "id": node, "role": role}
    return land
