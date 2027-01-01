"""The listening tags and the named inputs they match against, as a client
reads and edits them (`listening` says what each is).

The verbs, the ``panel`` role's alone:

- ``listen``: param `id` listens to ``to`` (`listening.known`: ``audio``,
  ``audio:bass``, ``audio:bass@Kick``, ``tempo`` …) at ``depth``. Its op, and with no depth given
  its depth and feel, are those of a route from a band lane (`learn.row_for`);
  a tempo tag travels as its pulse does, with no feel of its own. On a param
  that listens already it changes only what is given, in the same place in the
  deal. Refused on a param no route may drive.
- ``drive``: param `id` follows ``to``, as ``listen`` tags it, or a route from
  ``source`` (a continuous one, at the op, depth and feel `learn.row_for`
  gives it), **in place of** what moves it now: its routes, awake or not, and
  its tag go in the same step, and nothing is asked. ``said`` names what went.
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

All but ``rematch`` and ``point_input`` are a step on the deck's stack; ``point_input`` is one on
the meta controller's.

`read(deck, table, router, sources)` is what the pages draw; `row(table, pid)`
one param's line; `automators(table, audio, router, lfos)` everything there
is to drive a param with, as the panel's ribbon lists it. The deck and its table are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any
from weakref import WeakKeyDictionary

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
PATCH_SCHEMES = MODULATOR_SCHEMES - {"lane", "tone", CLOCK_SCHEME}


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
    if cmd.verb == "drive":
        return _drive(deck, table, cmd, tag, words)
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


def _target(deck: Any, cmd: Command, words: str) -> Any:
    """The param `cmd` names, one a performer may drive, or why not."""
    p = deck.reg.get(cmd.id)
    if p is None:
        return Refusal(NO_PARAM, f"there is no param {cmd.id} on {words}")
    if (why := meta_refusal(cmd.id)) is not None:
        return Refusal(REFUSED, why)
    if p.alias or not p.modulatable:
        return Refusal(REFUSED, f"no route may drive {cmd.id}, so it can listen to nothing")
    return p


def _drive(deck: Any, table: Any, cmd: Command, tag: Any, words: str) -> Landing | Refusal:
    p = _target(deck, cmd, words)
    if isinstance(p, Refusal):
        return p
    to, source = cmd.args.get("to"), cmd.args.get("source")
    if (to is None) == (source is None):
        return Refusal(BAD_VALUE, f"drive {cmd.id} takes to or source, one of them")
    routes = [b for b in table.routes() if b.target == cmd.id]
    b, land_tag = None, None
    if source is not None:
        scheme, _, lane = source.partition(":") if isinstance(source, str) else ("", "", "")
        if not lane or not is_continuous(scheme) or base_scheme(scheme) == PAIR_SCHEME:
            return Refusal(BAD_VALUE, f"{source!r} is no continuous source")
        b = row_for(source, p)
        if (why := table.refusal(b)) is not None:
            return Refusal(REFUSED, why)
    else:
        land_tag = _listen(deck, table, Command("listen", cmd.id, {"to": to}), tag, words)
        if isinstance(land_tag, Refusal):
            return land_tag
    router = getattr(deck, "router", None)
    went = [router.describe(r) if router is not None else r.describe()
            for r in routes if r.enabled and r.source != source]
    if not went and tag is not None and tag.to != to:
        went = [listening.words(tag.to)]

    def drive() -> dict[str, Any]:
        for r in routes:
            table.remove(r)
        if land_tag is not None:
            land_tag()
        else:
            if tag is not None:
                table.set_tags(listening.without(table.tags, cmd.id))
            table.add(b)
        return {"verb": cmd.verb, "id": cmd.id, "to": to, "source": source,
                "said": f"in place of {', '.join(went)}" if went else ""}
    return drive


def _listen(deck: Any, table: Any, cmd: Command, tag: Any, words: str) -> Landing | Refusal:
    p = _target(deck, cmd, words)
    if isinstance(p, Refusal):
        return p
    to, depth = cmd.args.get("to", tag.to if tag is not None else None), cmd.args.get("depth")
    if not listening.known(to):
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


MOD, YOU = "mod", "you"     # what moves a param when no named input does: a modulator, a player
# each analysis's inputs by its own bands, kept while its bands' centres stand
_NEAR: WeakKeyDictionary = WeakKeyDictionary()


def _near(lst: Any) -> dict[str, str]:
    """What the audio inputs are on analyzer `lst` (`listening.fill`)."""
    key = (lst.id, tuple(s.f for s in lst.chain.spec))
    held = _NEAR.get(lst.chain)
    if held is None or held[0] != key:
        got = listening.fill(lst)
        held = _NEAR[lst.chain] = (key, {i.id: got[i.id] for i in listening.INPUTS
                                         if i.kind == listening.AUDIO and i.id in got})
    return held[1]


def automators(table: Any, audio: Any, router: Any, lfos: list[dict[str, Any]]) -> dict[str, Any]:
    """Everything there is to drive a param with, and what drives each now:

    - ``analyzers``, each its ``id``, its ``label`` and its ``cells``, one per
      named audio input: the ``input``, the ``to`` that a ``drive`` takes (the
      bare input where that is what it reads here, else the input at this
      analyzer by name), and its ``lane``'s address;
    - ``tempo``, the clock's cells, the same;
    - ``lfos``, as given (`nodes.lfos`);
    - ``driven``, param → what moves it: a named input's id, `MOD` or `YOU`;
    - ``used``, each tag's ``to`` and each route's source that does."""
    now = table.input_sources()
    listed = audio.listed() if audio is not None else []
    rows, inputs = [], {i.source: i.id for i in listening.INPUTS if i.source}
    for lst in listed:
        near = _near(lst)
        for ident, lane in near.items():
            inputs.setdefault(lane, ident)
        rows.append({"id": lst.id, "label": lst.label, "cells": [
            {"input": ident, "lane": lane,
             "to": f"{listening.AUDIO}:{ident}" + ("" if now.get(ident) == lane else f"@{lst.label}")}
            for ident, lane in near.items()]})
    heard = {m.tag.param: m for m in table.matches() if state(table, m) == MATCHED}
    driven = {pid: m.input for pid, m in heard.items()}
    used = {m.tag.to for m in heard.values()}
    for b in table.routes():
        if b.enabled:
            scheme = base_scheme(b.scheme)
            source = b.source
            if router is not None and (at := router.lane(source))[1] >= 0:
                source = f"{at[0]}:{at[1]}"
            driven[b.target] = inputs.get(b.source) or inputs.get(source) or (
                MOD if scheme in MODULATOR_SCHEMES else YOU)
            used |= {b.source, source}
    return {"analyzers": rows,
            "tempo": [{"input": i.id, "lane": i.source, "to": f"{listening.TEMPO}:{i.id}"}
                      for i in listening.INPUTS if i.kind == listening.TEMPO],
            "lfos": lfos, "driven": driven, "used": sorted(used)}
