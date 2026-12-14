"""What each window shows, said as its output's wires, for the tests.

A frame is its wires (`graph.build_graph`). A test that wants windows
showing different things says, per window, whether it shows the picture,
the hands, and the hands through the effects (`Shows`), and gets that
output's own picture wire over All outputs': the picture alone, the hands
over nothing, the hands laid on before a second slot of each effect, or
`ground`. Every window's mute stays on.

    graph([Shows(), Shows(through=True)], frame_runs.section("acid.1"))
    wire_switches(r, Thru(), Thru(picture=False))
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import frame_runs

from hyperspace import framewords as FW
from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches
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
    `frame_runs.section()`), a section dict, a `GraphSpec`, or a
    `Wiring` (as a renderer holds it: its wires, its hands and composites,
    an effect's slots on its entry)."""
    if src is None:
        return frame_runs.section()
    if isinstance(src, G.Wiring):
        most: dict[str, int] = {}
        for x in src.slots:
            most[x.effect] = max(most.get(x.effect, 1), x.k)
        return G.GraphSpec(
            hands=tuple(src.nodes()),
            effects=tuple(G.EffectAt(*G.split_instance(e), slots=k)
                          for e, k in sorted(most.items())),
            others=(*(("composite", c) for c in src.composites),
                    *(("scene", G.SceneAt(n)) for n in _scenes(src.wires))),
            wires=tuple(src.wires), keys=tuple(src.keys)).to_json()
    if isinstance(src, G.GraphSpec):
        return src.to_json()
    assert src.get(G.FRAME_KEY) == G.WIRED_FRAME, src
    return src


def _scenes(wires) -> list[int]:
    """The numbers of the scenes past the first that `wires` name."""
    got = set()
    for w in wires:
        for end in (w.src, w.node):
            if wired_kind(end) == "scene" and G.scene_pin(end) is None and end != "scene":
                got.add(G.split_instance(end)[1])
    return sorted(got)


def _hands_scene(wires, src: str | None) -> bool:
    """Whether `src` is a scene past the first drawing hands nodes alone."""
    if src is None or src == "scene" or wired_kind(src) != "scene" \
            or G.scene_pin(src) is not None:
        return False
    drawn = [w.src for w in wires if w.dst == f"{src}.geometry"]
    return bool(drawn) and all(wired_kind(d) == "hands" for d in drawn)


def overlays(wires) -> frozenset[str]:
    """The composites a hands overlay group would hold: each laying a scene
    of hands alone or a guide over its `under`."""
    return frozenset(w.node for w in wires
                     if wired_kind(w.node) == "composite" and w.port == "over"
                     and (_hands_scene(wires, w.src) or wired_kind(w.src) == "guide"))


def output_wires(sec: dict, n: int, shows: Shows) -> list[dict]:
    """Output `n`'s own picture (entries first, the dicts with `kind`) for
    `shows` over All outputs' in the wired section `sec`: none where it
    shows what All outputs shows.

    All outputs' picture is read as the frame says it: the run's picture,
    the hands' own scene a composite lays over it and the guide a second
    lays last (`graph.overlays`, by `overlays`). A window then takes the
    picture alone, the hands' scene and the guide over it or over nothing,
    or — through — the hands' scene laid on the picture the run starts from
    and a new slot of each of the run's effects, the guide last."""
    spec = G.read_graph(sec)
    wires = spec.wires
    assert not any(w.node == f"output.{n}" for w in wires), f"output.{n} is wired already"
    into = {w.dst: w.src for w in wires}
    behind, passed = G.overlays(wires, into.get(f"{G.ALL_OUTPUTS}.image"), overlays(wires))
    over = {c: into.get(f"{c}.over") for c in passed}
    hands_at = next((c for c in passed if _hands_scene(wires, over[c])), None)
    guide_at = next((c for c in passed if wired_kind(over[c]) == "guide"), None)
    inside = [w.src for w in wires if w.dst == "scene.geometry" and wired_kind(w.src) == "hands"]
    entries: list[dict] = []
    out: list[dict] = []
    if hands_at is not None:
        layer = over[hands_at]
        hands = next(w.src for w in wires if w.dst == f"{layer}.geometry")
    else:
        out_of = [k for k in sorted({1, *(h.n for h in spec.hands)})
                  if G.wired_hands_name(k) not in inside]
        hands = G.wired_hands_name(out_of[0] if out_of else 1)
        m = max([1, *_scenes(wires)]) + 1
        layer = G.scene_name(m)
        entries.append(G.SceneAt(m).to_json())
        out.append(FW.wire(hands, f"{layer}.geometry"))
    guide = over[guide_at] if guide_at is not None else f"{hands}.guide"
    blend = next((c.blend for c in spec.composites() if c.name == hands_at), "over")
    depth = into.get(f"{hands_at}.depth") if hands_at is not None else None
    layered = shows.hands and (not inside or not shows.picture)
    through = layered and shows.through
    as_all = (shows.picture and not through and layered == (hands_at is not None)
              and shows.hands == (guide_at is not None))
    if as_all:
        return []
    k = FW.next_composite(spec)
    held = {c.n for c in spec.composites()}

    def composite(blend: str = "over") -> str:
        nonlocal k
        while k in held:
            k += 1
        entries.append(G.CompositeAt(k, blend).to_json())
        k += 1
        return f"composite.{k - 1}"

    def lay(under: str | None) -> str:
        a = composite(blend)
        if under is not None:
            out.append(FW.wire(under, f"{a}.under"))
        out.append(FW.wire(layer, f"{a}.over"))
        if depth is not None:
            out.append(FW.wire(depth, f"{a}.depth"))
        return a

    cur = behind if shows.picture else None
    if through:
        # the run back from the picture, each pass by its own name
        run: list[str] = []
        head = behind
        while head is not None and wired_kind(head) in ("effect", "slot") and head not in run:
            run.insert(0, head)
            head = into.get(f"{head}.image")
        cur = lay(head if shows.picture else None)
        aux = {w.node: w.src for w in wires if w.port == G.AUX}
        made, slots = FW.next_slots(spec, [G.effect_of(p) for p in run])
        entries += made
        for e, name in zip(run, slots):
            out.append(FW.wire(cur, f"{name}.image"))
            if e in aux:
                out.append(FW.wire(aux[e], f"{name}.aux"))
            cur = name
    elif layered:
        cur = lay(cur)
    if shows.hands and (layered or (inside and shows.picture)):
        b = composite()
        if cur is not None:
            out.append(FW.wire(cur, f"{b}.under"))
        out.append(FW.wire(guide, f"{b}.over"))
        cur = b
    out.append(FW.wire(cur if cur is not None else G.GROUND, f"output.{n}.image"))
    # a guide the window lays that draws nothing yet draws its hands node
    fed = {w.dst for w in wires}
    for w in list(out):
        src = w.get("from")
        if wired_kind(src) == "guide" and f"{src}.hands" not in fed:
            fed.add(f"{src}.hands")
            out.append(FW.wire(src.rpartition(".")[0], f"{src}.hands"))
    return [*entries, *out]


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
    return replace(got.wiring(), overlays=overlays(got.wires))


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
    """Renderer `r` wired for `states` — each a `Thru`, a `Shows`, or a
    `Switches` (its picture mute said as its output's wire) — over its own
    wiring (kept on `r` the first time, so a second call wires the same
    base); the windows' `Switches`: their dim and mirror, the mute on."""
    base = getattr(r, "_wiredframe_base", None)
    if base is None:
        base = r._wiredframe_base = section(r.wiring)
    shows = [s.shows if isinstance(s, Thru) else s if isinstance(s, Shows)
             else Shows(s.picture, getattr(s, "hands", True)) for s in states]
    r.wiring = wiring(base, *shows)
    return [Switches(dim=getattr(s, "dim", 1.0), flip_x=getattr(s, "flip_x", False),
                     flip_y=getattr(s, "flip_y", False)) for s in states]


def views(shows, size=(10, 10)) -> list[OutputDraw]:
    """One window per state, every mute on (the state is its wiring)."""
    return [OutputDraw(Switches(), size) for _ in shows]


def graph(shows, src: Any = None, effects: tuple[str, ...] = (), size=(10, 10)) -> G.Graph:
    """The frame `src` draws on one window per state of `shows`."""
    return G.build_graph(views(shows, size), wiring(src, *shows), tuple(effects))
