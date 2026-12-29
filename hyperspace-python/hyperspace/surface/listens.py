"""The listening tags and the named inputs they match against, as a client
reads and edits them (`listening` says what each is).

The verbs, the ``panel`` role's alone:

- ``listen``: param `id` listens to ``to`` (`listening.choices`: ``audio``,
  ``audio:bass``, ``tempo`` …) at ``depth``. Its op, and with no depth given
  its depth and feel, are those of a route from a band lane (`learn.row_for`);
  a tempo tag travels as its pulse does, with no feel of its own. On a param
  that listens already it changes only what is given, in the same place in the
  deal. Refused on a param no route may drive.
- ``unlisten``: param `id`'s tag taken off.
- ``pin``: what `id`'s tag matched becomes a route of the patch. The tag stays
  under it, so no other tag's match moves, and taking the route out goes back
  to listening. Refused while a route holds the param or the input has no
  source.
- ``rematch``: the inputs that fill themselves are filled again for this deck
  (`Bindings.rematch`): no edit of the patch, and no undo step.
- ``point_input``: named input `id` reads ``source``, for every patch on this
  Mac; with none it fills itself again. A source is a continuous one no patch
  owns: a patch's own LFO is another thing under the next patch.

All but the last two are a step on the deck's stack; ``point_input`` is one on
the meta controller's.

`read(deck, table, router, sources)` is what the pages draw; `row(table, pid)`
one param's line. The deck and its table are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .. import listening
from ..learn import row_for
from ..modspec import CLOCK_SCHEME
from ..routing import (
    MODULATOR_SCHEMES,
    PAIR_SCHEME,
    base_scheme,
    is_continuous,
    meta_refusal,
)
from .commands import Command, finite
from .refusal import BAD_VALUE, NO_PARAM, REFUSED, Refusal

Landing = Callable[[], dict[str, Any]]

# what the tag on a param is doing: its match runs, a route of the patch holds
# the param, or its input has no source yet
MATCHED, HELD, WAITING = "matched", "held", "waiting"
# the schemes whose lanes are the patch's own
PATCH_SCHEMES = MODULATOR_SCHEMES - {"lane", CLOCK_SCHEME}


def pointable(source: Any) -> bool:
    """Can a named input read `source`? A continuous source no patch owns."""
    if not isinstance(source, str) or not all(source.partition(":")[::2]):
        return False
    scheme = source.partition(":")[0]
    return (is_continuous(scheme) and base_scheme(scheme) != PAIR_SCHEME
            and base_scheme(scheme) not in PATCH_SCHEMES)


def check(deck: Any, table: Any, cmd: Command, words: str) -> Landing | Refusal:
    """`cmd`, one of the listening verbs, checked on `deck` (`words`, the deck
    as the panel says it): its landing, or why not."""
    if cmd.verb == "rematch":
        def rematch() -> dict[str, Any]:
            table.rematch()
            return {"verb": cmd.verb, "id": cmd.id}
        return rematch
    if cmd.verb == "point_input":
        return _point(table, cmd)
    tag = next((t for t in table.tags if t.param == cmd.id), None)
    if cmd.verb == "listen":
        return _listen(deck, table, cmd, tag, words)
    if tag is None:                     # (a tag may outlive its param)
        return Refusal(REFUSED, f"{cmd.id} listens to nothing")
    if cmd.verb == "unlisten":
        def unlisten() -> dict[str, Any]:
            table.set_tags(listening.without(table.tags, cmd.id))
            return {"verb": cmd.verb, "id": cmd.id}
        return unlisten
    if any(b.target == cmd.id for b in table.routes()):
        return Refusal(REFUSED, f"{cmd.id} has a route already")
    b = table.listener(cmd.id)
    if b is None:
        return Refusal(REFUSED, f"{listening.words(tag.to)} has no source to pin yet")
    if (why := table.refusal(b)) is not None:
        return Refusal(REFUSED, why)

    def pin() -> dict[str, Any]:
        table.add(replace(b))
        return {"verb": cmd.verb, "id": cmd.id, "source": b.source}
    return pin


def _listen(deck: Any, table: Any, cmd: Command, tag: Any, words: str) -> Landing | Refusal:
    p = deck.reg.get(cmd.id)
    if p is None:
        return Refusal(NO_PARAM, f"there is no param {cmd.id} on {words}")
    if (why := meta_refusal(cmd.id)) is not None:
        return Refusal(REFUSED, why)
    if p.alias or not p.modulatable:
        return Refusal(REFUSED, f"no route may drive {cmd.id}, so it can listen to nothing")
    to, depth = cmd.args.get("to", tag.to if tag is not None else None), cmd.args.get("depth")
    if to not in [c for c, _ in listening.choices()]:
        return Refusal(BAD_VALUE, f"listen {cmd.id} takes to as one of "
                                  f"{', '.join(c for c, _ in listening.choices())}, not {to!r}")
    if depth is not None and not finite(depth):
        return Refusal(BAD_VALUE, f"listen {cmd.id} takes depth as a number, not {depth!r}")
    if tag is None or tag.kind != to.partition(":")[0]:
        like = row_for("lane:0", p)
        new = listening.Tag(cmd.id, to, like.op, like.value if tag is None else tag.depth,
                            None if to.startswith(listening.TEMPO) else like.motion)
    else:
        new = replace(tag, to=to)
    if depth is not None:
        new = replace(new, depth=float(depth))

    def listen() -> dict[str, Any]:
        table.set_tags(listening.with_tag(table.tags, new))
        return {"verb": cmd.verb, "id": cmd.id, "to": new.to, "op": new.op, "depth": new.depth}
    return listen


def _point(table: Any, cmd: Command) -> Landing | Refusal:
    if cmd.id not in listening.BY_ID:
        return Refusal(BAD_VALUE, f"there is no input {cmd.id}: one of "
                                  f"{', '.join(listening.BY_ID)}")
    source = cmd.args.get("source")
    if source is not None and not pointable(source):
        return Refusal(BAD_VALUE, f"{source!r} is no source an input can read for every patch")

    def point() -> dict[str, Any]:
        table.meta_table.inputs.point(cmd.id, source)
        return {"verb": cmd.verb, "id": cmd.id, "source": source}
    point.stack = "meta"     # type: ignore[attr-defined]
    return point


def state(table: Any, m: listening.Match) -> str:
    if any(b.target == m.tag.param for b in table.routes()):
        return HELD
    return MATCHED if m.source is not None else WAITING


def row(table: Any, pid: str) -> dict[str, Any] | None:
    """What `pid` listens to: ``to``, ``words``, ``source`` and ``state``; None: nothing."""
    m = next((m for m in table.matches() if m.tag.param == pid), None)
    return None if m is None else {"to": m.tag.to, "words": listening.words(m.tag.to),
                                   "source": m.source, "state": state(table, m)}


EMPTY: dict[str, list] = {"listens": [], "inputs": [], "listen_to": [], "point_to": []}


def read(deck: Any, table: Any, sources: list[list[str]]) -> dict[str, Any]:
    """The routing read's listening part, `sources` the [address, label] a
    route may read: ``listens``, each tag's ``param``, its ``label`` and
    whether it ``exists``, ``to`` and its ``words``, ``op``, ``depth``, the
    ``input`` it got, that input's ``source`` and ``source_words``, and its
    ``state``; ``inputs``, each named input's ``id``, ``label``, ``kind``,
    ``source``, ``source_words``, whether a person ``pointed`` it and where its
    source is among ``point_to`` (−1: not there); ``listen_to``, [to, words] a
    tag may take; ``point_to``, [address, label] an input may read."""
    said = {a: lb for a, lb in sources}
    offered = [[a, lb] for a, lb in sources if pointable(a)]
    addrs = [a for a, _ in offered]
    now = table.input_sources()
    pointed = table.meta_table.inputs.pointed

    def words(source: str | None) -> str:
        return "nothing yet" if source is None else said.get(source, source)

    listens = []
    for m in table.matches():
        p = deck.reg.get(m.tag.param)
        listens.append({"param": m.tag.param, "label": (p.label if p is not None else "") or m.tag.param,
                        "exists": p is not None, "to": m.tag.to,
                        "words": listening.words(m.tag.to), "op": m.tag.op, "depth": m.tag.depth,
                        "input": listening.BY_ID[m.input].label, "source": m.source,
                        "source_words": words(m.source), "state": state(table, m)})
    inputs = [{"id": i.id, "label": i.label, "kind": i.kind, "source": (src := now.get(i.id)),
               "source_words": words(src), "pointed": i.id in pointed,
               "at": addrs.index(src) if src in addrs else -1} for i in listening.INPUTS]
    return {"listens": listens, "inputs": inputs, "point_to": offered,
            "listen_to": [[to, w] for to, w in listening.choices()]}
