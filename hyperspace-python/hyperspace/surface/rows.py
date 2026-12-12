"""The binding table's routes as a client reads and edits them: what drives a
param, a source's name, and the table's verbs.

The table's verbs, each named by the param it acts on (its target), landed
through `routing.Bindings`' own doors, the ``panel`` role's alone:

- ``route`` (`Bindings.add`): a performer row from ``source`` into param
  `id`, of ``op`` (one of `routing.MOD_OPS`; ``push`` when not given) at
  ``depth`` (`learn.LANE_DEPTH` when not given), resting where its source
  does and travelling on the default feel (`motion.DEFAULT_ROUTE_FEEL`), into
  the loaded patch: no file is written. A source is a continuous one (a lane,
  a hand, an LFO), never a desk control. ``lane`` k in place of a source is
  lane k of the analyzer the desk controls; with neither, its open band.
  Refused in the table's words (`Bindings.refusal`). While the param has a
  performer, or while the row would stand beside a mapping of a pair of
  controls, it lands nothing and asks (`questions.route_question`,
  `route_pair_question`: Replace / Keep, the pair's sheet), the reply naming
  the question; a client that asked to be refused is refused ``would-ask``.
  An asking route is a batch of its own.
- ``unroute`` (`Bindings.remove`): the routes from ``source`` into `id`
  (only those of ``op``, given) taken out, their depth subscribers with them.
- ``enable`` (`Bindings.enable`): those routes switched ``on`` or off. Waking
  one is refused while another performer holds its param, and waking two at
  once is refused: a param has one performer.
- ``gate`` (`Bindings.gate`): those routes gated by the switch ``when``
  names, one the deck's sources offer as a gate (`gates`); absent, ungated.

A route is a continuous source's row, never a desk control's: a MIDI row is
Learn's to take off (`learns`). Each verb is one undo step on the deck's
stack, which keeps the loaded patch's routes, and its change is the
``table`` event the event log says.

`check(surface, by, deck, cmd, words)` checks one verb; `rows(surface, by,
ids)` is what drives each param of `ids`, in the words the panel shows;
`source(surface, by, source, lane)` names a source the client's deck has,
as a route's would be named; `gates(surface, by, scheme)` the switches a
row from `scheme` may be gated by.

Imports `apc40`, `learn`, `motion`, `routing` and the questions; the surface,
its client and its deck are duck-typed."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from .. import apc40
from ..learn import LANE_DEPTH, PairAsk, bound, pole_rows
from ..motion import DEFAULT_ROUTE_FEEL
from ..routing import MOD_OPS, Binding, is_continuous
from .commands import Command, finite
from .questions import RouteAsk, route_pair_question, route_question
from .questions import deck_table as table_of
from .refusal import BAD_COMMAND, BAD_VALUE, NO_PARAM, REFUSED, WOULD_ASK, Refusal

Landing = Callable[[], dict[str, Any]]




def glyph(table: Any, b: Binding) -> str:
    """What a desk or meta row is called first: the control's glyph on the
    on-screen desk ("D3") on an APC40's table, else the row's own name."""
    g = apc40.glyph(b.source) if getattr(table, "profile", None) == "apc40" else None
    return g or b.describe()


def _lane(surface: Any, lane: Any) -> str | None | Refusal:
    """Lane `lane` of the analyzer the desk controls (None: its open band) as
    a source; None when the desk controls none."""
    if lane is not None and (isinstance(lane, bool) or not isinstance(lane, int) or lane < 0):
        return Refusal(BAD_VALUE, f"a lane is a whole number from 0, not {lane!r}")
    control = getattr(surface, "control", None)
    lst = None if control is None else control.lst
    if control is None or lst is None:
        return None
    return f"lane@{lst.id}:{control.selb if lane is None else lane}"


def _address(surface: Any, source: Any, lane: Any) -> str | None | Refusal:
    """The source a command or a read names: `source`, else `lane`'s."""
    if source is not None:
        if lane is not None:
            return Refusal(BAD_COMMAND, "a source is named by its address or by a lane, not both")
        if not isinstance(source, str) or not source:
            return Refusal(BAD_COMMAND, f"a source is its address in words, not {source!r}")
        return source
    return _lane(surface, lane)


def source(surface: Any, by: Any, src: Any = None, lane: Any = None) -> dict[str, Any] | None | Refusal:
    """Source `src` (or `lane`, as ``route`` takes it) on `by`'s deck:
    ``source``, its address, and ``name``, the lane's label as its adapter
    publishes it (an analyzer's band, LFO n). None while the deck has no
    such lane: no router, no analyzer the desk controls, an LFO the patch
    has not added, a lane past the source's last."""
    got = _address(surface, src, lane)
    if got is None or isinstance(got, Refusal):
        return got
    router = getattr(surface.deck_of(by), "router", None)
    if router is None:
        return None
    scheme, i = router.lane(got)
    lfos = router.__dict__.get("lfos")
    if scheme == "lfo" and lfos is not None and i + 1 not in lfos:
        return None
    labels = getattr(router, "labels", {}).get(scheme) or []
    lst = getattr(getattr(surface, "control", None), "lst", None)
    if lst is not None and scheme == f"lane@{lst.id}" and not labels:
        labels = lst.chain.band_names
    if scheme == "lfo" and not labels:
        labels = [f"LFO {j + 1}" for j in range(i + 1)]
    if not 0 <= i < len(labels):
        return None
    return {"source": got, "name": str(labels[i])}


def rows(surface: Any, by: Any, ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """What drives each param of `ids` on `by`'s deck (`learn.bound`):
    ``routes``, each its ``source``, its ``scheme`` (`Binding.scheme`),
    ``op``, ``enabled``, ``words`` (as its router describes it), ``scaled``,
    the macros scaling its depth, ``when``, its gate as the row names it, and
    ``gate``, that switch's address as `gates` gives it (None: ungated);
    ``desk``, the loaded patch's desk rows, and ``meta``, the meta
    controller's, each its ``source`` and ``words`` (`glyph`); and
    ``macros``, the macros that set its base. All empty with no table."""
    deck = surface.deck_of(by)
    table = table_of(deck)
    router = getattr(deck, "router", None)
    out: dict[str, dict[str, Any]] = {}
    for pid in ids:
        if table is None:
            out[pid] = {"routes": [], "desk": [], "meta": [], "macros": []}
            continue
        desk, routes, meta = bound(table, (pid,))
        macros = getattr(table, "macros", {}) or {}
        out[pid] = {
            "routes": [{"source": b.source, "scheme": b.scheme, "op": b.op,
                        "enabled": bool(b.enabled),
                        "words": router.describe(b) if router is not None else b.describe(),
                        "scaled": [macros[mid].label or mid for mid, _ in table.depth_subs(b)],
                        "when": b.when, "gate": _gate(router, b.when)}
                       for b in routes],
            "desk": [{"source": b.source, "words": glyph(table, b)} for b in desk],
            "meta": [{"source": b.source, "words": glyph(table, b)} for b in meta],
            "macros": [m.label or mid for mid, m in macros.items()
                       if any(s.base == pid for s in m.subs)],
        }
    return out


def _gate(router: Any, when: str | None) -> str | None:
    """The address `when` names, in the words `gates` gives it: a gate named
    by its lane's number reads as its switch's name."""
    if when is None or router is None:
        return when
    scheme, i = router.lane(when)
    return router.address(scheme, i) if i >= 0 else when


def gates(surface: Any, by: Any, scheme: Any) -> list[dict[str, str]] | Refusal:
    """The switches a row from `scheme` may be gated by on `by`'s deck, as
    its sources publish them: each its ``source``, its address, and ``name``.
    None offered with no router."""
    if not isinstance(scheme, str) or not scheme:
        return Refusal(BAD_COMMAND, f"a scheme is words, not {scheme!r}")
    return _offered(getattr(surface.deck_of(by), "router", None), scheme)


def _routes(table: Any, cmd: Command, op: str | None) -> list[Binding]:
    """The routes from the command's source into its id, of `op` when given."""
    src = cmd.args["source"]
    return [b for b in table.routes_to(cmd.id)
            if not b.is_midi and b.source == src and (op is None or b.op == op)]


def check(surface: Any, by: Any, deck: Any, cmd: Command, words: str) -> Landing | Refusal:
    """`cmd`, one of the table's verbs from client `by`, checked on `deck`
    (`words` the deck as the panel says it): its landing, or why not."""
    table = table_of(deck)
    if table is None:
        return Refusal(REFUSED, f"{words} has no binding table")
    if deck.reg.get(cmd.id) is None:
        return Refusal(NO_PARAM, f"there is no param {cmd.id} on {words}")
    op = cmd.args.get("op")
    if op is not None and op not in MOD_OPS:
        return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes op as one of "
                                  f"{', '.join(MOD_OPS)}, not {op!r}")
    if cmd.verb == "route":
        return _route(surface, by, deck, table, cmd, op or "push")
    hit = _routes(table, cmd, op)
    if not hit:
        return Refusal(REFUSED, f"no route from {cmd.args['source']} goes into {cmd.id}")
    if cmd.verb == "gate":
        return _gate_rows(surface, deck, table, cmd, hit)
    if cmd.verb == "unroute":
        def unroute() -> dict[str, Any]:
            for b in hit:
                table.remove(b)
            return {"verb": cmd.verb, "id": cmd.id, "removed": len(hit)}
        return unroute
    on = cmd.args["on"]
    if not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"enable {cmd.id} takes on as true or false, not {on!r}")
    if on:
        waking = [b for b in hit if not b.enabled]
        cur = table.owner(cmd.id)
        if waking and cur is not None:
            return Refusal(REFUSED, _taken(cmd.id, cur))
        if len(waking) > 1:
            return Refusal(REFUSED, f"{len(waking)} routes from {cmd.args['source']} would perform "
                                    f"{cmd.id}, and a param has one performer: name the op")
        for b in hit:
            if (why := table.refusal(b)) is not None:
                return Refusal(REFUSED, why)

    def enable() -> dict[str, Any]:
        for b in hit:
            table.enable(b, on)
        return {"verb": cmd.verb, "id": cmd.id, "on": on, "rows": len(hit)}
    return enable


def _gate_rows(surface: Any, deck: Any, table: Any, cmd: Command,
               hit: list[Binding]) -> Landing | Refusal:
    """``gate``: the routes `hit` gated by ``when``, a switch their scheme
    offers (`gates`), or ungated with none."""
    when = cmd.args.get("when")
    if when is not None:
        router = getattr(deck, "router", None)
        offered = {g["source"] for b in hit for g in _offered(router, b.scheme)}
        if _gate(router, when) not in offered:
            return Refusal(BAD_VALUE, f"{when} is no switch a row into {cmd.id} may be gated by")

    def gate() -> dict[str, Any]:
        for b in hit:
            table.gate(b, when)
        return {"verb": cmd.verb, "id": cmd.id, "when": when, "rows": len(hit)}
    return gate


def _offered(router: Any, scheme: str) -> list[dict[str, str]]:
    if router is None:
        return []
    return [{"source": router.address(scheme, i), "name": str(name)}
            for i, name in (getattr(router, "gates", {}).get(scheme) or [])]


def _taken(pid: str, cur: Binding) -> str:
    return (f"{pid} is performed by {cur.describe()}, and a param has one performer: "
            "replacing it is a question this command does not ask")


def _route(surface: Any, by: Any, deck: Any, table: Any, cmd: Command,
           op: str) -> Landing | Refusal:
    src = _address(surface, cmd.args.get("source"), cmd.args.get("lane"))
    if isinstance(src, Refusal):
        return src
    if src is None:
        return Refusal(REFUSED, "no analyzer to route from: the desk controls none")
    depth = cmd.args.get("depth", LANE_DEPTH)
    if not finite(depth):
        return Refusal(BAD_VALUE, f"route {cmd.id} takes depth as a number, not {depth!r}")
    b = Binding(src, cmd.id, op, float(depth), motion=DEFAULT_ROUTE_FEEL)
    if not is_continuous(b.scheme):
        return Refusal(BAD_VALUE, f"{src} is no continuous source: a desk control goes on "
                                  f"{cmd.id} by Learn")
    why = table.refusal(b)
    if why is not None:
        return Refusal(REFUSED, why)
    cur = table.owner(cmd.id)
    if pole_rows(table, b):
        pair = PairAsk(table, b, lambda: table.replace_owner(b), (), table.routes_replaced_n)
        return _ask(surface, by, deck, cmd, lambda qid: route_pair_question(qid, deck, pair, by.id),
                    f"{b.describe()} would stand beside a mapping of a pair of controls: "
                    "which acts")
    if cur is not None:
        taking = RouteAsk(table, b, cur)
        return _ask(surface, by, deck, cmd, lambda qid: route_question(qid, deck, taking, by.id),
                    _performed(cmd.id, cur))

    def route() -> dict[str, Any]:
        table.add(b)
        return {"verb": cmd.verb, "id": cmd.id, "source": src, "op": op, "depth": b.value}
    return route


def _performed(pid: str, cur: Binding) -> str:
    return f"{pid} is performed by {cur.describe()}, and a param has one performer: which acts"


def _ask(surface: Any, by: Any, deck: Any, cmd: Command, make: Callable[[str], Any],
         why: str) -> Landing | Refusal:
    """The landing that asks `make`'s question and lands nothing, or the
    refusal of a client that asked to be refused (`why`: what the question
    asks, "… which acts")."""
    if getattr(by, "refuse_questions", False):
        return Refusal(WOULD_ASK, f"{why} asks a person first; this client asked to be "
                                  "refused instead")

    def ask() -> dict[str, Any]:
        q = surface.asked.ask(surface, make)
        return {"verb": cmd.verb, "id": cmd.id, "question": q.id, "said": " ".join(q.words)}
    ask.asks = True     # type: ignore[attr-defined]
    return ask
