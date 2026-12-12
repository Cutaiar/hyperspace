"""GRAPH's cables as a client edits them: the edit layer's verbs on a cable,
named by the pins it runs between or by the id of the client's last graph
read (`Surface.graph`), and what the page asks before a drop.

The verbs (`commands.CABLE_VERBS`), each a batch of its own, in the
``panel`` role alone:

- ``connect`` (`graphview.Edit.connect`): a cable from pin ``from`` to pin
  `id`, either order. Refused in the edit layer's words while it is held
  (`Edit.refusal`). Onto a param a performer holds, or from a pair whose
  poles have rows (`Edit.connect_asks`), it lands nothing and asks
  (`questions.route_question`, `route_pair_question`): *replace* lands the
  row through `replace_owner`, re-pointed where the cable's end was moved;
  a pair's answer lands it through `learn.settle_pair`. ``named``: an idle
  macro at ``from`` is named first (`Edit.show_macro`), in the same step.
  ``new`` (a bank's scheme) in place of ``from``: a new voice of that bank
  (`Edit.add_voice`) is the source, added in the same step; onto a param a
  performer holds it is added, and the cable asks.
- ``disconnect`` (`Edit.disconnect`): cable `id` taken out.
- ``insert_modifier`` (`Edit.insert_modifier`): a modifier of ``kind`` (a
  new one) or modifier ``kind`` (by its id) into route or input cable `id`.
- ``put_onto`` (`Edit.place_node`): picture node ``node`` onto picture cable
  `id`, its picture into ``inlet`` where it has several.
- ``depth`` (`Edit.set_depth`): field cable `id` into a knob at ``depth``.

A picture cable's verb lands the graph section as a graph verb does: its
step carries the section, and it waits while a step is held on the deck. A
value cable's is a step on the deck's stack, landing in a held one.

The reads: `onto_refusals(surface, by, deck)`, the picture cables no node may be dropped
onto, with why (`graphview.onto_refusal`); `land_choices(surface, by,
fixed, nid)`, the pins of node `nid` a drag from pin `fixed` could land on,
each with why `connect` would refuse it.

The edit layer works on its own view of the deck (`graphread.live`), the
one the client's copy was made from, so a cable's id names the same cable
on both sides.

Imports `graphview`, `learn`, `routing` and the questions; the surface, its
client and its deck are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import graphmodel, graphview, undo
from ..learn import META_UNDO, PairAsk
from ..routing import PAIR_SCHEME, Binding, row_words
from . import graphread
from .commands import Command, finite
from .questions import RouteAsk, deck_table, route_pair_question, route_question
from .refusal import BAD_VALUE, BUSY, NO_NODE, REFUSED, WOULD_ASK, Refusal

Landing = Callable[[], dict[str, Any]]


def edit_of(surface: Any, by: Any, deck: Any) -> graphview.Edit | None:
    """The edit layer's `Edit` on `deck` for client `by`: its table,
    registry and router, its own view (`graphread.live`), the loaded
    patch's graph section and the renderer's last graph, the desk's names
    where its table is the APC40's. Its undo step is the batch's: it
    pushes none. None while the deck has no router."""
    view = graphread.live(surface, by, deck)
    router = getattr(deck, "router", None)
    if view is None or router is None:
        return None
    table = router.table
    profile = None
    if getattr(table, "profile", None) == "apc40":
        from .. import apc40 as profile
    lp = getattr(deck, "loaded_patch", None)
    e = graphview.Edit(table, deck.reg, router, view, profile,
                       graph=getattr(lp, "graph", None),
                       render=getattr(getattr(deck, "renderer", None), "_graph", None))
    e.loaded_patch = lp
    e.show = getattr(getattr(lp, "lib", None), "install", None)
    slots = surface.outputs if surface.outputs is not None else getattr(deck, "outputs", None)
    e.slots = slots or ()
    return e


def _edit(surface: Any, by: Any, deck: Any) -> graphview.Edit:
    """`edit_of` where a landing needs one: its check found one, so none
    now means the deck lost its router in between, said as a raise."""
    e = edit_of(surface, by, deck)
    if e is None or e.view is None:
        raise RuntimeError(f"{surface.words(deck)} has no binding table")
    return e


def _cable(e: graphview.Edit, cid: str) -> Any:
    return next((c for c in e.view.cables if c.id == cid), None) if e.view is not None else None


def _held(surface: Any, deck: Any) -> Refusal | None:
    """A picture cable's verb waits while a step is held on the deck: its
    own step must carry the section."""
    stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
    if stack is not None and stack.keeping:
        return Refusal(BUSY, f"a change is held on {surface.words(deck)} (a drag, a chase); "
                             "the graph's verbs wait until it is let go")
    return None


def _picture(c: Any) -> bool:
    return c.kind == "render" or c.type in graphview.RENDER_TYPES


def check(surface: Any, by: Any, deck: Any, cmd: Command) -> Landing | Refusal:
    """`cmd`, one of the cable verbs from client `by`, checked on `deck`:
    its landing, or why not, nothing changed."""
    e = edit_of(surface, by, deck)
    if e is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no binding table")
    if cmd.verb == "connect":
        return _connect(surface, by, deck, e, cmd)
    c = _cable(e, cmd.id)
    if c is None:
        return Refusal(NO_NODE, f"no cable {cmd.id} on {surface.words(deck)}")
    picture = _picture(c)
    if picture and (why := _held(surface, deck)) is not None:
        return why
    if cmd.verb == "disconnect":
        if picture:
            e.dry = True
            why = e.disconnect(c)
            e.dry = False
        else:
            why = e.disconnect_refusal(c)
        run: Callable[[graphview.Edit], Any] = lambda e: e.disconnect(_cable(e, cmd.id))
    elif cmd.verb == "insert_modifier":
        kind = cmd.args["kind"]
        why = e.insert_refusal(c, kind)
        run = lambda e: e.insert_modifier(_cable(e, cmd.id), kind)
    elif cmd.verb == "put_onto":
        node, inlet = cmd.args["node"], cmd.args.get("inlet")
        e.dry = True
        why = (e.place_node(c, node, inlet) if picture
               else graphmodel.PICTURE_ON_VALUE.format(node=node))
        e.dry = False
        run = lambda e: e.place_node(_cable(e, cmd.id), node, inlet)
    else:
        depth = cmd.args["depth"]
        if not finite(depth):
            return Refusal(BAD_VALUE, f"depth {cmd.id} takes depth as a number, not {depth!r}")
        if not picture or not hasattr(c.ref, "dst"):
            return Refusal(REFUSED, f"{cmd.id} is no field cable into a knob")
        e.dry = True
        why = e.set_depth(c.ref, float(depth))
        e.dry = False
        run = lambda e: e.set_depth(_cable(e, cmd.id).ref, float(depth))
    if why:
        return Refusal(REFUSED, str(why))
    return _landing(surface, by, deck, cmd, run, picture)


def _landing(surface: Any, by: Any, deck: Any, cmd: Command,
             run: Callable[[graphview.Edit], Any], picture: bool) -> Landing:
    """The landing that runs `run` on a fresh `Edit`: what it said (a
    picture's edit, its words; a pair's step row, the meta controller's,
    where its undo is: `note`), or a question where it asked after all; a
    refusal raised."""
    def land() -> dict[str, Any]:
        e = _edit(surface, by, deck)
        res = run(e)
        if isinstance(res, (graphview.Ask, PairAsk)):
            return _asked(surface, by, deck, cmd, res)
        if isinstance(res, str) and res:
            raise RuntimeError(res)
        out = {"verb": cmd.verb, "id": cmd.id, "said": e.said, "epoch": surface.epoch_of(deck)}
        if isinstance(res, Binding) and res.scheme == PAIR_SCHEME and res.op == "step":
            out["note"] = f"{row_words(res)} → {res.target}; {META_UNDO}"
        return out
    land.stack = "graph" if picture else "deck"     # type: ignore[attr-defined]
    return land


def _asked(surface: Any, by: Any, deck: Any, cmd: Command, res: Any) -> dict[str, Any]:
    """The edit layer's question (`Ask`, `PairAsk`) held by the engine as a
    route's: answered by any panel (``answer``), its undo step the answer's."""
    if isinstance(res, graphview.Ask):
        ask = RouteAsk(deck_table(deck), res.new, res.old, res.target)
        q = surface.asked.ask(surface, lambda qid: route_question(qid, deck, ask, by.id))
    else:
        q = surface.asked.ask(surface, lambda qid: route_pair_question(qid, deck, res, by.id))
    return {"verb": cmd.verb, "id": cmd.id, "question": q.id, "said": " ".join(q.words)}


def _voice(surface: Any, by: Any, deck: Any, e: graphview.Edit, cmd: Command) -> Landing | Refusal:
    """``connect`` from a new voice of bank ``new`` into pin `id`."""
    scheme, b = cmd.args["new"], cmd.id
    why = e.voice_refusal(scheme)
    if why is None:         # the cable as any voice of the bank would make it (none is on it yet)
        why = e.refusal(f"out:{deck.router.address(scheme, 0)}", b)
        why = None if why == graphview.ALREADY else why
    if why is not None:
        return Refusal(REFUSED, str(why))
    pid = b.partition(":")[2]
    if getattr(by, "refuse_questions", False) and deck.router.table.owner(pid) is not None:
        return Refusal(WOULD_ASK, f"{pid} is performed already: a new voice into it asks a person "
                                  "first; this client asked to be refused instead")

    def land() -> dict[str, Any]:
        e = _edit(surface, by, deck)
        nid = e.add_voice(scheme)
        if isinstance(nid, graphview.Refusal):
            raise RuntimeError(nid)  # noqa: TRY004
        k = int(nid.rpartition(".")[2])
        e = _edit(surface, by, deck)            # its view has the new voice's pin
        res = e.connect(f"out:{deck.router.address(scheme, k - 1)}", b)
        if isinstance(res, (graphview.Ask, PairAsk)):
            out = _asked(surface, by, deck, cmd, res)
        elif isinstance(res, str) and res:
            raise RuntimeError(res)
        else:
            out = {"verb": cmd.verb, "id": b, "said": e.said, "epoch": surface.epoch_of(deck)}
        return {**out, "node": nid}
    land.stack = "deck"     # type: ignore[attr-defined]
    return land


def _connect(surface: Any, by: Any, deck: Any, e: graphview.Edit, cmd: Command) -> Landing | Refusal:
    if "new" in cmd.args:
        return _voice(surface, by, deck, e, cmd)
    a, b = str(cmd.args["from"]), cmd.id
    named = cmd.args.get("named", False)
    if not isinstance(named, bool):
        return Refusal(BAD_VALUE, f"connect {b} takes named as true or false, not {named!r}")
    picture = e.is_render(a, b)
    if picture and (why := _held(surface, deck)) is not None:
        return why
    why = e.refusal(a, b)
    if why:
        return Refusal(REFUSED, str(why))
    src = e.ordered(a, b)[0]

    def run(e: graphview.Edit) -> Any:
        if named and graphview.pin_kind(src) == "bus":
            mid = src.partition(":")[2]
            m = deck.router.table.macros.get(mid)
            if m is None or m.empty:
                e.show_macro(mid)
        return e.connect(a, b)

    if not picture and e.connect_asks(a, b):
        if getattr(by, "refuse_questions", False):
            return Refusal(WOULD_ASK, f"a cable from {a} into {b} asks a person first (a param "
                                      "has one performer); this client asked to be refused "
                                      "instead")

        def ask() -> dict[str, Any]:
            res = _edit(surface, by, deck).connect(a, b)
            if not isinstance(res, (graphview.Ask, PairAsk)):
                raise RuntimeError(f"connect {b} landed where it was to ask")  # noqa: TRY004
            return _asked(surface, by, deck, cmd, res)
        ask.asks = True     # type: ignore[attr-defined]
        return ask
    return _landing(surface, by, deck, cmd, run, picture)


def onto_refusals(surface: Any, by: Any, deck: Any) -> dict[str, str]:
    """The picture cables of client `by`'s last graph read no node may be
    dropped onto, by id, with why (`graphview.onto_refusal`: the meta
    controller's bus, no picture cable)."""
    e = edit_of(surface, by, deck)
    if e is None or e.view is None:
        return {}
    out = {}
    for c in e.view.cables:
        if c.kind == "render":
            why = graphview.onto_refusal(e, c)
            if why is not None:
                out[c.id] = why
    return out


def land_choices(surface: Any, by: Any, deck: Any, fixed: str,
                 nid: str) -> list[tuple[str, str, str, str | None]]:
    """The pins of node `nid` a drag from pin `fixed` let go on its stub
    could land on, as (pin, label, port group, why ``connect`` would refuse
    it: None when it would land or ask) (`graphview.land_choices`)."""
    e = edit_of(surface, by, deck)
    if e is None or e.view is None:
        return []
    held = _held(surface, deck)
    return [(pin, label, group, held.words if held is not None and e.is_render(fixed, pin) else why)
            for pin, label, group, why in graphview.land_choices(e.view, e, fixed, nid)]
