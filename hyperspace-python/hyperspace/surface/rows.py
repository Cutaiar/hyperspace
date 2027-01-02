"""The binding table's routes as a client reads and edits them: what drives a
param, a source's name, and the table's verbs.

The table's verbs, each named by the param it acts on (its target), landed
through `routing.Bindings`' own doors, the ``panel`` role's alone but for
``route`` and ``unroute``, which a ``plugin`` has on its own lanes
(`Client.own_lane`):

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
  On a sink row (``source`` out to port `id`), ``unroute`` and ``enable``
  take it out or switch it, writing `meta.desk`, their step on the
  meta controller's stack; refused while two sink rows send that source to
  that port, and waking one the table refuses.
- ``enable`` (`Bindings.enable`): those routes switched ``on`` or off. Waking
  one while another performer holds its param asks Replace / Keep, as
  ``route`` does (*replace* wakes it through `Bindings.replace_owner`), and
  waking two at once is refused: a param has one performer.
- ``gate`` (`Bindings.gate`): those routes gated by the switch ``when``
  names, one the deck's sources offer as a gate (`gates`); absent, ungated.
- ``tune`` (`Bindings.tune`): the route's cells, ``depth``, ``rest``,
  ``scale``, ``feel`` and ``to_op`` (`_tune` says what each takes).
- ``move`` (`learn.move_route`): the row from ``source`` (a route, or the
  loaded patch's desk row on that control) re-pointed at ``to_target``, or a
  route's source moved to ``to_source``, its depth subscribers following.
  Onto a param another performer holds, or from a pair whose poles have
  rows, it asks as ``route`` does (*replace* through `replace_owner`).
- ``unmap`` (`Bindings.remove`): the loaded patch's desk row on control
  ``source`` into `id` taken out; the control goes dark.

A route is a continuous source's row, never a desk control's: a MIDI row is
Learn's to make (`learns`); ``move`` and ``unmap`` re-point and take out the
loaded patch's own desk rows. The listening tags' verbs are `listens`'. Each verb is one undo step on the deck's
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

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from typing import Any

from .. import apc40
from ..learn import (
    LANE_DEPTH,
    PairAsk,
    bound,
    clutch_of,
    is_auto_clutch,
    move_route,
    pole_rows,
    sinks_of,
)
from ..modifiers import INPUTS as MOD_INPUTS
from ..modifiers import KINDS as MOD_KINDS
from ..modifiers import PARAMS as MOD_PARAMS
from ..modifiers import smooth_motion
from ..motion import DEFAULT_ROUTE_FEEL, Motion
from ..params import Kind, part_of
from ..routespec import loudness_of
from ..routing import (
    MOD_OPS,
    OP_WORDS,
    QUALIFIER,
    RANGE_KEYS,
    TURN_OP,
    Binding,
    Sub,
    base_refusal,
    base_scheme,
    base_sub,
    is_continuous,
    is_macro,
    meta_row_refusal,
    range_id,
    whole_circle,
)
from . import listens
from .commands import LISTEN_VERBS, MODIFIER_VERBS, Command, finite
from .learns import row_name
from .questions import RouteAsk, deck_table, route_pair_question, route_question
from .read import table_mark
from .refusal import BAD_COMMAND, BAD_VALUE, NO_PARAM, REFUSED, WOULD_ASK, Refusal

Landing = Callable[[], dict[str, Any]]
MACRO_VERBS = ("label_macro", "add_sub", "edit_sub", "remove_sub")


def table_of(deck: Any) -> Any:
    """The deck's binding table: its router's, else its own (`deck_table`),
    else its Learn's (the table `learns` unbinds from); None for none."""
    return deck_table(deck) or getattr(getattr(deck, "learn", None), "table", None)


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
    controller's, each its ``source``, ``words`` (`glyph`), ``name`` (the
    control by its glyph and its maker's name, `learns.row_name`), ``op`` and
    ``op_words`` (`op_words`), a meta row with its ``layer`` (None: invariant);
    ``macros``, the macros that set its base; and ``sinks``, the meta
    controller's rows sending it out, each its port ``target`` and
    ``enabled``; and ``listens``, its listening tag (`listens.row`). All empty with no table."""
    deck = surface.deck_of(by)
    table = table_of(deck)
    router = getattr(deck, "router", None)
    out: dict[str, dict[str, Any]] = {}
    for pid in ids:
        if table is None:
            out[pid] = {"routes": [], "desk": [], "meta": [], "macros": [], "sinks": [],
                        "listens": None}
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
            "desk": [_control(table, router, b) for b in desk],
            "meta": [{**_control(table, router, b), "layer": b.layer} for b in meta],
            "macros": [m.label or mid for mid, m in macros.items()
                       if any(s.base == pid for s in m.subs)],
            "sinks": [{"target": b.target, "enabled": bool(b.enabled)}
                      for b in sinks_of(table, (pid,))],
            "listens": listens.row(table, pid),
        }
    return out


def op_words(b: Binding) -> str:
    """A desk row's op as its line says it: ``set 0.5``, ``step +1``, else
    its name (`routing.OP_WORDS` where that is no word)."""
    if b.op == "set":
        return f"set {b.value:g}"
    if b.op == "step":
        return f"step {b.value:+g}"
    return OP_WORDS.get(b.op, b.op)


def _control(table: Any, router: Any, b: Binding) -> dict[str, Any]:
    """A desk or meta row as `rows` says it."""
    return {"source": b.source, "words": glyph(table, b), "name": row_name(b, table, router),
            "op": b.op, "op_words": op_words(b)}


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
    if cmd.verb in MODIFIER_VERBS:
        return _modifier(deck, table, cmd)
    if cmd.verb in LISTEN_VERBS:
        return listens.check(deck, table, cmd, words)
    if cmd.verb in ("route", *MACRO_VERBS) and deck.reg.get(cmd.id) is None:   # a row may outlive its param
        return Refusal(NO_PARAM, f"there is no param {cmd.id} on {words}")
    if cmd.verb in ("route", "unroute") and (why := by.own_lane(cmd.args.get("source"))) is not None:
        return why
    op = cmd.args.get("op")
    if op is not None and op not in MOD_OPS:
        return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes op as one of "
                                  f"{', '.join(MOD_OPS)}, not {op!r}")
    if cmd.verb == "route":
        return _route(surface, by, deck, table, cmd, op or "push")
    if cmd.verb == "unmap":
        return _unmap(table, cmd)
    if cmd.verb in MACRO_VERBS:
        return _macro(deck, table, cmd)
    if cmd.verb == "move":
        return _move(surface, by, deck, table, cmd, op)
    hit = _routes(table, cmd, op)
    if not hit and cmd.verb in ("enable", "unroute"):
        sinks = [b for b in table.sinks(enabled=False)
                 if b.source == cmd.args["source"] and b.target == cmd.id]
        if sinks:
            return _sinks(table, cmd, sinks)
    if not hit:
        return Refusal(REFUSED, f"no route from {cmd.args['source']} goes into {cmd.id}")
    if cmd.verb == "gate":
        return _gate_rows(surface, deck, table, cmd, hit)
    if cmd.verb == "tune":
        return _tune(deck, table, cmd, hit)
    if cmd.verb == "unroute":
        if len(hit) > 1 and isinstance(cmd.args.get("enabled"), bool):
            hit = [b for b in hit if bool(b.enabled) == cmd.args["enabled"]]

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
        if len(waking) > 1:
            return Refusal(REFUSED, f"{len(waking)} routes from {cmd.args['source']} would perform "
                                    f"{cmd.id}, and a param has one performer: name the op")
        for b in hit:
            if (why := table.refusal(b)) is not None:
                return Refusal(REFUSED, why)
        if waking and cur is not None:
            taking = RouteAsk(table, waking[0], cur)
            return _ask(surface, by, deck, cmd, lambda qid: route_question(qid, deck, taking, by.id),
                        _performed(cmd.id, cur))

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
    if cur is not None and not by.owns(cur.source):
        taking = RouteAsk(table, b, cur)
        return _ask(surface, by, deck, cmd, lambda qid: route_question(qid, deck, taking, by.id),
                    _performed(cmd.id, cur))

    def route() -> dict[str, Any]:
        if cur is None:
            table.add(b)
        else:
            table.replace_owner(b)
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


def _sinks(table: Any, cmd: Command, hit: list[Binding]) -> Landing | Refusal:
    """``enable`` and ``unroute`` on the sink rows from ``source`` out to port
    `id`: the meta controller's rows, so `meta.desk` is written, and the
    step is on the meta controller's stack."""
    if len(hit) > 1:
        return Refusal(REFUSED, f"{len(hit)} sink rows send {cmd.args['source']} out to "
                                f"{cmd.id}: it names none of them alone")
    b = hit[0]
    on = cmd.args.get("on")
    if cmd.verb == "enable":
        if not isinstance(on, bool):
            return Refusal(BAD_VALUE, f"enable {cmd.id} takes on as true or false, not {on!r}")
        if on and (why := table.refusal(b)) is not None:
            return Refusal(REFUSED, why)

    def land() -> dict[str, Any]:
        try:
            if cmd.verb == "enable":
                table.enable(b, on)
            else:
                table.remove(b)
        finally:
            table.write()
        return {"verb": cmd.verb, "id": cmd.id, "rows": 1}
    land.stack = "meta"     # type: ignore[attr-defined]
    return land


def _one(table: Any, cmd: Command, rows: list[Binding]) -> Binding | Refusal:
    """The one row of `rows` a command names, by ``enabled`` too where it
    gives it (a sleeping row beside an awake one of the same op); refused for
    none or several."""
    if len(rows) > 1 and isinstance(cmd.args.get("enabled"), bool):
        rows = [b for b in rows if bool(b.enabled) == cmd.args["enabled"]]
    if not rows:
        return Refusal(REFUSED, f"no row from {cmd.args['source']} goes into {cmd.id}")
    if len(rows) > 1:
        return Refusal(REFUSED, f"{len(rows)} rows from {cmd.args['source']} go into {cmd.id}: "
                                "name the op, and whether it is enabled")
    return rows[0]


def _unmap(table: Any, cmd: Command) -> Landing | Refusal:
    """``unmap``: the loaded patch's desk row on control ``source`` into `id`
    taken out (`Bindings.remove`); the control goes dark."""
    hit = [b for b in table.bindings if b.is_midi and b.layer == "preset"
           and b.source == cmd.args["source"] and b.target == cmd.id]
    if not hit:
        return Refusal(REFUSED, f"no desk row of this patch on {cmd.args['source']} goes into "
                                f"{cmd.id}")

    def unmap() -> dict[str, Any]:
        for b in hit:
            table.remove(b)
        return {"verb": cmd.verb, "id": cmd.id, "removed": len(hit)}
    return unmap


def _move(surface: Any, by: Any, deck: Any, table: Any, cmd: Command,
          op: str | None) -> Landing | Refusal:
    """``move``: the row from ``source`` into `id` (a route, or the loaded
    patch's desk row) re-pointed at ``to_target``, or a route's source moved
    to ``to_source``, its depth subscribers with it (`learn.move_route`).
    Onto a param another performer holds, or from a pair whose poles have
    rows, it asks as ``route`` does."""
    src = cmd.args["source"]
    got = _one(table, cmd, [b for b in table.bindings if b.source == src and b.target == cmd.id
                            and not b.is_sink and (op is None or b.op == op)
                            and (not b.is_midi or b.layer == "preset")])
    if isinstance(got, Refusal):
        return got
    b, reg = got, deck.reg
    to = cmd.args.get("to_target")
    if to is not None:
        if reg.get(to) is None:
            return Refusal(NO_PARAM, f"there is no param {to} on {surface.words(deck)}")
        if (why := meta_row_refusal(b, to) or table.refusal(replace(b, target=to))) is not None:
            return Refusal(REFUSED, why)
        cur = table.owner(to)
        if b.is_performer and b.enabled and cur is not None and cur is not b:
            taking = RouteAsk(table, b, cur, to)
            return _ask(surface, by, deck, cmd, lambda qid: route_question(qid, deck, taking, by.id),
                        _performed(to, cur))

        def retarget() -> dict[str, Any]:
            move_route(table, reg, b, target=to)
            return {"verb": cmd.verb, "id": cmd.id, "to_target": to}
        return retarget
    to = cmd.args.get("to_source")
    if not isinstance(to, str) or not to:
        return Refusal(BAD_COMMAND, f"move {cmd.id} takes exactly one of to_source, to_target")
    if b.is_midi:
        return Refusal(BAD_VALUE, f"{src} is a desk control: its row moves by Learn")
    new = replace(b, source=to)
    if not is_continuous(new.scheme):
        return Refusal(BAD_VALUE, f"{to} is no continuous source")
    if (why := table.refusal(new)) is not None:
        return Refusal(REFUSED, why)

    def land() -> dict[str, Any]:
        move_route(table, reg, b, source=to)
        return {"verb": cmd.verb, "id": cmd.id, "to_source": to}
    if to != src and pole_rows(table, new, (b,)):
        pair = PairAsk(table, new, land, (b,), table.routes_replaced_n)
        return _ask(surface, by, deck, cmd, lambda qid: route_pair_question(qid, deck, pair, by.id),
                    f"{new.describe()} would stand beside a mapping of a pair of controls: "
                    "which acts")
    return land


def _tune(deck: Any, table: Any, cmd: Command, hit: list[Binding]) -> Landing | Refusal:
    """``tune``: the route from ``source`` into `id`'s cells (`Bindings.tune`):
    ``depth``; ``rest``, a source reading from 0 to 1 (null: its source's
    own); ``scale``, a continuous shared meta param other than `id` (null:
    none); ``feel``, a `motion.Motion` as JSON (null: its source's own);
    ``to_op``, one of `routing.MOD_OPS`. Landing on ``turn`` drops the feel
    and gates it by the hand's clutch where it has no gate; leaving it, the
    clutch it landed with goes and a gate someone picked stays."""
    got = _one(table, cmd, hit)
    if isinstance(got, Refusal):
        return got
    b, a, cells = got, cmd.args, {}
    if "depth" in a:
        if not finite(a["depth"]):
            return Refusal(BAD_VALUE, f"tune {cmd.id} takes depth as a number, not {a['depth']!r}")
        cells["value"] = float(a["depth"])
    if "rest" in a:
        r = a["rest"]
        if r is not None and not (finite(r) and 0.0 <= r <= 1.0):
            return Refusal(BAD_VALUE, f"tune {cmd.id} takes rest from 0 to 1, or null, not {r!r}")
        cells["rest"] = None if r is None else float(r)
    if "scale" in a:
        sc = a["scale"]
        p = None if sc is None else deck.reg.get(sc) if isinstance(sc, str) else None
        if sc is not None and (p is None or p.kind is not Kind.CONTINUOUS or p.alias
                               or part_of(p) != "shared_meta" or sc == cmd.id):
            return Refusal(BAD_VALUE, f"{sc!r} is no continuous meta controller param that may "
                                      f"scale a route into {cmd.id}")
        cells["scale"] = sc
    if "feel" in a:
        f = a["feel"]
        if f is not None and not (isinstance(f, dict) and f.get("mode") in ("follow", "spring", "off")):
            return Refusal(BAD_VALUE, f"tune {cmd.id} takes feel as a motion with a mode of "
                                      f"follow, spring or off, or null, not {f!r}")
        try:
            cells["motion"] = Motion.from_json(f)
        except (TypeError, ValueError) as e:
            return Refusal(BAD_VALUE, f"tune {cmd.id}: the feel {f!r} reads as no motion: {e}")
    if "to_op" in a:
        to = a["to_op"]
        if to not in MOD_OPS:
            return Refusal(BAD_VALUE, f"tune {cmd.id} takes to_op as one of {', '.join(MOD_OPS)}, "
                                      f"not {to!r}")
        p = deck.reg.get(b.target)
        if to == TURN_OP and not (whole_circle(b.source) and p is not None and p.wrap):
            return Refusal(BAD_VALUE, f"a turn is a whole circle's row on a param that wraps: "
                                      f"{b.source} into {b.target} is not")
        cells.update(op_cells(b, to))
    if not cells:
        return Refusal(BAD_COMMAND, f"tune {cmd.id} names no cell to set")
    if (why := table.refusal(replace(b, **cells))) is not None:
        return Refusal(REFUSED, why)

    def tune() -> dict[str, Any]:
        table.tune(b, **cells)
        return {"verb": cmd.verb, "id": cmd.id, "source": b.source, "op": b.op}
    return tune


def op_cells(b: Binding, op: str) -> dict[str, Any]:
    """The cells of route `b` switched to `op`: on ``turn``, no feel and the
    hand's clutch where it has no gate, as a dropped wire lands; leaving it,
    the clutch it landed with goes and a gate someone picked stays."""
    cells: dict[str, Any] = {"op": op}
    if op == TURN_OP:
        cells["motion"] = None
        if b.when is None:
            cells["when"] = clutch_of(b.source)
    elif b.op == TURN_OP and is_auto_clutch(b.source, b.when):
        cells["when"] = None
    return cells


def _sub_cells(deck: Any, table: Any, cmd: Command) -> dict[str, Any] | Refusal:
    """A subscriber's cells as ``add_sub`` and ``edit_sub`` name them:
    ``base``, a param a base subscriber may set (`routing.base_refusal`);
    ``route``, a route's ``[source, target]``; ``lo`` and ``hi``, numbers."""
    a, cells = cmd.args, {}
    if "base" in a:
        if not isinstance(a["base"], str) or deck.reg.get(a["base"]) is None:
            return Refusal(NO_PARAM, f"there is no param {a['base']!r} for a base subscriber")
        if (why := base_refusal(a["base"], deck.reg)) is not None:
            return Refusal(REFUSED, f"{a['base']}: {why}")
        cells["base"] = a["base"]
    if "route" in a:
        r = a["route"]
        if (not isinstance(r, (list, tuple)) or len(r) != 2
                or not all(isinstance(x, str) and x for x in r)):
            return Refusal(BAD_VALUE, f"a depth subscriber's route is [source, target], not {r!r}")
        if not any(b.op in MOD_OPS and (b.source, b.target) == tuple(r) for b in table.bindings):
            return Refusal(REFUSED, f"no route from {r[0]} goes into {r[1]}")
        cells["depth"] = (r[0], r[1])
    if "window" in a:
        if not isinstance(a["window"], bool):
            return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes window as on or off, "
                                      f"not {a['window']!r}")
        cells["window"] = a["window"]
    for k in ("lo", "hi"):
        if k in a:
            if not finite(a[k]):
                return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes {k} as a number, not {a[k]!r}")
            cells[k] = float(a[k])
    return cells


def _macro(deck: Any, table: Any, cmd: Command) -> Landing | Refusal:
    """The macros' verbs on macro `id` (`Bindings.set_macro_label`,
    `add_sub`, `set_sub`, `remove_sub`): its label, and a subscriber added,
    edited or taken out. A subscriber is ``at`` its place in the macro's
    list."""
    if not is_macro(cmd.id):
        return Refusal(BAD_COMMAND, f"{cmd.id} is no macro")
    if cmd.verb == "label_macro":
        label = cmd.args["label"]
        if not isinstance(label, str):
            return Refusal(BAD_VALUE, f"label_macro {cmd.id} takes its label as words, not {label!r}")

        def name() -> dict[str, Any]:
            table.set_macro_label(cmd.id, label)
            return {"verb": cmd.verb, "id": cmd.id, "label": label}
        return name
    m = table.macros.get(cmd.id)
    if cmd.verb != "add_sub":
        k = cmd.args.get("at")
        if isinstance(k, bool) or not isinstance(k, int) or m is None or not 0 <= k < len(m.subs):
            return Refusal(BAD_VALUE, f"{cmd.id} has no subscriber {k!r}")
    cells = _sub_cells(deck, table, cmd)
    if isinstance(cells, Refusal):
        return cells
    if cmd.verb == "remove_sub":
        def remove() -> dict[str, Any]:
            table.remove_sub(cmd.id, k)
            return {"verb": cmd.verb, "id": cmd.id, "at": k}
        return remove
    if cmd.verb == "add_sub":
        sub = Sub(base=cells.get("base"), depth=cells.get("depth"),
                  lo=cells.get("lo", 0.0), hi=cells.get("hi", 1.0))
        if sub.base is not None and "lo" not in cells and "hi" not in cells:
            sub = base_sub(deck.reg.get(sub.base))   # from where it sits to its fader's end

        def add() -> dict[str, Any]:
            table.add_sub(cmd.id, sub, deck.reg)
            return {"verb": cmd.verb, "id": cmd.id, "at": len(table.macros[cmd.id].subs) - 1}
        return add
    s = m.subs[k]
    if ("base" in cells and s.depth is not None) or ("depth" in cells and s.depth is None):
        return Refusal(BAD_VALUE, f"subscriber {k} of {cmd.id} is a "
                                  f"{'depth' if s.depth is not None else 'base'} subscriber")
    if not cells:
        return Refusal(BAD_COMMAND, f"edit_sub {cmd.id} names no cell to set")

    def edit() -> dict[str, Any]:
        table.set_sub(cmd.id, k, deck.reg, **cells)
        return {"verb": cmd.verb, "id": cmd.id, "at": k}
    return edit


def _modifier(deck: Any, table: Any, cmd: Command) -> Landing | Refusal:
    """The modifiers' verbs (`Bindings.add_modifier`, `set_modifier_input`,
    `remove_modifier`): a modifier of kind `id` added reading ``inputs``
    (source addresses, "" for none) with ``params`` (its kind's, by key);
    modifier `id`'s input ``at`` reading ``source`` (absent: none); modifier
    `id` taken out, what fed it wired on to what it fed. An added
    modifier's param is clamped to its kind's range (`modifiers.PARAMS`),
    each clamp a line of the result's ``notes``. Its params are declared
    and dropped in the deck's registry."""
    reg = deck.reg
    if cmd.verb == "add_modifier":
        if cmd.id not in MOD_KINDS:
            return Refusal(BAD_VALUE, f"a modifier's kind is one of {', '.join(MOD_KINDS)}, "
                                      f"not {cmd.id!r}")
        ins = cmd.args.get("inputs", [])
        if (not isinstance(ins, list) or len(ins) > MOD_INPUTS[cmd.id]
                or not all(isinstance(x, str) for x in ins)):
            return Refusal(BAD_VALUE, f"a {cmd.id} reads at most {MOD_INPUTS[cmd.id]} sources, "
                                      f"each an address, not {ins!r}")
        params = cmd.args.get("params", {})
        keys = {sp.key for sp in MOD_PARAMS[cmd.id]}
        if (not isinstance(params, dict) or set(params) - keys
                or not all(finite(v) for v in params.values())):
            return Refusal(BAD_VALUE, f"a {cmd.id}'s params are numbers by "
                                      f"{', '.join(sorted(keys))}, not {params!r}")

        spans = {sp.key: (sp.lo, sp.hi) for sp in MOD_PARAMS[cmd.id]}
        vals = {k: min(max(float(v), spans[k][0]), spans[k][1]) for k, v in params.items()}
        notes = [f"{k} {float(params[k]):g} is clamped to {v:g}, inside {spans[k][0]:g}…{spans[k][1]:g}"
                 for k, v in vals.items() if v != float(params[k])]

        def add() -> dict[str, Any]:
            m = table.add_modifier(cmd.id, ins, reg, **vals)
            return {"verb": cmd.verb, "id": m.id, "kind": m.kind, "notes": notes}
        return add
    m = table.modifier(cmd.id)
    if m is None:
        return Refusal(REFUSED, f"there is no modifier {cmd.id}")
    if cmd.verb == "remove_modifier":
        def remove() -> dict[str, Any]:
            table.remove_modifier(cmd.id, reg)
            return {"verb": cmd.verb, "id": cmd.id}
        return remove
    k, src = cmd.args.get("at"), cmd.args.get("source")
    if isinstance(k, bool) or not isinstance(k, int) or not 0 <= k < len(m.inputs):
        return Refusal(BAD_VALUE, f"{cmd.id} has no input {k!r}")
    if src == m.address:
        return Refusal(REFUSED, f"{cmd.id} may not read itself")
    if (src or "") == m.inputs[k]:
        return Refusal(REFUSED, f"{cmd.id}'s input {k} reads {src or 'nothing'} already")

    def wire() -> dict[str, Any]:
        notes = table.set_modifier_input(cmd.id, k, src, reg)
        return {"verb": cmd.verb, "id": cmd.id, "at": k, "notes": list(notes or ())}
    return wire


# ---- the table as the panel reads it ----

DORMANT_OFF_AIR = "dormant off air: lands when this deck is on air"
DORMANT_AWAY = "dormant: its controller is on the other deck"


def dormant_words(reg: Any, router: Any, b: Binding, p: Any) -> str | None:
    """The line under a row that is dormant because of which deck this is, or
    None. A deck off air's other rows act: they build the look there, out of
    the room's sight. Not for a row switched off or with no target, which say
    so already."""
    if p is None or not b.enabled:
        return None
    if not reg.lands(p):
        return DORMANT_OFF_AIR
    if router is None:
        return None
    # `lane`: as the pass reads it, a source qualified with the primary's own role is bare
    return DORMANT_AWAY if router.lane(b.source)[0] in router.sources.away_from(router) else None


def _reading(router: Any, source: str | None) -> float | None:
    """A source address's normalized reading this frame, None while it isn't
    live (NaN: a hand out of view)."""
    if not source or router is None:
        return None
    scheme, i = router.lane(source)
    vec = router.feeds.get(scheme)
    if vec is None or not 0 <= i < len(vec):
        return None
    u = float(vec[i])
    return None if math.isnan(u) else u


def _stale(asks: Sequence[Callable[[str], bool | None]], source: str | None) -> bool:
    """Whether `source` is a lane a client feeds that no client feeds now
    (stopped sending, or gone): the first device that answers for its
    scheme says (`ControlDevice.lane_stale`); False for any other source."""
    if not source:
        return False
    for ask in asks:
        got = ask(source)
        if got is not None:
            return bool(got)
    return False


def _at(router: Any, addrs: Sequence[str | None], addr: str | None) -> int:
    """Where `addr` is among `addrs`: the same string, else the same lane (a
    numeric ``hand:7`` is the entry that names its lane ``hand:right.y``);
    −1 when none."""
    if addr in addrs:
        return addrs.index(addr)
    if addr is None or router is None:
        return -1
    lane = router.lane(addr)
    if lane[1] < 0:
        return -1
    return next((k for k, a in enumerate(addrs) if a is not None and router.lane(a) == lane), -1)


def source_schemes(router: Any, table: Any = None) -> list[str]:
    """The continuous schemes a route's source combo offers, in order: the
    router's (the device registry's continuous schemes, `lfo`, then each
    listed device's feeds), then any other a performer row names, so a
    loadable patch's row on a device this Mac lacks still shows its
    source."""
    out = list(router.schemes())
    for b in (table if table is not None else router.table).routes():
        if b.head not in out:                     # its Router key, qualifier and all
            out.append(b.head)
    return out


def offered_sources(surface: Any, deck: Any, router: Any, table: Any) -> list[list[str]]:
    """[source, label] a route's source may be: each analyzer's lanes first,
    by its name and the band's, then each continuous scheme the router lists
    or a row names that is around (its device published labels, it is fed
    this frame, or a row names it), one entry per lane, addressed by name
    where its adapter publishes names. A lane published with an empty label
    is no lane."""
    if router is None:
        return []
    labels = getattr(router, "labels", {})
    schemes = source_schemes(router, table)
    audio = surface._audio(deck) if hasattr(surface, "_audio") else None
    find = getattr(audio, "analyzer", None)

    def listed(ident: str) -> Any:
        return find(ident) if find is not None else None
    analyzers = [sc for sc in schemes if base_scheme(sc) == "lane"]
    words = {}
    for sc in analyzers:
        ident = sc.partition(QUALIFIER)[2]
        lst = listed(ident)
        words[sc] = lst.label if lst is not None else ident
    out: list[list[str]] = []
    for scheme in analyzers:
        ident = scheme.partition(QUALIFIER)[2]
        who = words[scheme]
        if who != ident and list(words.values()).count(who) > 1:
            who = f"{who} ({ident})"
        lst = listed(ident)
        names = list(labels.get(scheme) or (lst.chain.band_names if lst is not None else []))
        named = [b.index + 1 for b in table.bindings if b.head == scheme]
        n = len(names) or max(named, default=0)
        out += [[f"{scheme}:{i}", f"{who} {names[i] if i < len(names) else i}"] for i in range(n)]
    for scheme in schemes:
        if scheme in analyzers:
            continue
        names = labels.get(scheme) or []
        vec = router.feeds.get(scheme)
        used = any(b.head == scheme for b in table.bindings)
        if not (names or vec is not None or used):
            continue
        named = [b.index + 1 for b in table.bindings if b.head == scheme]
        n = len(names) or (len(vec) if vec is not None else 0) or max(named, default=0)
        out += [[router.address(scheme, i), f"{scheme} {names[i] if i < len(names) else i}"]
                for i in range(n) if not (i < len(names) and names[i] == "")]
    return out


def _route_cells(router: Any, table: Any, reg: Any, b: Binding, srcs: list[str],
                 gates: list[str | None]) -> dict[str, Any]:
    p = reg.get(b.target)
    feel = None if router is None else router.source_feel(b.scheme)
    on = b.motion is not None and b.motion.on
    return {"source": b.source, "target": b.target, "op": b.op, "depth": b.value,
            "rest": b.rest, "rest_auto": router.rest_of(b.source) if router is not None else 0.5,
            "scale": b.scale, "when": b.when, "enabled": bool(b.enabled), "scheme": b.scheme,
            "feel": None if b.motion is None else b.motion.to_json(),
            "feel_auto": feel.describe() if feel is not None and feel.on else None,
            "words": router.describe(b) if router is not None else b.describe(),
            "label": None if p is None else (p.label or b.target), "exists": p is not None,
            "modulatable": bool(p is not None and p.modulatable),
            "wraps": bool(p is not None and p.wrap), "whole_circle": whole_circle(b.source),
            "scaled": [mid for mid, _ in table.depth_subs(b)],
            "dormant": dormant_words(reg, router, b, p),
            "reading": _reading(router, b.source),
            "felt": router.felt_now(b) if on and router is not None else None,
            "at_source": _at(router, srcs, b.source), "at_gate": _at(router, gates, b.when)}


def routing(surface: Any, by: Any) -> dict[str, Any]:
    """`by`'s deck's table as the panel draws it, read now: ``routes``,
    each its cells (`_route_cells`: source, target, op, depth, rest and its
    source's own, scale, gate, feel and its source's own, the router's
    words, the target's label and whether it exists, is modulatable and
    wraps, the macros scaling it, why it is dormant, its source's reading and
    what its feel makes of it this frame, whether its source is a client's
    lane no client feeds now (``stale``: its client stopped or went), and where its source and gate are
    among ``sources`` and ``gates``); ``sources``, [address, label] a route
    may read (`offered_sources`); ``gates``, [address, label] a row may be
    gated by; ``macros``, each macro param's ``label`` and ``subs`` (a base
    subscriber's ``base``, a depth one's ``route`` [source, target], ``lo``,
    ``hi``); ``shared``, each param more than one macro base-subscribes, and
    the macros; ``modifiers``, each its ``id``, ``n``, ``kind``, ``inputs``
    and where each is among ``sources`` and the other modifiers' lanes,
    its output ``address`` and kind of output, its ``params`` the registry
    has, its ``output`` and first input's reading this frame, how ``loud`` the
    note a keys one reads is (None: its input says no loudness), and a smooth
    one's ``feel``; ``mod_sources``, [address, label] a modifier's input may
    read (the route sources but the modifiers', then each modifier's lane);
    ``sinks``, each its source, target, ``enabled`` and
    words; ``dropped``, the rows the last load dropped, in words; and
    ``notes``, what the head says of the table until the next edit:
    ``dropped``, each row the referee refused from the last load and why
    ("source → target: why"), ``table``, what a migration dropped or moved,
    and ``loops``, each cable the patch keeps off to break a loop no delay
    breaks; ``router``, whether the deck has a router to route through; and
    the listening tags and named inputs (`listens.read`).
    All empty with no table."""
    deck = surface.deck_of(by)
    table = table_of(deck)
    router = getattr(deck, "router", None)
    if table is None:
        return {"routes": [], "sources": [], "gates": [], "macros": {}, "shared": {},
                "modifiers": [], "mod_sources": [], "sinks": [], "dropped": [],
                "notes": {"dropped": [], "table": [], "loops": []}, "router": router is not None,
                **listens.EMPTY}
    reg = deck.reg
    key = _structure_key(surface, deck, table, router, reg)
    held = surface.__dict__.setdefault("routing_reads", {}).get(id(deck))
    if held is None or held[0] != key:
        held = surface.__dict__["routing_reads"][id(deck)] = (
            key, _structure(surface, deck, table, router, reg), list(table.routes()),
            list(table.modifiers))
    _, out, routes, mods = held
    devs = surface._devices(deck) if hasattr(surface, "_devices") else getattr(deck, "devices", None)
    lane_stale: list[Any] = [          # each a `ControlDevice.lane_stale`
        f for d in getattr(devs, "devices", None) or ()
        if callable(f := getattr(d, "lane_stale", None))]
    for r, b in zip(out["routes"], routes):                 # what moves every frame
        feel = None if router is None else router.source_feel(b.scheme)
        on = b.motion is not None and b.motion.on
        r["reading"] = _reading(router, b.source)
        r["stale"] = _stale(lane_stale, b.source)
        r["felt"] = router.felt_now(b) if on and router is not None else None
        r["dormant"] = dormant_words(reg, router, b, reg.get(b.target))
        r["rest_auto"] = router.rest_of(b.source) if router is not None else 0.5
        r["feel_auto"] = feel.describe() if feel is not None and feel.on else None
    for got, m in zip(out["modifiers"], mods):
        got["output"] = _reading(router, m.address)
        got["input"] = _reading(router, m.inputs[0] if m.inputs else None)
        got["loud"] = _loudness(router, m)
        got["feel"] = smooth_motion(m.params).to_json() if m.kind == "smooth" else None
    dropped = getattr(table, "dropped", ()) or ()
    out["dropped"] = [b.describe() for b, _ in dropped]
    out["notes"] = {"dropped": [f"{b.source} → {b.target}: {why}" for b, why in dropped],
                    "table": [str(n) for n in getattr(table, "notes", ()) or ()],
                    "loops": [str(n) for n in getattr(router, "modgraph_notes", ()) or ()]}
    out["router"] = router is not None
    return out


def _loudness(router: Any, m: Any) -> float | None:
    """The `level` lane beside the heard note a `keys` modifier reads."""
    lane = loudness_of(m.inputs[0]) if m.kind == "keys" and m.inputs else None
    return None if lane is None else _reading(router, lane)


def _structure_key(surface: Any, deck: Any, table: Any, router: Any, reg: Any) -> tuple:
    """What the routing read's structure is read off: the table's rows, macros
    and modifiers and every route's, sink's and subscriber's cells (a cell
    written in place moves no serial), the registry's params, the router's lanes, names, feeds
    and gates, and the analyzers' names and bands."""
    cells = (tuple((b.source, b.target, b.op, b.value, b.rest, b.scale, b.when, b.enabled,
                    id(b.motion)) for b in table.bindings if b.op in MOD_OPS or b.is_sink),
             tuple((mid, m.label, tuple((x.base, x.depth, *x.stored(), x.window) for x in m.subs))
                   for mid, m in (getattr(table, "macros", {}) or {}).items()))
    if router is None:
        return (table_mark(table), getattr(reg, "serial", 0), cells)
    audio: Any = surface._audio(deck) if hasattr(surface, "_audio") else None
    lists: list[Any] = list(audio.listed()) if hasattr(audio, "listed") else []
    return (table_mark(table), getattr(reg, "serial", 0), cells, id(router),
            tuple(router.schemes()),
            tuple((k, tuple(v)) for k, v in getattr(router, "labels", {}).items()),
            tuple(sorted(getattr(router, "feeds", {}) or {})),
            tuple((k, tuple(v)) for k, v in getattr(router, "gates", {}).items()),
            tuple((getattr(x, "id", None), getattr(x, "label", None),
                   tuple(getattr(getattr(x, "chain", None), "band_names", ()) or ()))
                  for x in lists))


def _structure(surface: Any, deck: Any, table: Any, router: Any, reg: Any) -> dict[str, Any]:
    """The routing read but what moves every frame (`routing`)."""
    out: dict[str, Any] = {"modifiers": [], "dropped": []}
    sources = offered_sources(surface, deck, router, table)
    gates = [[router.address(scheme, i), lb] for scheme, lanes in
             getattr(router, "gates", {}).items() for i, lb in lanes] if router is not None else []
    srcs, gs = [a for a, _ in sources], [None, *(a for a, _ in gates)]
    out["sources"], out["gates"] = sources, gates
    out["routes"] = [_route_cells(router, table, reg, b, srcs, gs) for b in table.routes()]
    macros = getattr(table, "macros", {}) or {}
    ids = [p.id for p in reg.group("macro")] if hasattr(reg, "group") else []
    out["macros"] = {mid: {"label": macros[mid].label if mid in macros else "",
                           "subs": [{"base": s.base, "route": None if s.depth is None else list(s.depth),
                                     "lo": s.stored()[0], "hi": s.stored()[1],
                                     "window": s.window,
                                     "range": {k: range_id(mid, s.n, k) for k in RANGE_KEYS}}
                                    for s in
                                    (macros[mid].subs if mid in macros else [])]}
                     for mid in ids}
    by_base: dict[str, list[str]] = {}
    for mid, m in macros.items():
        for s in m.subs:
            if s.base is not None and mid not in by_base.setdefault(s.base, []):
                by_base[s.base].append(mid)
    out["shared"] = {pid: sorted(mids) for pid, mids in by_base.items() if len(mids) > 1}
    lanes = {x.address: f"mod {x.n} {x.kind}" for x in table.modifiers}
    for m in table.modifiers:
        offered = [a for a in srcs if not a.startswith("mod:")] + [
            a for a in lanes if a != m.address]
        out["modifiers"].append({
            "id": m.id, "n": m.n, "kind": m.kind, "inputs": list(m.inputs),
            "at_inputs": [_at(router, offered, a) if a else -1 for a in m.inputs],
            "address": m.address, "out": m.out,
            "params": [{"pid": f"{m.id}.{sp.key}", "label": sp.label, "kind": sp.kind}
                       for sp in MOD_PARAMS[m.kind] if f"{m.id}.{sp.key}" in reg],
            "output": _reading(router, m.address),
            "input": _reading(router, m.inputs[0] if m.inputs else None),
            "loud": _loudness(router, m)})
    out["mod_sources"] = [[a, lb] for a, lb in sources if not a.startswith("mod:")] + [
        [a, lb] for a, lb in lanes.items()]
    out["sinks"] = [{"source": b.source, "target": b.target, "enabled": bool(b.enabled),
                     "scheme": b.scheme,
                     "words": router.describe(b) if router is not None else b.describe()}
                    for b in table.sinks(enabled=False)]
    out.update(listens.read(deck, table, sources))
    return out
