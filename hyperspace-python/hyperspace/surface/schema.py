"""The parameter surface's records: what one param is, in the schema
`tools/param_surface.py` dumps (`SCHEMA`, ``hyperspace.param-surface/1``) and
the control API's descriptions serve. One source for both, so a client and
the dump never disagree on a param's range, taper, choices or readout.

`param_record(p, names)` is one param's record: its id and id pattern, the
node it belongs to, kind, group, part, label, tip, range, taper and detents,
choices, its value as it stands (``default``, ``default_norm``,
``default_text``: the fresh value when the registry is fresh), readouts at the
ends, and the persist, modulatable and alias flags. `names` is
`named_tapers()`, built once: it reads the effect files for their `amount`
tapers, so it is never built a param at a time.

Imports `params`, `tapers`, `fx` and `view`."""

from __future__ import annotations

import math
import re
from typing import Any

from .. import fx as fxmod
from .. import tapers, view
from ..params import Kind, Param, part_of

SCHEMA = "hyperspace.param-surface/1"


def num(x: Any) -> Any:
    """A float as JSON can hold it: ±inf and NaN as strings, else rounded to
    9 significant figures so the dump is stable across platforms."""
    if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
        return x
    try:
        f = float(x)
    except (TypeError, ValueError):
        return str(x)
    if math.isnan(f):
        return "nan"
    if math.isinf(f):
        return "inf" if f > 0 else "-inf"
    return float(f"{f:.9g}")


def named_tapers() -> dict[int, str]:
    """Taper object id → the name it is kept under in `tapers` or `fx`, or
    `fx.amount_taper(hi)` for an effect's `amount` taper."""
    out: dict[int, str] = {}
    for mod, pre in ((tapers, "tapers"), (fxmod, "fx")):
        for k, v in vars(mod).items():
            if isinstance(v, tapers.Taper):
                out.setdefault(id(v), f"{pre}.{k}")
    for knob in tapers.KNOBS:
        out.setdefault(id(knob.t), f"tapers.KNOBS[{knob.key}]")
    for hi, made in amount_tapers().items():
        out.setdefault(id(made), f"fx.amount_taper({num(hi)})")
    return out


def taper_record(p: Param, names: dict[int, str]) -> dict | None:
    t = p.taper
    if t is None:
        return None
    name = names.get(id(t))
    marks: list[Any] = sorted({0, t.steps // 4, t.steps // 2, 3 * t.steps // 4, t.steps,
                    *([t.unity] if t.unity is not None else [])})
    return {"name": name, "steps": t.steps, "log": t.log, "unity": t.unity,
            "at": {str(m): num(t.map(m)) for m in marks}}


def amount_tapers() -> dict[float, tapers.Taper]:
    """The `amount` tapers `fx.amount_taper` has made, by their hi."""
    info = getattr(fxmod.amount_taper, "cache_info", None)
    out = {}
    if info is None:
        return out
    for spec in fxmod.FxState().files.values():
        for ps in spec.params:
            if ps.amount:
                out[ps.hi] = fxmod.amount_taper(ps.hi)
    return out


NUMBERED = re.compile(r"(?<=\.)[1-9][0-9]*(?=\.|$)")


def id_pattern(pid: str, owner: str | None) -> str:
    """`acid.1.mix` → `acid.<n>.mix`, `channel.a.rate` → `channel.<c>.rate`,
    `seq.2.7` → `seq.<n>.<n>`: the id with its instance parts as slots."""
    if owner is not None and owner.startswith("channel."):
        return "channel.<c>" + pid[len(owner):]
    return NUMBERED.sub("<n>", pid)


def node_of(pid: str) -> tuple[str | None, str]:
    """(the node a param is of, its kind) — an id-rule or effect node's by
    `view.node_owner`; else (None, the id's head)."""
    node = view.node_owner(pid)
    if node is None:
        return None, pid.split(".", 1)[0]
    head = node.split(".", 1)[0]
    if view.is_effect_kind(head):
        return node, f"effect:{head}"
    return node, head


def readout(p: Param, v: Any) -> str | None:
    try:
        return p.fmt(v)
    except Exception:  # noqa: BLE001 — a formatter given a value at its range's end it was not made for
        return None


def param_record(p: Param, names: dict[int, str]) -> dict:
    node, kind = node_of(p.id)
    rec: dict[str, Any] = {
        "id": p.id, "pattern": id_pattern(p.id, node), "node": node, "node_kind": kind,
        "kind": p.kind.value, "group": p.group, "part": part_of(p),
        "label": p.label, "tip": p.tip,
        "persist": p.persist, "modulatable": p.modulatable, "alias": p.alias,
    }
    if p.kind is Kind.CONTINUOUS:
        lo, hi = p._bounds()
        rec.update({
            "lo": num(lo), "hi": num(hi), "steps": p.steps,
            "curve": ("taper" if p.taper is not None else "log" if p.log else "linear"),
            "integer": p.integer, "wrap": p.wrap,
            "taper": taper_record(p, names), "widget": p.widget.value,
            "readout": {"lo": readout(p, lo), "hi": readout(p, hi)},
        })
    if p.kind is Kind.ENUM:
        try:
            rec["choices"] = list(p.names)
        except Exception:  # noqa: BLE001 — a live list over a stand-in
            rec["choices"] = None
        rec["choices_live"] = callable(p.choices)
    if p.kind is not Kind.TRIGGER:
        try:
            v = p.base
            rec["default"] = num(v) if p.kind is not Kind.TEXT else v
            rec["default_norm"] = num(p.norm) if p.kind is not Kind.TEXT else None
            rec["default_text"] = p.text()
        except Exception as e:  # noqa: BLE001 — a getter over a stand-in the headless build lacks
            rec["default"] = None
            rec["default_error"] = type(e).__name__
    return rec
