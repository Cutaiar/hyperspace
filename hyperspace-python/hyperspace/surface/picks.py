"""The params a picker offers, read by rule: one read for every combo and
menu that lists params to choose from (ROUTING's target, scale, base and desk
combos; GRAPH's Route from ▸ and its macro picker).

`params(surface, by, rule, args)` lists `by`'s deck's params that `rule`
keeps, in registry order, as rows of values (`row`). The rules:

- ``any``: every param.
- ``route``: a route may land on it (`route_target`): modulatable, which no
  meta param is, and no alias.
- ``desk``: a desk control may be put on it (`desk_target`).
- ``pad``: a pad button may be put on it (`pad_target`): the desk's rule but
  for a meta param, which takes one.
- ``base``: a macro's base subscriber may name it: no trigger, no text, no
  macro, and `routing.base_refusal` None (a persisted, non-alias performance
  param).
- ``scale``: a route's scale may be it: a continuous **shared meta** param,
  no alias, less ``but`` (a row scaled by its own target strobes).
- ``macro``: the macro knobs; with ``free``, only those doing nothing yet (no
  label, no subscriber).
- ``node``: the params under canvas node ``node`` (`graphview.param_ids`),
  in that order.

``ids`` narrows any rule to those ids (one param's row: is it offered, and
why not), and ``but`` leaves one out. The rows are built once a registry's
`serial`, the table's macros (``macro``) and the arguments, and kept on the
surface, so a combo open for many frames reads a cached list.

`route_target`, `desk_target` and `pad_target` are the rules as predicates
over anything with a param's ``id``, ``kind`` and ``modulatable``, a
`ParamView` included: what a menu asks of the one param it is open on.
`undriven` says why a row standing on a param no lane may drive does
nothing."""

from __future__ import annotations

from typing import Any

from .. import graphview
from ..groupwords import group_word
from ..params import Kind, is_shared_meta_id, part_of
from ..routing import SAVE_PARAM, SHIFT_PARAM, base_refusal, meta_refusal
from ..routing import desk_target as _desk_rule
from .refusal import BAD_COMMAND, Refusal
from .rows import table_of

RULES = ("any", "route", "desk", "pad", "base", "scale", "macro", "node")
KEPT = 32       # cached lists per surface, before the cache is cleared


def route_target(p: Any) -> bool:
    """Can a route land on `p`? Modulatable, which no meta param is."""
    return bool(p.modulatable)


def desk_target(p: Any) -> bool:
    """Can a desk control be put on `p`? `routing.desk_target`: not text, not
    SHIFT's or SAVE's own param, not a meta param."""
    return _desk_rule(p)


def pad_target(p: Any) -> bool:
    """Can a pad button be put on `p`? `desk_target`'s rule but for a meta
    param, which takes one: a pad row is the meta controller's own, in
    `bindings.json`, and no loadable patch's."""
    return p.kind is not Kind.TEXT and p.id not in (SHIFT_PARAM, SAVE_PARAM)


def undriven(pid: str) -> str:
    """Why a row standing on `pid`, which no lane may drive, does nothing."""
    return f"{meta_refusal(pid) or f'{pid} is not modulatable'} — the row is dormant"


def row(p: Any) -> dict[str, Any]:
    """Param `p` as a picker draws it: ``id``, ``label`` (its id where it has
    none), ``group`` and its word (``group_word``), ``kind`` (`Kind`'s value),
    ``tip``, ``alias``, ``modulatable``, ``meta`` (why no row of a loadable
    patch may drive it, `routing.meta_refusal`; None: one may) and ``shared``
    (a shared meta param, one object on every deck)."""
    return {"id": p.id, "label": p.label or p.id, "group": p.group,
            "group_word": group_word(p.group) if p.group else "",
            "kind": p.kind.value, "tip": p.tip or "", "alias": bool(p.alias),
            "modulatable": bool(p.modulatable), "meta": meta_refusal(p.id),
            "shared": is_shared_meta_id(p.id)}


def _kept(rule: str, reg: Any, table: Any, args: dict[str, Any]) -> list[Any]:
    """The params `rule` keeps (see the module)."""
    if rule == "node":
        return [p for p in (reg.get(pid) for pid in graphview.param_ids(reg, args["node"]))
                if p is not None]
    if rule == "macro":
        macros = getattr(table, "macros", None) or {}
        return [p for p in reg.group("macro")
                if not args.get("free") or macros.get(p.id) is None or macros[p.id].empty]
    keep = {
        "any": lambda p: True,
        "route": lambda p: route_target(p) and not p.alias,
        "desk": desk_target,
        "pad": pad_target,
        "base": lambda p: (p.kind not in (Kind.TRIGGER, Kind.TEXT) and p.group != "macro"
                           and base_refusal(p.id, reg) is None),
        "scale": lambda p: (p.kind is Kind.CONTINUOUS and not p.alias
                            and part_of(p) == "shared_meta"),
    }[rule]
    return [p for p in reg if keep(p)]


def _bad(rule: Any, args: dict[str, Any]) -> Refusal | None:
    if rule not in RULES:
        return Refusal(BAD_COMMAND, f"no picker's rule is called {rule!r}; one of {', '.join(RULES)}")
    ids = args.get("ids")
    if ids is not None and (not isinstance(ids, (list, tuple))
                            or not all(isinstance(i, str) for i in ids)):
        return Refusal(BAD_COMMAND, "a picker's ids are a list of param ids")
    but = args.get("but")
    if but is not None and not isinstance(but, str):
        return Refusal(BAD_COMMAND, f"a picker leaves out a param by its id, not {but!r}")
    if not isinstance(args.get("free", False), bool):
        return Refusal(BAD_COMMAND, f"free is true or false, not {args['free']!r}")
    node = args.get("node")
    if (rule == "node" or node is not None) and not isinstance(node, str):
        return Refusal(BAD_COMMAND, "the node rule names a canvas node by its id")
    extra = set(args) - {"ids", "but", "free", "node"}
    if extra:
        return Refusal(BAD_COMMAND, f"a picker takes no {', '.join(sorted(extra))}")
    return None


def params(surface: Any, deck: Any, rule: Any, args: dict[str, Any]) -> list[dict[str, Any]] | Refusal:
    """`deck`'s params that `rule` keeps, as rows (`row`), narrowed by
    ``ids`` and less ``but``; refused for a rule or an argument it does not
    know. Kept on `surface` while the registry's `serial`, the table's
    macros and the arguments stand."""
    if (why := _bad(rule, args)) is not None:
        return why
    reg = deck.reg
    table = table_of(deck)
    ids = args.get("ids")
    key = (id(reg), getattr(reg, "serial", 0), rule, args.get("but"), bool(args.get("free")),
           args.get("node") if rule == "node" else None, None if ids is None else tuple(ids),
           (id(table), getattr(table, "macros_serial", 0)) if rule == "macro" else None)
    kept = surface.__dict__.setdefault("picks", {})
    hit = kept.get(key)
    if hit is not None and hit[0] is reg:
        return hit[1]
    got = _kept(rule, reg, table, args)
    if ids is not None:
        want = set(ids)
        got = [p for p in got if p.id in want]
    but = args.get("but")
    out = [row(p) for p in got if p.id != but]
    if len(kept) > KEPT:
        kept.clear()
    kept[key] = (reg, out)
    return out
