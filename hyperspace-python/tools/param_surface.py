"""Dump the parameter surface: every param the registry declares, and the
graph's words and wiring rules, as one JSON document.

    .venv/bin/python tools/param_surface.py OUT.json
    .venv/bin/python tools/param_surface.py --scope patch OUT.json
    .venv/bin/python tools/param_surface.py --scene loadable/kinetic/kinetic-tunnel.json OUT.json

The registry is `headless.make_app`'s (the registry, library and router with
the LFO, envelope and sequencer banks) over a scratch home, plus the meta
controller's declarations `Deck.build` hooks in (the tracker's settings, the
outputs' switches, the crossfader) and the panel's own `ui.*` params when
imgui imports. Onto it the tool declares one node of every id-rule kind
(`params.NODE_PARAMS`), a keyed node's black-is-clear knobs and media
channel `a`; every effect file already has its node `<file>.1` before a
graph lands (`fx.FxState`). Nothing outside the scratch home is read or
written but OUT.

Each param record: its id and id pattern, the node or head it belongs to,
kind, group, part, label, tip, range, taper and detents, choices, the
fresh value (the default), readouts at the ends, and the persist,
modulatable and alias flags. The graph part holds the node kinds, the port
types, what each kind makes and takes, each effect file's ports and knobs,
and the refusal templates `graph` words its refusals with.

`--scope patch` keeps the full record only for the performance part (what
a loadable patch holds: `params.PATCH_GROUPS`); a meta controller's param
is a row of `meta` (its id, kind, group, part and flags), no tip, range or
default.

`--scene` loads one loadable patch file the way the app does (copied into
the scratch library, `Library.load`) and writes its resolved state instead:
the graph section as landed, the routes, and for every performance param
its base, norm and readout and the performer row that owns it, if one does
(`Bindings.owner`, worded by `Router.describe`).

The output is deterministic for a given tree: run it twice, get the same
bytes.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hyperspace import fx as fxmod
from hyperspace import graph as rgraph
from hyperspace import graphview, headless, params, tapers, view
from hyperspace.params import Kind

SCHEMA = "hyperspace.param-surface/1"
USAGE = "usage: param_surface.py [--scope all|patch] OUT.json | --scene PATCH.json OUT.json"


def _num(x: Any) -> Any:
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


def _named_tapers() -> dict[int, str]:
    """Taper object id → the name it is kept under in `tapers` or `fx`."""
    out: dict[int, str] = {}
    for mod, pre in ((tapers, "tapers"), (fxmod, "fx")):
        for k, v in vars(mod).items():
            if isinstance(v, tapers.Taper):
                out.setdefault(id(v), f"{pre}.{k}")
    for knob in tapers.KNOBS:
        out.setdefault(id(knob.t), f"tapers.KNOBS[{knob.key}]")
    return out


def _taper(p: params.Param, names: dict[int, str]) -> dict | None:
    t = p.taper
    if t is None:
        return None
    name = names.get(id(t))
    if name is None:
        for hi, cached in _amount_tapers().items():
            if cached is t:
                name = f"fx.amount_taper({_num(hi)})"
    marks = sorted({0, t.steps // 4, t.steps // 2, 3 * t.steps // 4, t.steps,
                    *([t.unity] if t.unity is not None else [])})
    return {"name": name, "steps": t.steps, "log": t.log, "unity": t.unity,
            "at": {str(m): _num(t.map(m)) for m in marks}}


def _amount_tapers() -> dict[float, tapers.Taper]:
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


_NUMBERED = re.compile(r"(?<=\.)[1-9][0-9]*(?=\.|$)")


def _pattern(pid: str, owner: str | None) -> str:
    """`acid.1.mix` → `acid.<n>.mix`, `channel.a.rate` → `channel.<c>.rate`,
    `seq.2.7` → `seq.<n>.<n>`: the id with its instance parts as slots."""
    if owner is not None and owner.startswith("channel."):
        return "channel.<c>" + pid[len(owner):]
    return _NUMBERED.sub("<n>", pid)


def _owner(pid: str) -> tuple[str | None, str]:
    """(the node a param is of, its kind) — an id-rule or effect node's by
    `view.node_owner`; else (None, the id's head)."""
    node = view.node_owner(pid)
    if node is None:
        return None, pid.split(".", 1)[0]
    head = node.split(".", 1)[0]
    if view.is_effect_kind(head):
        return node, f"effect:{head}"
    return node, head


def _readout(p: params.Param, v: Any) -> str | None:
    try:
        return p.fmt(v)
    except Exception:  # noqa: BLE001 — a formatter given a value at its range's end it was not made for
        return None


def param_record(p: params.Param, names: dict[int, str]) -> dict:
    node, kind = _owner(p.id)
    rec: dict[str, Any] = {
        "id": p.id, "pattern": _pattern(p.id, node), "node": node, "node_kind": kind,
        "kind": p.kind.value, "group": p.group, "part": params.part_of(p),
        "label": p.label, "tip": p.tip,
        "persist": p.persist, "modulatable": p.modulatable, "alias": p.alias,
    }
    if p.kind is Kind.CONTINUOUS:
        lo, hi = p._bounds()
        rec.update({
            "lo": _num(lo), "hi": _num(hi), "steps": p.steps,
            "curve": ("taper" if p.taper is not None else "log" if p.log else "linear"),
            "integer": p.integer, "wrap": p.wrap,
            "taper": _taper(p, names), "widget": p.widget.value,
            "readout": {"lo": _readout(p, lo), "hi": _readout(p, hi)},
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
            rec["default"] = _num(v) if p.kind is not Kind.TEXT else v
            rec["default_norm"] = _num(p.norm) if p.kind is not Kind.TEXT else None
            rec["default_text"] = p.text()
        except Exception as e:  # noqa: BLE001 — a getter over a stand-in the headless build lacks
            rec["default"] = None
            rec["default_error"] = type(e).__name__
    return rec


def _meta(reg) -> list[str]:
    """The meta controller's declarations `Deck.build`'s hooks make, as the
    headless rig makes them: the tracker's settings, the outputs' switches,
    the crossfader, and the panel's `ui.*` when imgui imports. Returns what
    could not be declared, in words."""
    missing = []
    from types import SimpleNamespace

    from hyperspace import hands
    from hyperspace.deck import Mix, register_xfade
    from hyperspace.overlay import Output
    hands.register(reg, hands.HandSettings.from_config({}))
    Output(None, None).register(reg)
    register_xfade(reg, Mix())
    try:
        from hyperspace.ui import Panel
        Panel._register_panel_params(SimpleNamespace(reg=reg, open=True, cheatsheet=True,
                                                     desk=True, page=1))
    except Exception as e:  # noqa: BLE001 — imgui or a font missing here
        missing.append(f"ui.* (the panel's own params): {type(e).__name__}")
    return missing


def _nodes(reg) -> dict[str, list[str]]:
    """One node of every id-rule kind declared, the shape's already there;
    a keyed node's knobs; channel `a`. → kind → the ids declared."""
    out: dict[str, list[str]] = {}
    for kind in params.NODE_PARAMS:
        if kind == params.KEY_GROUP:
            continue
        name = f"{kind}.1"
        if kind == view.SHAPE_KIND:
            out[kind] = [p.id for p in reg if params.node_of_param(p.id) == name]
            continue
        out[kind] = params.declare_nodes(reg, kind, [name])
    out[params.KEY_GROUP] = params.declare_keys(reg, ["delay.1"])
    out["channel"] = params.declare_channels(reg, "a")
    return out


def _effects() -> dict[str, dict]:
    st = fxmod.FxState()
    out = {}
    for name in sorted(st.files):
        spec = st.files[name]
        makes, takes = fxmod.ports(spec)
        out[name] = {
            "label": spec.label, "tip": spec.tip, "family": spec.family,
            "makes": makes, "takes": dict(sorted(takes.items())), "aux": spec.aux,
            "hook": spec.hook, "default_mix": spec.mix, "default_speed": spec.speed,
            "blend": fxmod.BLENDS[spec.blend],
            "pads": [{"keys": list(pd.keys), "label": pd.label} for pd in spec.pads],
            "clocks": [{"uniform": c.uniform, "rate": c.rate, "period": _num(c.period)}
                       for c in spec.clocks],
        }
    out["_errors"] = dict(sorted(st.errors.items()))
    return out


def _templates(mod) -> dict[str, str]:
    """A module's refusal templates and words: its upper-case string
    constants that read as a sentence."""
    return {k: v for k, v in sorted(vars(mod).items())
            if k.isupper() and isinstance(v, str) and " " in v}


def graph_words() -> dict:
    insert = getattr(graphview, "INSERT_PORTS", None)
    return {
        "graph_words": list(view.GRAPH_WORDS),
        "id_rule_kinds": list(view.ID_RULE_KINDS),
        "entry_kinds": sorted(rgraph.NODE_KINDS),
        "frame_kinds": list(rgraph.FRAME_KINDS),
        "declared_by_entry": list(rgraph.DECLARED),
        "port_types": list(rgraph.PORT_TYPES),
        "makes": {k: v for k, v in rgraph.WIRED_MAKES.items()},
        "takes": {k: dict(v) for k, v in rgraph.WIRED_TAKES.items()},
        "many_ports": sorted(rgraph.MANY_PORTS),
        "pins": dict(rgraph.PINS), "segment_pins": dict(rgraph.SEGMENT_PINS),
        "switch_ports": list(rgraph.SWITCH_PORTS),
        "bus_ports": list(rgraph.BUS_PORTS),
        "composite_blends": list(rgraph.BLENDS),
        "effect_blends": list(fxmod.BLENDS),
        "effect_reserved_keys": sorted(fxmod.RESERVED),
        "max_slots": rgraph.MAX_SLOTS,
        "media_channels": rgraph.MEDIA_CHANNELS,
        "insert_ports": ({k: list(v) if isinstance(v, (tuple, list)) else v
                          for k, v in insert.items()} if isinstance(insert, dict) else None),
        "starters": [list(s) for s in getattr(graphview, "STARTERS", ())],
        "hovers": dict(getattr(graphview, "HOVERS", {})),
        "refusals": {"graph": _templates(rgraph)},
    }


def build(scope: str = "all") -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        home.mkdir()
        before = os.environ.get("HYPERSPACE_HOME")
        os.environ["HYPERSPACE_HOME"] = str(home)
        try:
            app = headless.make_app(home)
            reg = app.reg
            missing = _meta(reg)
            nodes = _nodes(reg)
            names = _named_tapers()
            recs = [param_record(p, names) for p in reg]
            meta = None
            if scope == "patch":
                meta = [_bare(r) for r in recs if r["part"] != "patch"]
                recs = [r for r in recs if r["part"] == "patch"]
        finally:
            if before is None:
                os.environ.pop("HYPERSPACE_HOME", None)
            else:
                os.environ["HYPERSPACE_HOME"] = before
    recs.sort(key=lambda r: r["id"])
    counts = {"params": len(recs) + len(meta or ())}
    return {
        "schema": SCHEMA,
        "scope": scope,
        "made_by": "tools/param_surface.py",
        "not_declared": missing,
        "counts": counts | {"by_kind": _count(recs, "kind"), "by_part": _count(recs, "part"),
                            **({} if meta is None else {"meta": len(meta)})},
        "node_params": {k: len(v) for k, v in sorted(nodes.items())},
        "params": compact(recs),
        **({} if meta is None else {"meta": {"columns": list(META_COLUMNS),
                                             "rows": sorted(meta)}}),
        "effects": _effects(),
        "graph": graph_words(),
    }


COLUMNS = ("id", "pattern", "node", "node_kind", "kind", "group", "part", "label", "tip",
           "flags", "lo", "hi", "steps", "curve", "taper", "readout", "choices", "default",
           "default_norm", "default_text")
# `flags`: one letter per flag that holds, in this order
FLAGS = (("p", "persist"), ("m", "modulatable"), ("a", "alias"), ("i", "integer"),
         ("w", "wrap"), ("l", "choices_live"), ("k", "widget is a knob"))


def _flags(r: dict) -> str:
    on = {"p": r["persist"], "m": r["modulatable"], "a": r["alias"],
          "i": r.get("integer"), "w": r.get("wrap"), "l": r.get("choices_live"),
          "k": r.get("widget") == "knob"}
    return "".join(c for c, _ in FLAGS if on[c])


def compact(recs: list[dict]) -> dict:
    """The records as a table, one row per param in `COLUMNS` order: its
    tip, taper and choices kept once each and named by index, its booleans
    as `flags` letters (`FLAGS`)."""
    tips: list[str] = []
    tip_at: dict[str, int] = {}
    taps: list[dict] = []
    tap_at: dict[str, int] = {}
    choices: list[list] = []
    choice_at: dict[str, int] = {}
    rows: list[list] = []
    for r in recs:
        r = dict(r)
        t = r.get("tip") or ""
        if t not in tip_at:
            tip_at[t] = len(tips)
            tips.append(t)
        r["tip"] = tip_at[t]
        tp = r.get("taper")
        if tp is not None:
            key = json.dumps(tp, sort_keys=True)
            if key not in tap_at:
                tap_at[key] = len(taps)
                taps.append(tp)
            r["taper"] = tap_at[key]
        r["flags"] = _flags(r)
        if r["pattern"] == r["id"]:
            r["pattern"] = None
        ro = r.get("readout")
        if ro is not None:
            r["readout"] = [ro["lo"], ro["hi"]]
        ch = r.get("choices")
        if ch is not None:
            key = json.dumps(ch)
            if key not in choice_at:
                choice_at[key] = len(choices)
                choices.append(ch)
            r["choices"] = choice_at[key]
        row = [r.get(c) for c in COLUMNS]
        while row and row[-1] is None:
            row.pop()
        rows.append(row)
    return {"columns": list(COLUMNS),
            "legend": {"flags": dict(FLAGS),
                       "pattern": "null when the id is its own pattern",
                       "tip, taper, choices": "an index into tips, tapers, choices",
                       "readout": "the readout at lo and at hi",
                       "rows": "trailing nulls dropped"},
            "rows": rows, "tips": tips, "tapers": taps, "choices": choices}


META_COLUMNS = ("id", "kind", "group", "part", "flags")


def _bare(r: dict) -> list:
    """A meta controller's param as `--scope patch` keeps it, in
    `META_COLUMNS`: what it is and its flags, no tip, range or default (the
    list of what a patch's client may not write)."""
    return [r["id"], r["kind"], r["group"], r["part"], _flags(r)]


def _count(recs, key) -> dict:
    out: dict[str, int] = {}
    for r in recs:
        out[str(r[key])] = out.get(str(r[key]), 0) + 1
    return dict(sorted(out.items()))


def scene(path: Path) -> dict:
    """The resolved state of loadable patch `path`, loaded as the app loads it."""
    import shutil

    from hyperspace import loadable
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        (home / loadable.GROUP).mkdir(parents=True)
        before = os.environ.get("HYPERSPACE_HOME")
        os.environ["HYPERSPACE_HOME"] = str(home)
        try:
            stem = Path(path).stem
            shutil.copyfile(path, home / loadable.GROUP / f"{stem}.json")
            app = headless.make_app(home)
            unknown = list(app.lib.load(loadable.GROUP, stem) or [])
            reg, table, router = app.reg, app.router.table, app.router
            values = []
            for p in sorted(reg, key=lambda q: q.id):
                if params.part_of(p) != "patch" or p.kind is Kind.TRIGGER:
                    continue
                row = table.owner(p.id)
                values.append([p.id, _num(p.base) if p.kind is not Kind.TEXT else p.base,
                               _num(p.norm) if p.kind is not Kind.TEXT else None, p.text(),
                               None if row is None else row.source,
                               None if row is None else router.describe(row)])
            graph = app.loaded_patch.graph.spec.to_json()
            routes = [b.to_json() for b in table.routes()]
        finally:
            if before is None:
                os.environ.pop("HYPERSPACE_HOME", None)
            else:
                os.environ["HYPERSPACE_HOME"] = before
    return {
        "schema": SCHEMA + "+scene",
        "made_by": "tools/param_surface.py --scene",
        "file": str(Path(path).as_posix()),
        "notes": list(app.loaded_patch.notes), "unknown": unknown,
        "graph": graph,
        "routes": routes,
        "values": {"columns": ["id", "base", "norm", "text", "owner", "owner_words"],
                   "rows": values},
    }


def main(argv: list[str]) -> int:
    if len(argv) == 4 and argv[1] == "--scene":
        doc = scene(Path(argv[2]))
        Path(argv[3]).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
        print(f"{len(doc['values']['rows'])} values → {argv[3]}")
        return 0
    scope = "all"
    if len(argv) == 4 and argv[1] == "--scope" and argv[2] in ("all", "patch"):
        scope, argv = argv[2], [argv[0], argv[3]]
    if len(argv) != 2:
        print(USAGE)
        return 2
    doc = build(scope)
    Path(argv[1]).write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
                             + "\n")
    print(f"{doc['counts']['params']} params → {argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
