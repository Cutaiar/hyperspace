"""What each window shows, said as its output's wires, for the tests.

A frame is its wires (`graph.build_graph`). A test that wants windows
showing different things says, per window, whether it shows the picture,
the hands, and the hands through the effects (`Shows`), and gets that
output's own wires over All outputs': a port that shows nothing is
`ground → output.<n>.<port>`, the hands through the effects is the OUTPUT
page's edit (`framewords.through_wires`). Every window's mutes stay on.

    graph([Shows(), Shows(through=True)], frame_runs.section("acid.1"))
    wire_switches(r, Thru(), Thru(picture=False))
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import frame_runs

from hyperspace import framewords as FW
from hyperspace import graph as G
from hyperspace.outputs import Switches, View
from hyperspace.schema import wired_kind


@dataclass(frozen=True)
class Shows:
    """What one window shows: its picture, the hands, and whether the hands
    go through the effects (a slot of each) rather than over them."""

    picture: bool = True
    hands: bool = True
    through: bool = False


def section(src: Any = None) -> dict:
    """`src` as a wired frame's section: None (the factory look,
    `frame_runs.section()`), a section dict, a `GraphSpec`, or a wired
    `Wiring` (as a renderer holds it: its wires, its hands and composites,
    an effect's slots on its entry)."""
    if src is None:
        return frame_runs.section()
    if isinstance(src, G.Wiring):
        assert src.wired, "a renderer's wiring is a wired frame"
        most: dict[str, int] = {}
        for x in src.slots:
            most[x.effect] = max(most.get(x.effect, 1), x.k)
        return G.GraphSpec(
            hands=tuple(src.nodes()),
            laid=src.blend, laid_on=src.laid_on,
            effects=tuple(G.EffectAt(*G.split_instance(e), slots=k)
                          for e, k in sorted(most.items())),
            others=tuple(("composite", c) for c in src.composites),
            wires=tuple(src.wires), keys=tuple(src.keys), wired=True).to_json()
    if isinstance(src, G.GraphSpec):
        return src.to_json()
    assert src.get(G.FRAME_KEY) == G.WIRED_FRAME, src
    return src


def output_wires(sec: dict, n: int, shows: Shows) -> list[dict]:
    """Output `n`'s own wires (entries first, the dicts with `kind`) for
    `shows` over All outputs' in the wired section `sec`: none where it
    shows what All outputs shows."""
    spec = G.read_graph(sec)
    wires = spec.wires
    assert not any(w.node == f"output.{n}" for w in wires), f"output.{n} is wired already"
    allp = {w.port: w.src for w in wires if w.node == G.ALL_OUTPUTS}
    inside = [w.src for w in wires if w.dst == "scene.geometry" and wired_kind(w.src) == "hands"]
    if wired_kind(allp.get("hands")) == "layer":
        layer = allp["hands"]
    else:
        out_of = [k for k in sorted({1, *(h.n for h in spec.hands)})
                  if G.wired_hands_name(k) not in inside]
        layer = f"{G.wired_hands_name(out_of[0] if out_of else 1)}.layer"
    port = f"output.{n}."
    through = shows.hands and shows.through and (not inside or not shows.picture)
    out: list[dict] = []
    if through:
        # the OUTPUT page's edit lays All outputs' hands layer through: with
        # the hands drawn in the scene, All outputs lays none, so the layer
        # it lays through is said to it; with no picture, the window's
        # picture is ground first
        more = [] if shows.picture else [FW.wire(G.GROUND, port + "image")]
        if "hands" not in allp:
            more.append(FW.wire(layer, f"{G.ALL_OUTPUTS}.hands"))
        if more:
            spec = G.read_graph({**sec, "wires": [*sec["wires"], *more]})
        # (the hands go through, not over: `through_wires` grounds the
        # hands, which an All outputs laying none needs not)
        out += [w for w in FW.through_wires(spec, n)
                if "hands" in allp or w != FW.wire(G.GROUND, port + "hands")]
    elif not shows.picture and allp.get("image") is not None:
        out.append(FW.wire(G.GROUND, port + "image"))
    layered = shows.hands and (not inside or not shows.picture)
    if not through:
        over = layer if layered else None
        if over != allp.get("hands"):
            out.append(FW.wire(over if over is not None else G.GROUND, port + "hands"))
    scene_guide = allp.get("guide") if inside else layer
    guide = (scene_guide if (inside and shows.picture) else layer) if shows.hands else None
    if guide != allp.get("guide"):
        out.append(FW.wire(guide if guide is not None else G.GROUND, port + "guide"))
    # a layer the window lays that draws nothing yet draws its hands node
    fed = {w.dst for w in wires}
    for w in list(out):
        src = w.get("from")
        if wired_kind(src) == "layer" and f"{src}.hands" not in fed:
            fed.add(f"{src}.hands")
            out.append(FW.wire(src.rpartition(".")[0], f"{src}.hands"))
    return out


def shown(src: Any = None, *shows: Shows) -> dict:
    """`section(src)` with output k's own wires for `shows[k - 1]`."""
    sec = section(src)
    for k, sh in enumerate(shows):
        if sh == Shows():
            continue
        got = output_wires(sec, k + 1, sh)
        sec = {**sec, "nodes": FW.merge_entries(list(sec.get("nodes") or []),
                                                [e for e in got if "kind" in e]),
               "wires": [*sec["wires"], *(w for w in got if "kind" not in w)]}
    return sec


def wiring(src: Any = None, *shows: Shows) -> G.Wiring:
    """The `Wiring` of `shown(src, *shows)` — what a renderer is handed
    (`Renderer.wiring`); every window's mutes on."""
    got = G.read_graph(shown(src, *shows))
    assert not got.notes, got.notes
    return got.wiring()


@dataclass
class Thru:
    """A window whose state is wired: its picture, its hands, through the
    effects or not (`Shows`, written into the renderer's wiring by
    `wire_switches`), and the window's dim and mirror, every mute on."""

    picture: bool = True
    hands: bool = True
    through: bool = True
    dim: float = 1.0
    flip_x: bool = False
    flip_y: bool = False

    @property
    def shows(self) -> Shows:
        return Shows(self.picture, self.hands, self.through)


def wire_switches(r, *states) -> list[Switches]:
    """Renderer `r` wired for `states` — each a `Thru` or a `Switches`
    (its picture and hands mutes said as its output's wires) — over its own
    wiring (kept on `r` the first time, so a second call wires the same
    base); the windows' `Switches`: their dim and mirror, every mute on."""
    base = getattr(r, "_wiredframe_base", None)
    if base is None:
        base = r._wiredframe_base = section(r.wiring)
    shows = [s.shows if isinstance(s, Thru) else Shows(s.picture, s.hands) for s in states]
    r.wiring = wiring(base, *shows)
    return [Switches(dim=s.dim, flip_x=s.flip_x, flip_y=s.flip_y) for s in states]


def views(shows, size=(10, 10)) -> list[View]:
    """One window per state, every mute on (the state is its wiring)."""
    return [View(Switches(), size) for _ in shows]


def graph(shows, src: Any = None, effects: tuple[str, ...] = (), size=(10, 10)) -> G.Graph:
    """The frame `src` draws on one window per state of `shows`."""
    return G.build_graph(views(shows, size), wiring(src, *shows), tuple(effects))
