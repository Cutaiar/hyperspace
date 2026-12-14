"""Typed wires: masks and fields promote into pictures, a picture is
refused from mask, field and stack ports."""

from __future__ import annotations

import pytest
from support.graph_faces import Still, _fbo, _media, _px, _rgba
from support.graph_masks import MATTE, _mask, _renderer, _views
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import view
from hyperspace.fx import FxState
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, MatteState, ResizeState, ShapeState

MATTE2 = {"kind": "matte", "instance": 2}
RESIZE = {"kind": "resize"}
CUT = {"kind": "cut"}
COMPOSITE = {"kind": "composite"}
SEGMENT = {"kind": "segment"}
ACID2 = {"kind": "effect", "file": "acid", "instance": 2}
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


def _read(*pairs, nodes=()):
    return G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)))


def _spec(*pairs, nodes=()):
    spec = _read(*pairs, nodes=nodes)
    assert not spec.notes, spec.notes
    return spec


def _chain(n):
    """An output's picture past its end (`Shown`)."""
    while isinstance(n, G.Shown):
        n = n.inputs["image"]
    return n


def _s(**kw) -> view.ViewState:
    resize = kw.pop("resize", None)
    s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                              "matte.1": MatteState(**kw)})
    if resize is not None:
        s.nodes["resize.1"] = resize
    return s


def _halves(left, right, w=64, h=48, alpha=(255, 255)):
    px = _rgba(w, h, left, right=right)
    px[:, : w // 2, 3] = alpha[0]
    px[:, w // 2:, 3] = alpha[1]
    return px


def _passes(out) -> tuple[bool, bool]:
    """(the left half white, the right half white) — each else black."""
    h, w = out.shape[:2]
    lo, ro = out[h // 2, w // 4, :3], out[h // 2, 3 * w // 4, :3]
    for px in (lo, ro):
        assert tuple(px) in (WHITE, BLACK), px
    return tuple(lo) == WHITE, tuple(ro) == WHITE


@pytest.mark.parametrize("dst", ["output.2.image", "composite.1.under", "acid.2.slot.1.image",
                                 "acid.2.slot.1.aux", "composite.1.over", "switch.1.in1", "shape.1.faces",
                                 "delay.1.image", "resize.1.image", "cut.1.image"])
def test_a_mask_goes_wherever_a_picture_is_taken_through_one_promoted_picture(dst):
    nodes = [MATTE, ACID2, COMPOSITE, {"kind": "switch"}, {"kind": "delay"}, RESIZE, CUT]
    spec = G.read_graph(wired(("channel.a", "matte.1.image"), ("matte.1", dst), *FACTORY_FRAME,
                              nodes=nodes))
    assert not spec.notes, spec.notes

    # a cut is a picture wherever one is taken, and never a mask
    cut_nodes = [CUT, MATTE, MATTE2, COMPOSITE, ACID2]
    cut_dst = {"output.2.image": "output.2.image", "composite.1.under": "composite.1.under",
               "acid.2.slot.1.image": "acid.2.slot.1.image", "acid.2.slot.1.aux": "shape.1.faces",
               "composite.1.over": "composite.1.over", "switch.1.in1": "matte.2.image"}.get(dst)
    if cut_dst:
        spec = G.read_graph(wired(("channel.a", "cut.1.image"), ("cut.1", cut_dst),
                                  ("channel.b", "matte.1.image"), ("matte.1", "cut.1.mask"),
                                  *FACTORY_FRAME, nodes=cut_nodes))
        assert not spec.notes, (cut_dst, spec.notes)
    spec = _read(("channel.a", "cut.1.image"), ("cut.1", "cut.2.mask"),
                 ("scene", "cut.2.image"), ("cut.2", "output.2.image"),
                 nodes=(CUT, {"kind": "cut", "instance": 2}))
    assert spec.notes and "put a matte between" in spec.notes[0], spec.notes

    # the scene's cover goes into a cut's mask port straight, no promotion between
    spec = _spec(("scene.cover", "cut.1.mask"), ("scene", "cut.1.image"),
                 ("cut.1", "output.2.image"), nodes=(CUT,))
    g = G.build_graph(_views(), spec.wiring())
    cover = g.nodes["scene(cover)"]
    assert isinstance(cover, G.Cover) and g.nodes["cut.1"].inputs["mask"] is cover
    assert not [n for n in g.nodes.values() if isinstance(n, G.MaskPicture)]
    spec = _read(("scene.cover", "output.2.image"))
    assert spec.notes == ("wire scene.cover → output.2.image — scene.cover is "
                          + G.PIN_WORDS["scene.cover"],)

    # a mask into picture ports is read through one picture; a mask port takes the mask itself
    spec = _spec(("channel.a", "matte.1.image"), ("matte.1", "output.2.image"),
                 ("matte.1", "acid.2.slot.1.image"), ("acid.2.slot.1", "output.3.image"),
                 ("matte.1", "cut.1.mask"), ("scene", "cut.1.image"),
                 ("cut.1", "output.1.image"), nodes=[MATTE, ACID2, CUT])
    g = G.build_graph(_views(3), spec.wiring(), ("acid.2",))
    matte = g.nodes["matte.1"]
    assert isinstance(matte, G.MatteNode) and matte.inputs["image"] is g.nodes["channel.a"]
    pic = g.nodes["matte.1(picture)"]
    assert isinstance(pic, G.MaskPicture) and pic.inputs["mask"] is matte
    assert _chain(g.outputs[1].inputs["image"]) is pic
    (acid,) = [n for n in g.nodes.values() if isinstance(n, G.Effect)]
    assert acid.inputs["image"] is pic
    assert g.nodes["cut.1"].inputs["mask"] is matte
    assert len([n for n in g.nodes.values() if isinstance(n, G.MaskPicture)]) == 1
    order = [n.name for n in g.order]
    assert order.index("channel.a") < order.index("matte.1") < order.index("matte.1(picture)")
    assert "matte.1" in g.timed and "matte.1(picture)" not in g.timed


def _delay_stack(*pairs):
    return {"frame": "wired",
            "nodes": [{"kind": "effect", "file": n} for n in ("colour", "read")]
                     + [{"kind": "delay"}],
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def _knob(*wires):
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in ("line", "wave")],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *({"from": w[0], "to": w[1]} for w in wires)]}


def _notes(section, *, effects=True):
    return G.read_graph(section, effects=set(FxState().specs) if effects else None).notes


SEGMENT_NODES = [SEGMENT, COMPOSITE, CUT, ACID2]


def test_a_picture_into_a_mask_field_stack_depth_or_geometry_port_is_refused_naming_the_converter():
    # a picture into a cut's mask port names a matte; through a matte it stands
    spec = _read(("channel.a", "cut.1.mask"), ("cut.1", "output.2.image"),
                 ("scene", "cut.1.image"), nodes=(CUT,))
    assert spec.notes == (("wire channel.a → cut.1.mask — channel.a makes a picture, "
                           "cut.1.mask takes a mask — put a matte between"),)
    _spec(("channel.a", "matte.1.image"), ("matte.1", "cut.1.mask"),
          ("cut.1", "output.2.image"), ("scene", "cut.1.image"), nodes=(MATTE, CUT))
    # a picture into a knob names To field
    said = _notes(_knob(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"),
                        ("scene", "wave.1.amount")))
    assert any("put a To field (tofield) between" in n for n in said), said
    # a picture into a stack port names a delay
    bad = _delay_stack(("colour.1.slot.1", "read.1.slot.1.stack"), ("read.1.slot.1", "output.1.image"))
    said = " ".join(_notes(bad))
    assert "takes a stack of past frames" in said and "wire a delay into it" in said
    good = _delay_stack(("colour.1.slot.1", "delay.1.image"), ("delay.1", "read.1.slot.1.stack"),
                        ("read.1.slot.1", "output.1.image"), ("delay.1", "output.2.image"))
    assert not _notes(good)
    # a mask is no geometry and no depth
    spec = _read(("channel.a", "matte.1.image"), ("matte.1", "scene.geometry"), nodes=(MATTE,))
    assert spec.notes == (("wire matte.1 → scene.geometry — matte.1 makes a mask, "
                           "scene.geometry takes geometry"),)
    spec = _read(("channel.a", "matte.1.image"), ("matte.1", "composite.1.depth"),
                 ("channel.a", "composite.1.under"), ("composite.1", "output.2.image"),
                 nodes=(MATTE, {"kind": "composite", "blend": "depth"}))
    assert spec.notes == ("wire matte.1 → composite.1.depth — "
                          + G.DEPTH_TAKES.format(dst="composite.1.depth"),), spec.notes
    assert "scene.depth" in spec.notes[0]
    # a segment makes its pictures on its pins, and each goes where its type is taken
    spec = _read(("channel.a", "segment.1.image"), ("segment.1", "output.2.image"),
                 nodes=(SEGMENT,))
    assert spec.notes == (("wire segment.1 → output.2.image — segment.1 makes its pictures on "
                           "its pins: segment.1.fg (the foreground), segment.1.bg (the "
                           "background), segment.1.mask (the matte)"),)
    for src, dst in (("segment.1.fg", "composite.1.over"), ("segment.1.bg", "composite.1.under"),
                     ("segment.1.fg", "acid.2.slot.1.image"), ("segment.1.mask", "cut.1.mask"),
                     ("segment.1.fg", "cut.1.image"), ("segment.1.mask", "output.2.image"),
                     ("segment.1.mask", "shape.1.faces")):
        spec = G.read_graph(wired(("channel.a", "segment.1.image"), (src, dst),
                                  ("cut.1", "output.3.image"), ("composite.1", "output.4.image"),
                                  ("acid.2.slot.1", "output.5.image"), *FACTORY_FRAME,
                                  nodes=SEGMENT_NODES))
        assert not [n for n in spec.notes if src in n], (src, dst, spec.notes)
    # a picture pin is never a mask
    spec = _read(("channel.a", "segment.1.image"), ("segment.1.fg", "cut.1.mask"),
                 ("scene", "cut.1.image"), ("cut.1", "output.2.image"), nodes=(SEGMENT, CUT))
    assert spec.notes and "put a matte between" in spec.notes[0], spec.notes


def test_a_promoted_mask_is_made_once_and_fitted_by_cover_at_each_consumer(ctx):
    px = _halves((20, 20, 20), (230, 230, 230), w=160, h=90)
    pairs = [("channel.a", "resize.1.image"), ("resize.1", "matte.1.image"),
             ("matte.1", "output.1.image"), ("matte.1", "output.2.image")]
    r = _renderer(ctx, _media(a=Still(px)), pairs, (MATTE, RESIZE))
    s = _s(resize=ResizeState(size=2))
    sizes = ((160, 90), (64, 64))
    vs = [OutputDraw(Switches(), size, target=_fbo(ctx, *size)) for size in sizes]
    r.draw_outputs(s, *sizes[0], 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    assert _mask(r).size == (64, 36)
    wide, square = _px(vs[0].target), _px(vs[1].target)
    assert wide.shape[:2] == (90, 160) and square.shape[:2] == (64, 64)
    assert _passes(wide) == (False, True) and _passes(square) == (False, True)
    assert (wide[..., 3] == 255).all() and (square[..., 3] == 255).all()
