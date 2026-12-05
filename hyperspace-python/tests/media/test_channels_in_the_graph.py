"""A channel wired into the graph: the wire ends, the faces pattern and the
effects' aux input (`blend`, `displace`).

The channels are the real `MediaState` over fake sources, opened by a fake
opener: no file is read. The GL half draws on a standalone context and skips
without one."""

from __future__ import annotations

import numpy as np
import pytest
from support.graphview import stacked
from support.media_render import RED, Still, _draw, _media, _renderer, _rgba
from support.outputs import wired

from hyperspace import graph as G
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ShapeState
from tools.migration import oldsection as O
from tools.migration.graphmigrate import wired_wiring

moderngl = pytest.importorskip("moderngl")


def _view(**kw) -> View:
    return View(Switches(**kw), (480, 320))


def _faces(**kw):
    from hyperspace.view import ViewState

    return ViewState(media_scale=1.0, **kw, nodes={SHAPE: ShapeState.at(form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4, pitch=0.25, faces=True, lines=False, points=False, bright=2.0, zoom=1.6)})


def _pic(ctx, r, s, size=(96, 64), frames=1):
    return _draw(ctx, r, s, size=size, frames=frames)[0]


def _chain(ctx):
    from hyperspace.fx import FxChain

    chain = FxChain(ctx)
    assert chain.compile_all() == {}
    return chain


def _tex(ctx, px: np.ndarray):
    h, w = px.shape[:2]
    return ctx.texture((w, h), 4, data=np.ascontiguousarray(px[::-1]).tobytes())


def _one(ctx, chain, name, src_px, aux_px=None):
    h, w = src_px.shape[:2]
    src = _tex(ctx, src_px)
    aux = _tex(ctx, aux_px) if aux_px is not None else None
    out = ctx.texture((w, h), 4)
    fbo = ctx.framebuffer(color_attachments=[out])
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    chain.run_one(name if "." in name else f"{name}.1", src, fbo, 1.0, aux=aux)
    got = np.frombuffer(out.read(), np.uint8).reshape(h, w, 4)[::-1].astype(int)
    for res in (fbo, out, src, *([aux] if aux is not None else [])):
        res.release()
    assert ctx.error == "GL_NO_ERROR"
    return got


def _noise(w=32, h=24, seed=3):
    px = np.random.default_rng(seed).integers(0, 256, (h, w, 4), dtype=np.uint8)
    px[..., 3] = 255
    return px


def _checker(w=32, h=24, cell=4):
    yy, xx = np.mgrid[0:h, 0:w]
    on = ((xx // cell + yy // cell) % 2).astype(bool)
    px = np.zeros((h, w, 4), np.uint8)
    px[..., 3] = 255
    px[on, :3] = 255
    return px



def test_the_channels_are_wire_sources_and_nothing_wires_into_one():
    """`media.a` … `media.h` leave a wire into any picture port; nothing
    goes into one, and there is no ninth."""
    ok = [G.Wire("media.c", "output.1.image"), G.Wire("media.a", "acid.1.image"),
          G.Wire("media.h", "history.image"), G.Wire("media.b", "output.2.hands")]
    for w in ok:
        assert O.wire_error(w) is None, w
    assert "no node" in O.wire_error(G.Wire("media.i", "output.1.image"))
    assert "nothing is wired into it" in O.wire_error(G.Wire("scene", "media.a.image"))
    assert G.wire_node_kind("media.d") == "media"
    spec = O.read({"wires": [{"from": "media.c", "to": "output.2.image"}]})
    assert spec.notes == () and spec.wiring().wires == (G.Wire("media.c", "output.2.image"),)
    g = G.build_graph([_view(), _view()], wired_wiring(spec.wiring()))
    end = g.nodes["output.2"].inputs["image"]
    assert isinstance(end, G.Shown) and end.inputs["image"].name == "channel.c"
    assert isinstance(end.inputs["image"], G.MediaNode)
    assert end.inputs["image"].alpha_of is None
    # an old section's backdrop channel wired too: it is a composite's under
    # now, the composite's own fit of it at its under alpha, and the wire's at 1
    both = G.build_graph([_view()], wired_wiring(G.Wiring(
        backdrop="c", wires=(G.Wire("media.c", "output.1.image"),))))
    assert both.nodes["channel.c(composite.1)"].alpha_of == "composite.1"
    assert both.nodes["channel.c"].alpha_of is None


@pytest.mark.slow
def test_a_channel_wired_to_the_faces_pattern_is_drawn_on_the_faces(ctx):
    """A red still on channel c wired into the pattern's layer (`media.c →
    pattern.media`): the faces are red where the bitmap was drawn;
    unwired is the frame with no media (the wire is the layer)."""
    m = _media(c=Still(_rgba(16, 9)))
    plain = _pic(ctx, _renderer(ctx), _faces(), size=(160, 120))
    off = _pic(ctx, _renderer(ctx, m), _faces(), size=(160, 120))
    assert np.array_equal(off, plain)
    r = _renderer(ctx, m, wires=[G.Wire("media.c", "pattern.media")])
    on = _pic(ctx, r, _faces(), size=(160, 120))
    h, w = on.shape[:2]
    centre = on[h // 2 - 4: h // 2 + 4, w // 2 - 4: w // 2 + 4, :3].reshape(-1, 3)
    assert (centre[:, 0] > 2 * centre[:, 1] + 20).all(), centre[:4]
    assert (centre[:, 0] > 2 * centre[:, 2] + 20).all()
    # the base frame's centre is grey, not red
    base = plain[h // 2, w // 2, :3]
    assert abs(int(base[0]) - int(base[1])) < 10
    # a channel with nothing on it draws the plain faces
    r = _renderer(ctx, m, wires=[G.Wire("media.e", "pattern.media")])
    assert np.array_equal(_pic(ctx, r, _faces(), size=(160, 120)), plain)


@pytest.mark.slow
def test_a_channel_on_an_aux_is_drawn_at_the_mix(ctx):
    """`media.a → blend.1.aux`, blend over at mix 1: the frame is the still."""
    m = _media(a=Still(_rgba(16, 9)))
    m.channels["a"].fit = 2                                  # stretch: fills

    r = _renderer(ctx, m)
    r.fx.state.values["blend.1"].update(on=True, mix=1.0, mode=0)
    # (blend in the run, as a load lands it, its aux wired)
    r.wiring = wired_wiring(wired(r, {"wires": [{"from": "media.a", "to": "blend.1.aux"}]}))
    from hyperspace.view import ViewState

    pic = _pic(ctx, r, ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)}),
               frames=2)
    assert "blend.1" in r.stats["effects"]
    assert (pic[..., :3] == RED).all()
    # the blend's mix is the amount: half the still over the black ground
    r.fx.state.values["blend.1"]["mix"] = 0.5
    half = _pic(ctx, r, ViewState(nodes={SHAPE: ShapeState(lines=False, points=False,
                                                           faces=False)}))
    assert abs(half[10, 10, 0] - 128) <= 2 and half[10, 10, 1] == 0


@pytest.mark.slow
def test_each_blend_mode_with_an_aux_gives_its_colour(ctx):
    """Each mode with a red aux over a grey input: over is red, multiply
    keeps red alone, screen lifts red, difference flips it, luma key shows
    the aux only above its key."""
    chain = _chain(ctx)
    v = chain.state.values["blend.1"]
    v.update(on=True, mix=1.0)
    src = np.full((8, 8, 4), 100, np.uint8)
    src[..., 3] = 255
    aux = _rgba(8, 8)
    want = {0: (255, 0, 0), 1: (100, 0, 0), 2: (255, 100, 100), 3: (155, 100, 100)}
    for mode, rgb in want.items():
        v["mode"] = mode
        got = _one(ctx, chain, "blend", src, aux)[4, 4, :3]
        assert np.abs(got - np.array(rgb)).max() <= 2, (mode, got)
    v.update(mode=4, key=0.1, soft=0.0)                # red's luma is 0.299: shown
    assert np.abs(_one(ctx, chain, "blend", src, aux)[4, 4, :3] - RED).max() <= 2
    v["key"] = 0.6                                     # keyed out: the input
    assert np.array_equal(_one(ctx, chain, "blend", src, aux), src)


@pytest.mark.slow
def test_displace_moves_pixels_by_the_aux(ctx):
    """A gradient on aux displaces a checker: the centre row moves; an aux
    of flat mid-grey moves nothing (to within a hair: 128 of 255 is not
    quite the middle)."""
    chain = _chain(ctx)
    chain.state.values["displace.1"].update(on=True, mix=1.0, amount=0.2, mode=0)
    src = _checker()
    h, w = src.shape[:2]
    ramp = np.zeros((h, w, 4), np.uint8)
    ramp[..., :3] = np.linspace(0, 255, w, dtype=np.uint8)[None, :, None]
    ramp[..., 3] = 255
    got = _one(ctx, chain, "displace", src, ramp)
    assert (got[h // 2, :, :3] != src[h // 2, :, :3]).any()
    assert np.abs(got - src).sum() > w * h * 20
    grey = np.full((h, w, 4), 128, np.uint8)
    grey[..., 3] = 255
    flat = _one(ctx, chain, "displace", src, grey)
    assert np.abs(flat - src).max() <= 8           # (128 is a hair above the middle)
    # red/green mode reads the aux's red and green
    chain.state.values["displace.1"]["mode"] = 1
    assert np.abs(_one(ctx, chain, "displace", src, ramp) - src).sum() > w * h * 20


@pytest.mark.slow
def test_an_unwired_aux_leaves_the_picture_unchanged(ctx):
    """Blend over with nothing on aux: the input, unchanged — in every
    mode; and displace with nothing on aux moves nothing."""
    chain = _chain(ctx)
    v = chain.state.values["blend.1"]
    v.update(on=True, mix=1.0)
    src = _noise()
    for mode in range(5):
        v["mode"] = mode
        assert np.array_equal(_one(ctx, chain, "blend", src), src), mode
    chain.state.values["displace.1"].update(on=True, mix=1.0, amount=0.5)
    assert np.array_equal(_one(ctx, chain, "displace", src), src)


@pytest.mark.slow
def test_every_other_effect_draws_the_same_with_an_aux_bound(ctx):
    """Every effect that never reads `aux` draws the same with an aux
    bound as without."""
    chain = _chain(ctx)
    assert {"displace.1", "blend.1"} <= set(chain.state.specs)
    src, aux = _noise(), _noise(seed=9)
    for name in sorted(chain.state.specs):
        assert chain.ready(name), name
        if name in ("displace.1", "blend.1"):
            continue
        chain.state.values[name if "." in name else f"{name}.1"].update(on=True, mix=1.0)
        assert np.array_equal(_one(ctx, chain, name, src),
                              _one(ctx, chain, name, src, aux)), name



def test_an_aux_wire_leaves_the_effect_in_its_run():
    """An effect whose aux is wired stays in each pipeline's run at its
    order: every node of it reads the channel on `aux`, its picture on
    `image` as before; nothing else of the graph moves."""
    assert G.Effect.INPUTS == {"image": G.IMAGE, "aux": G.IMAGE}
    assert "aux" in G.Effect.REFS
    from wiredframe import Shows, graph

    effects = ("acid.1", "blend.1", "palette.1")
    shows = [Shows(), Shows(through=True)]        # (a copy of blend through)
    base = graph(shows, stacked(effects), effects=effects, size=(96, 64))
    spec = O.read({"wires": [{"from": "media.a", "to": "blend.1.aux"}]})
    assert spec.notes == ()
    g = graph(shows, stacked(effects, spec.wiring()), effects=effects, size=(96, 64))
    blends = [n for n in g.order if isinstance(n, G.Effect) and n.effect == "blend.1"]
    assert len(blends) == 2
    assert {n.name for n in blends} == {n.name for n in base.order
                                        if isinstance(n, G.Effect) and n.effect == "blend.1"}
    for n in blends:
        assert isinstance(n.inputs["aux"], G.MediaNode) and n.inputs["aux"].channel == "a"
        assert n.inputs["image"].name == base.nodes[n.name].inputs["image"].name
    assert ([n.name for n in g.order if n.name != "channel.a"]
            == [n.name for n in base.order])


def test_a_mask_or_geometry_on_an_aux_is_refused_as_a_note():
    """`aux` takes a picture: a mask (the cover) or geometry wired into it
    is a note, and the graph is the default one; a picture from a channel,
    the scene or the history is a wire."""
    for src, words in (("cover", "a mask"), ("ghost", "geometry")):
        spec = O.read({"wires": [{"from": src, "to": "blend.1.aux"}]})
        assert len(spec.notes) == 1 and words in spec.notes[0], spec.notes
        assert spec.wiring() == G.Wiring()
    for src in ("media.a", "scene", "history"):
        assert O.wire_error(G.Wire(src, "blend.1.aux")) is None, src
    assert "no port" in O.wire_error(G.Wire("scene", "blend.1.extra"))
