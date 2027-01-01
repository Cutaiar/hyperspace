"""What a client reads of the effect nodes: one node as its strip draws it,
and where every effect's paths end on the loaded graph.

- **An effect** (`effect`) is one effect node of a client's deck as its
  file declares it and as it runs now: its node id, its file's name and
  its label, its tip, its annotated params (key, label, a choice's names),
  whether it has a clock (``timed``: `fx.EffectSpec.timed`),
  the keys its Python half adds (``extras``: `fx.extras`)
  and the key they are drawn above (``extras_above``: `fx.extras_above`), the
  sections its strip is set out in (``sections``: `fx.sections`) and what the half
  says of the node now (``reading``: `fx.reading`, which works a little at each read,
  so only while a strip asks),
  its pads (`@pair`, `@volume`: their keys and label), why its file does
  not load or compile (``error``, "" when it does) and whether the faces
  draw (``faces``: some shape node's faces are on, or there is no shape
  node). Its values are its params', read as any param's.
- **The ends** (`groups`, `ends`) are the effect nodes of a graph grouped
  by where their paths end, in the words the strip's title says them:
  **Run** (in wire order), **→ faces**, **→ pattern media**, **→ output N**,
  **→ <effect> aux**, any other end, **fed by nothing** (nothing wired into
  its input, so the builder never builds it: `graph.hungry`; a generator,
  `graph.runs_unfed`, is never there) and **reaches nothing**. An effect
  behind a switch ends where the switch's destination does; one that ends
  in two places is in each group.

- **The errors** (`errors`): every effect node whose file does not load
  or compile, by its name, and why.

All are reads: every role may ask, in process (the wire's ops do not
carry them). Imports `graph`'s word functions and
`view`'s node kinds; the deck is duck-typed."""

from __future__ import annotations

import time
from typing import Any

from ..fx import extras, extras_above, reading, sections
from ..graph import (
    _PICTURE_PORTS,
    FACE_PORTS,
    FED_BY_NOTHING,
    FIELD_PORT,
    effect_of,
    hungry,
    is_knob_port,
    overlay_composites,
    run_back,
    slot_name,
    wire_node_kind,
)
from ..view import PATTERN_KIND, SHAPE_KIND, ShapeState
from .refusal import NO_NODE, Refusal

# the groups `groups` makes, as their headers say them
RUN = "Run"
FACES = "→ faces"
PATTERN = "→ pattern media"
UNREACHED = "reaches nothing"
UNFED = FED_BY_NOTHING      # nothing wired into its input, so never built (`graph.hungry`)
# a picture port's sink → the group it ends in (an output, an aux: by name;
# any shape's faces and any pattern's media by their port, `_end_of`)
_ENDS = {"fx.image": RUN, "output.all.image": RUN}     # (a wired frame's run's end)
_PORT_ENDS = {**{(SHAPE_KIND, p): FACES for p in FACE_PORTS}, (PATTERN_KIND, "media"): PATTERN}


def groups(spec, overlays: frozenset[str] = frozenset()) -> list[tuple[str, list[str]]]:
    """The effect instances of graph `spec` (a `graph.GraphSpec`; None for
    none) grouped by where their path ends, in this order: `Run` (the
    effects wired one after another into All outputs' picture, seen
    through the hands overlay groups' composites `overlays`:
    `graph.run_back`), `→ faces`, `→ pattern media`, `→ output <n>` by n,
    `→ <effect> aux` by effect, any other end, `fed by nothing`
    (`graph.hungry`: wired onward with nothing into its input, so never
    built, wherever its path leads — said so rather than as if it ran) and
    `reaches nothing` last. A path is followed through effects' `image`
    inputs and through switches (to their destination, whatever their
    pick: what is wired counts); an effect ending in two places is in each
    group; within a group the effects are in path order, the head first.
    Empty groups are left out. Pure: it reads the spec alone; a slot groups
    with its wires."""
    if spec is None:
        return []

    def kind_of(name: str) -> str | None:
        return wire_node_kind(name)
    # (the picture ports `graph.reaches` follows, and the field ports: a field
    # into Displace's `field`, or into a knob, reaches what that effect reaches.
    # A value port carries none)
    wires = [w for w in spec.all_wires()
             if w.port in _PICTURE_PORTS or w.port == FIELD_PORT
             or is_knob_port(w.node, kind_of(w.node), w.port)]
    names = {e.name for e in spec.effects}
    for w in wires:
        names.update(effect_of(n) for n in (w.src, w.node) if kind_of(n) == "slot")
    # (an effect's pictures are its slots: its paths start at each of them)
    slots_of: dict[str, set[str]] = {n: {slot_name(n, 1)} for n in names}
    for e in spec.effects:
        slots_of.setdefault(e.name, set()).update(x.name for x in e.slot_list())
    for w in wires:
        for n in (w.src, w.node):
            if kind_of(n) == "slot":
                slots_of.setdefault(effect_of(n), set()).add(n)
    out_of: dict[str, list] = {}
    for w in wires:
        out_of.setdefault(w.src, []).append(w)
    run = [effect_of(x) for x in run_back(spec, "output.all.image", overlays)]
    ends: dict[str, dict[str, int]] = {}      # effect → its ends → its distance from each

    def follow(node: str, seen: frozenset[str]) -> dict[str, int]:
        got: dict[str, int] = {}
        for w in out_of.get(node, ()):
            kind, port = kind_of(w.node), w.port
            if w.node in seen:
                continue
            if kind == "effect":
                # (a field into a knob reaches where every slot of that effect goes)
                for slot in sorted(slots_of.get(w.node, ())):
                    if slot in seen:
                        continue
                    for end, d in follow(slot, seen | {slot}).items():
                        got[end] = min(got.get(end, d + 1), d + 1)
                continue
            if kind in ("switch", "composite", "slot") and port != "aux":
                for end, d in follow(w.node, seen | {w.node}).items():
                    got[end] = min(got.get(end, d + 1), d + 1)
                continue
            end = _end_of(w.dst, kind, w.node, port)
            got[end] = min(got.get(end, 1), 1)
        return got

    for name in names:
        got: dict[str, int] = {}
        for slot in sorted(slots_of[name]):
            for end, d in follow(slot, frozenset({slot})).items():
                got[end] = min(got.get(end, d), d)
        ends[name] = got
    by: dict[str, list[str]] = {}
    unfed = {effect_of(x) for x in hungry(spec)}    # never built, wherever its path leads
    for name in sorted(names):
        for end in ({UNFED: 0} if name in unfed else ends[name] or {UNREACHED: 0}):
            by.setdefault(end, []).append(name)
    for end, members in by.items():
        if end == RUN:
            members.sort(key=lambda n: (run.index(n) if n in run else len(run), n))
        else:                                  # the head first: the farthest from the sink
            members.sort(key=lambda n: (-ends[n].get(end, 0), n))
    return [(end, by[end]) for end in sorted(by, key=_group_key)]


def _end_of(dst: str, kind: str | None, node: str, port: str) -> str:
    """The group a wire into `dst` ends a path in."""
    if dst in _ENDS:
        return _ENDS[dst]
    got = _PORT_ENDS.get((kind, port)) if kind is not None else None
    if got is not None:
        return got
    if kind == "output":
        return f"→ output {node.partition('.')[2]}"
    if port == "aux":
        return f"→ {effect_of(node)} aux"
    return f"→ {node}"


def _group_key(end: str) -> tuple:
    fixed = {RUN: 0, FACES: 1, PATTERN: 2}
    if end in fixed:
        return (fixed[end], 0, "")
    if end == UNREACHED:
        return (9, 0, "")
    if end == UNFED:
        return (8, 0, "")
    if end.startswith("→ output "):
        n = end[len("→ output "):]
        return (4, int(n) if n.isdecimal() else 0, n)
    if end.endswith(" aux"):
        return (5, 0, end)
    return (6, 0, end)


def ends(deck: Any) -> list[list[Any]]:
    """`groups` of `deck`'s loaded graph, seen through its hands overlay
    groups (`graph.overlay_composites`), each a ``[title, [effect ids]]``;
    [] with no graph landed."""
    lp = getattr(deck, "loaded_patch", None)
    gs = getattr(lp, "graph", None)
    return [[title, list(names)] for title, names in
            groups(getattr(gs, "spec", None), overlay_composites(lp))]


def effect(deck: Any, name: Any) -> dict[str, Any] | Refusal:
    """Effect node `name` of `deck` (`acid.2`), as the module says. Refused
    on a deck with no renderer, or one whose effects hold no node `name`."""
    chain = getattr(getattr(deck, "renderer", None), "fx", None)
    fx = getattr(chain, "state", None)
    if fx is None:
        return Refusal(NO_NODE, "no renderer")
    if not isinstance(name, str) or name not in fx.specs:
        return Refusal(NO_NODE, f"no effect {name}")
    spec = fx.specs[name]
    shapes = [st for st in getattr(getattr(deck, "view", None), "nodes", {}).values()
              if isinstance(st, ShapeState)]
    return {
        "name": name, "file": spec.name, "label": spec.label, "tip": spec.tip,
        "timed": spec.timed,
        "params": [{"key": p.key, "label": p.label, "choices": list(p.choices)}
                   for p in spec.params],
        "extras": list(extras(spec)),
        "extras_above": extras_above(spec),
        "sections": sections(spec),
        "reading": _reading(chain, spec, fx.values.get(name, {}), name),
        "pads": [{"keys": list(p.keys), "label": p.label} for p in getattr(spec, "pads", ())],
        "error": _error(chain, fx, name),
        "faces": not shapes or any(st.faces for st in shapes),
    }


def _reading(chain: Any, spec: Any, values: Any, name: str) -> dict[str, Any]:
    """`fx.reading`; an effect whose Python half has no words there says what its
    last pass said of itself (`FxChain.said`: what it waits for, or its rate)."""
    got = reading(spec, values, time.monotonic())
    said = (getattr(chain, "said", None) or {}).get(name, "")
    return {**got, "says": said} if said and not got["says"] else got


def _error(chain: Any, fx: Any, name: str) -> str:
    """Why effect `name` is not what its file says (`FxChain.error`), else
    the state's own parse error; "" for none."""
    err = getattr(chain, "error", None)
    return err(name) if err is not None else fx.errors.get(name, "")


def errors(deck: Any) -> dict[str, str]:
    """Each effect node of `deck` whose file does not load or compile, by its
    name (`acid.2`), and why (`_error`); {} with no renderer. A chain that
    cannot say for one says nothing of it."""
    chain = getattr(getattr(deck, "renderer", None), "fx", None)
    fx = getattr(chain, "state", None)
    if fx is None:
        return {}
    out = {}
    for name in fx.specs:
        try:
            err = _error(chain, fx, name)
        except Exception:  # noqa: BLE001 — a chain that cannot say draws no error
            err = ""
        if err:
            out[name] = err
    return out
