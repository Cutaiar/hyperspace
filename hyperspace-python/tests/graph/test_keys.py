"""A keyed node's black is made clear once, by a `KeyNode`, so every consumer
reads it keyed; the section's `keys` round-trip and are written only when
there are any."""

from __future__ import annotations

import numpy as np
import pytest
from support.black_is_clear import Still, _built, _media, _renderer, _section
from support.graph_faces import _faces, _fbo, _px
from support.media_render import _draw as media_draw
from support.media_render import _rgba

from hyperspace import graph as G
from hyperspace import view
from hyperspace.fx import FxState
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ShapeState, SwitchState
from tools.migration import oldsection as O
from tools.migration.graphmigrate import wired_wiring

# a hue a frame, at full saturation and value
HUES = [0.0, 1 / 6, 2 / 6, 3 / 6, 4 / 6, 5 / 6]

READ = {"frame": "wired",
        "nodes": [{"kind": "effect", "file": n} for n in ("colour", "read")] + [{"kind": "delay"}],
        "wires": [{"from": a, "to": b} for a, b in (
            ("colour.1", "delay.1.image"), ("delay.1", "read.1.stack"), ("read.1", "output.1.image"),
            ("delay.1", "output.2.image"))]}


def _rig(ctx, section, depth=4, values=None):
    from hyperspace.render import Renderer
    from hyperspace.view import DelayState

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = G.read_graph(section, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.values["colour.1"].update({"on": True, "saturation": 1.0, "value": 1.0})
    for name, v in (values or {}).items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update({"on": True, **v})
    s = _faces()
    s.nodes["delay.1"] = DelayState(depth=depth, frames=1)
    return r, s


def _hue_draw(ctx, r, s, hue, t):
    r.fx.state.values["colour.1"]["hue"] = hue
    vs = [View(Switches(), (32, 24), target=_fbo(ctx, 32, 24)) for _ in range(2)]
    r.draw_outputs(s, 32, 24, 1.0, vs, t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target)[12, 16, :3] for v in vs]


def _hue_rgb(h):
    import colorsys

    return np.array([round(c * 255) for c in colorsys.hsv_to_rgb(h, 1.0, 1.0)])


def test_a_keyed_node_is_read_through_one_key_by_every_consumer():
    """The scene keyed: one `KeyNode` after it, and what read the scene reads
    the key; nothing keyed builds no `KeyNode` at all (the graph as it was)."""
    wires = (("shape.1", "scene.geometry"), ("scene", "composite.1.under"),
             ("channel.a", "composite.1.over"), ("composite.1", "output.all.image"))
    plain = _built(None, wires, [{"kind": "composite"}])
    assert not any(isinstance(n, G.KeyNode) for n in plain.order)
    g = _built(["scene"], wires, [{"kind": "composite"}])
    keys = [n for n in g.order if isinstance(n, G.KeyNode)]
    assert [k.name for k in keys] == ["scene(key)"] and keys[0].of == "scene"
    assert isinstance(keys[0].inputs["image"], G.Scene)
    comp = next(n for n in g.order if isinstance(n, G.Composite) and n.name == "composite.1")
    assert comp.inputs["under"] is keys[0]

    # Blend keyed still reads its aux picture
    wires = (("scene", "blend.1.image"), ("channel.a", "blend.1.aux"),
             ("blend.1", "output.all.image"))
    nodes = [{"kind": "effect", "file": "blend"}]
    for keys in (None, ["blend.1"]):
        g = _built(keys, wires, nodes, effects=("blend.1",))
        (blend,) = [n for n in g.order if isinstance(n, G.Effect)]
        assert isinstance(blend.inputs[G.AUX], G.MediaNode), keys

    # a keyed channel picked by a switch into Fade laid over another picture
    # keeps its alpha (a switch paints its pick straight in); not laid over,
    # it paints as ever
    nodes = [{"kind": "switch"}, {"kind": "composite"}, {"kind": "effect", "file": "fade"}]
    over = (("channel.a", "switch.1.in1"), ("switch.1", "fade.1.image"), ("fade.1", "composite.1.over"),
            ("channel.b", "composite.1.under"), ("composite.1", "output.all.image"))
    g = _built(["channel.a"], over, nodes, effects=("fade.1",))
    (a,) = [n for n in g.order if isinstance(n, G.MediaNode) and n.channel == "a"]
    assert a.keyed == "channel.a" and a.keeps_alpha
    straight = (("channel.a", "switch.1.in1"), ("switch.1", "output.all.image"))
    g = _built(["channel.a"], straight, [{"kind": "switch"}])
    (a,) = [n for n in g.order if isinstance(n, G.MediaNode)]
    assert a.keyed == "channel.a" and not a.keeps_alpha


def test_the_section_says_which_nodes_are_keyed():
    """`keys` read sorted and once, written last and only when there are any
    (a section with none is the bytes it was), carried into the wiring."""
    plain = G.read_graph(_section())
    assert plain.keys == () and "keys" not in plain.to_json()
    spec = G.read_graph(_section(["scene", "channel.a", "scene"]))
    assert spec.keys == ("channel.a", "scene") and spec.notes == ()
    assert list(spec.to_json()) == ["frame", "nodes", "wires", "keys"]
    assert spec.to_json()["keys"] == ["channel.a", "scene"]
    assert G.read_graph(spec.to_json()) == spec
    assert spec.wiring().keys == ("channel.a", "scene")
    with pytest.raises(G.GraphError, match="keys is not a list"):
        G.read_graph(_section("scene"))
    old = O.read({"nodes": [], "keys": ["scene"]})       # an unwired section keys nothing
    assert old.keys == () and old.notes


def test_a_keyed_picture_draws_with_its_black_clear(ctx):
    # keyed channel A under a composite and on a switch into its over, the
    # switch picking solid red B; that composite over solid blue C. Red covers
    # A's clear holes (the over adds its coverage), so no blue bleeds through:
    # red, never magenta
    half = _rgba(16, 9, (0, 0, 0), (255, 255, 255))           # black top, white bottom
    m = _media(a=Still(half), b=Still(_rgba(16, 9, (255, 0, 0))),
               c=Still(_rgba(16, 9, (0, 0, 255))))
    for c in "abc":
        m.channels[c].fit = 2
    r = _renderer(ctx, m)
    nodes = [{"kind": "composite"}, {"kind": "composite", "instance": 2}, {"kind": "switch"}]
    wires = (("channel.a", "composite.1.under"), ("channel.a", "switch.1.in1"),
             ("channel.b", "switch.1.in2"), ("switch.1", "composite.1.over"),
             ("composite.1", "composite.2.over"), ("channel.c", "composite.2.under"),
             ("composite.2", "output.all.image"))
    r.wiring = wired_wiring(G.read_graph(_section(["channel.a"], wires, nodes)).wiring())
    s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                              "switch.1": SwitchState(2)})
    (pic,) = media_draw(ctx, r, s, size=(96, 64), frames=2)
    red = (pic[..., 0] > 200) & (pic[..., 1] < 60) & (pic[..., 2] < 60)
    assert red.mean() > 0.95, red.mean()

    # a keyed black-and-white channel straight into a composite's under, that
    # composite laid over solid blue: the black holes show the blue, whichever
    # composite it is
    for keyed in (True, False):
        pics = []
        for b in ("composite.2", "composite.3"):
            m = _media(a=Still(_rgba(16, 9, (0, 0, 0), (255, 255, 255))),
                       c=Still(_rgba(16, 9, (0, 0, 255))))
            for c in "ac":
                m.channels[c].fit = 2
            r = _renderer(ctx, m)
            nodes = [{"kind": "composite"},
                     {"kind": "composite", "instance": int(b.rpartition(".")[2])}]
            wires = (("channel.a", f"{b}.under"), (b, "composite.1.over"),
                     ("channel.c", "composite.1.under"), ("composite.1", "output.all.image"))
            doc = _section(["channel.a"] if keyed else None, wires, nodes)
            r.wiring = wired_wiring(G.read_graph(doc).wiring())
            s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})
            (pic,) = media_draw(ctx, r, s, size=(96, 64), frames=2)
            pics.append(pic)
        assert np.array_equal(pics[0], pics[1])
        blue = (pics[1][..., 2] > 200) & (pics[1][..., 0] < 60)
        assert bool(blue.mean() > 0.3) is keyed, blue.mean()   # (unkeyed: the black covers)

    # a keyed delay still hands its stack to a reader
    r, s = _rig(ctx, {**READ, "keys": ["delay.1"]}, depth=4, values={"read": {"at": 1.0}})
    got = [_hue_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
    np.testing.assert_allclose(got[-1][0], _hue_rgb(HUES[-3]), atol=2)


def test_a_keyed_branch_faded_under_a_composite_keeps_its_holes_clear(ctx):
    """A keyed black-and-white picture (through a switch, so not a channel's
    own fit) under a composite at under alpha 0.5, that composite laid over
    solid blue on an opaque window: the black holes still show the blue, as
    at full alpha; the white lies over it at half."""
    def draw(alpha):
        m = _media(a=Still(_rgba(16, 9, (0, 0, 0), (255, 255, 255))),
                   c=Still(_rgba(16, 9, (0, 0, 255))))
        for c in "ac":
            m.channels[c].fit = 2
        r = _renderer(ctx, m)
        nodes = [{"kind": "composite"}, {"kind": "composite", "instance": 2},
                 {"kind": "switch"}]
        wires = (("channel.a", "switch.1.in1"), ("switch.1", "composite.2.under"),
                 ("composite.2", "composite.1.over"), ("channel.c", "composite.1.under"),
                 ("composite.1", "output.all.image"))
        r.wiring = wired_wiring(G.read_graph(_section(["switch.1"], wires, nodes)).wiring())
        s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                                  "switch.1": SwitchState(1),
                                  "composite.2": view.CompositeState(alpha)})
        (pic,) = media_draw(ctx, r, s, size=(96, 64), frames=2)
        return pic

    for alpha in (1.0, 0.5):
        pic = draw(alpha)
        assert (pic[..., 3] == 255).all()
        blue = (pic[..., 2] > 200) & (pic[..., 0] < 60) & (pic[..., 1] < 60)
        assert blue.mean() > 0.3, (alpha, blue.mean())              # the holes: blue
    half = draw(0.5)
    lit = half[..., 0] > 60
    assert lit.mean() > 0.3                                         # the white, at half
    assert abs(int(np.median(half[lit][:, 0])) - 128) <= 3


def test_a_key_naming_no_node_is_dropped_with_a_note():
    spec = G.read_graph(_section(["media.a", "scene", "channel.aa", "channel.a"]))
    assert spec.keys == ("channel.a", "scene")
    assert spec.notes == (G.KEY_NOT_A_NODE.format(name="media.a"),
                          G.KEY_NOT_A_NODE.format(name="channel.aa"))
    assert spec.to_json()["keys"] == ["channel.a", "scene"]
    assert spec.wiring().keys == ("channel.a", "scene")
