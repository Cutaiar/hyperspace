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

`fader_marks(p, spec)` is how a continuous param's control is drawn: its
class (`polarity`), detent, notches and ticks, from its range, its taper and
its effect file's `@param` line (`effect_spec`).

Imports `params`, `tapers`, `fx` and `view`."""

from __future__ import annotations

import math
import re
from typing import Any

from .. import fx as fxmod
from .. import tapers, view
from ..params import Kind, Param, part_of
from ..paramspec import Widget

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
            if p.widget is Widget.RADIO:
                rec["widget"] = p.widget.value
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


# ---- how a continuous param's fader is drawn ----
#
# What kind of quantity a range is says where its fill starts, where its
# detent is and whether it has steps. A panel draws the marks; the engine
# says them, since the class reads the effect file's `@param` line.

UNIPOLAR, BIPOLAR, UNITY = "unipolar", "bipolar", "unity"


def polarity(lo: float, hi: float, log: bool, default: float | None, said: str = "") -> str:
    """A continuous range's class: `said` when the effect file says it
    (`bipolar` / `unipolar` on its `@param` line); else BIPOLAR for a range
    across 0 whose default is 0 (or unknown: a param that is no effect's
    has none to read); UNITY for a multiplier whose default is 1 in the
    middle of its range, linear about 1 (lo + hi = 2: Hue cycle's
    saturation) or log about 1 (lo · hi = 1: Kaleidoscope's zoom, Blocks'
    aspect); else UNIPOLAR."""
    if said in (BIPOLAR, UNIPOLAR):
        return said
    if not log and lo < 0 < hi and (default is None or default == 0):
        return BIPOLAR
    if default == 1 and lo < 1 < hi and (math.isclose(lo * hi, 1.0) if log
                                          else math.isclose(lo + hi, 2.0)):
        return UNITY
    return UNIPOLAR


def effect_spec(p: Param, files: Any) -> Any:
    """The effect file's `@param` behind `p` (`fx.ParamSpec`), or None for a
    param that is no effect's own uniform; `files` the effects' files
    (`FxState.files`)."""
    if view.effect_owner(p.id) is None or not files:
        return None
    got = fxmod.param_of(p.id, files)
    if got is None:
        return None
    spec, key = got
    return next((q for q in spec.params if q.key == key), None)


def fader_marks(p: Param, spec: Any = None) -> dict[str, Any]:
    """How `p`'s fader is drawn, from its range, its taper and its effect
    file's `@param` line `spec` (`effect_spec`):

    - ``polarity``: UNIPOLAR (filled from the left), BIPOLAR (symmetric,
      neutral at 0: filled from a detent there) or UNITY (a multiplier
      neutral at 1: filled from a detent there);
    - ``origin``: the throw fraction the fill starts from;
    - ``detent``: the throw fraction a drag snaps to (None: none), and
      ``neutral`` the value there, or on a taper the position;
    - ``notches``: the throw fractions marked above and below the track:
      the detent, and a taper's unity;
    - ``lo``, ``hi``: an untapered integer's whole range, ticked; 0, 0 else;
    - ``home``: the throw fraction a double-click returns it to: its
      detent, else an effect's file default, else None;
    - ``log_range``: [lo, hi] when its throw is logarithmic and starts above
      0, for a knob's scale ticks; else None."""
    log = bool(p.log or (p.taper is not None and p.taper.log and p.lo > 0))
    pol = polarity(p.lo, p.hi, log, None if spec is None else spec.default,
                   "" if spec is None else spec.polarity)
    steps = p.taper.steps if p.taper is not None else 0
    lo = hi = 0
    if p.integer and p.taper is None:
        lo, hi = int(p.lo), int(p.hi)
    detent: float | None = None
    neutral: float | None = None
    if pol != UNIPOLAR:
        neutral = 0.0 if pol == BIPOLAR else 1.0
        if not p.lo < neutral < p.hi:        # said bipolar on a range off zero: its middle
            neutral = (p.lo + p.hi) / 2
        try:
            detent = min(max(float(p._norm_of(neutral)), 0.0), 1.0)
        except Exception:  # noqa: BLE001 — a taper that cannot place it: no detent
            detent = None
        if detent is not None and steps:
            neutral = round(detent * steps)  # a taper snaps to a position
            detent = neutral / steps
        if detent is None:
            neutral = None
    notches: tuple[float, ...] = () if detent is None else (detent,)
    if p.taper is not None and p.taper.unity is not None and steps:
        u = p.taper.unity / steps
        if detent is None or abs(u - detent) > 1e-9:
            notches += (u,)
    home = detent
    if home is None and spec is not None:
        try:
            home = min(max(float(p._norm_of(spec.default)), 0.0), 1.0)
        except Exception:  # noqa: BLE001 — a default the param cannot place
            home = None
    log_range = ([float(p.lo), float(p.hi)]
                 if p.lo > 0 and (p.log or (p.taper is not None and p.taper.log)) else None)
    return {"polarity": pol, "origin": 0.0 if detent is None else detent, "detent": detent,
            "neutral": neutral, "notches": list(notches), "lo": lo, "hi": hi, "home": home,
            "log_range": log_range}
