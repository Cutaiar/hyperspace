"""The signature fingerprints what each output shows; the GRAPH and OUTPUT
words are read off the wires."""

from __future__ import annotations

import numpy as np
from support.graph_frame import views, wired
from support.graph_resize import FACTORY_FRAME

from hyperspace import graph as G
from hyperspace.outputs import Switches
from hyperspace.ui import output_shows

S = Switches


def _wiring(*pairs, nodes=()):
    spec = G.read_graph(wired(*pairs, nodes=nodes))
    assert not spec.notes, spec.notes
    assert G.read_graph(spec.to_json()) == spec
    return spec.wiring()


def test_the_signature_follows_what_the_outputs_and_sinks_read():
    """Two frames alike but for what a delay writes (`scene` or
    `composite -> delay.1.image`) differ in `signature`: the sinks are read by
    their chains."""
    head = (("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
            ("scene", "composite.1.over"), ("composite.1", "output.all.image"))

    def sig(*pairs, nodes=()):
        spec = G.read_graph(wired(*head, *pairs, nodes=[{"kind": "composite"}, *nodes]))
        assert not spec.notes, spec.notes
        # (two windows: a wire into an output not open builds nothing)
        return G.signature(G.build_graph(views(2), spec.wiring()))

    d = [{"kind": "delay"}]
    assert (sig(("scene", "delay.1.image"), ("delay.1", "output.2.image"), nodes=d)
            != sig(("composite.1", "delay.1.image"), ("delay.1", "output.2.image"), nodes=d))


def _renamed(n, channel="a"):
    comp = "composite.1" if n == 1 else f"composite.{n}"
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", f"{comp}.under"),
                              (f"channel.{channel}", f"{comp}.over"), (comp, "output.all.image"),
                              nodes=[{"kind": "composite", "instance": n}]))
    assert not spec.notes, spec.notes
    return spec.wiring()


def test_a_rename_keeps_the_signature(ctx):
    """Two wirings that differ only in the instance number of their composite
    draw the same frame and get the same signature; a change in what it
    shows (another channel) changes it."""
    from support.graph_faces import Still, _media, _rgba
    from support.outputs import rig, run
    from support.outputs import views as gl_views

    def sig(n, channel="a"):
        return G.signature(G.build_graph(views(2), _renamed(n, channel)))

    assert sig(1) == sig(2) == sig(3)
    assert sig(1) != sig(1, "b")

    def frame(n):
        r = rig(ctx, effects=(), hands=False)
        r.media = _media(a=Still(_rgba(16, 9, (255, 0, 0), right=(0, 0, 255))))
        r.media.channels["a"].fit = 2
        r.wiring = _renamed(n)
        return run(ctx, r, gl_views(ctx, S()), frames=2)[0]

    one = frame(1)
    assert one.any()
    for n in (2, 3):
        assert np.array_equal(frame(n), one), n


def test_the_output_and_graph_words_say_what_the_wires_draw():
    """`ui.output_shows` over wired sections: an output whose scene holds the
    hands says so (no layer over it); a layer names its node, lines and blend;
    the black outputs say why."""
    in_scene = [("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                ("scene", "output.all.image")]
    lines = [{"kind": "hands", "draw": "lines"}]
    today = _wiring(*FACTORY_FRAME)
    assert output_shows(S(), False, True, 1.0, today) == ("scene + hands over the effects", "")
    # no wiring is the empty frame
    assert output_shows(S(), False, True, 1.0)[0].startswith("black")
    inside = _wiring(*in_scene, nodes=lines)
    assert output_shows(S(), True, True, 1.0, inside) == (
        "scene + hands: in the scene as lines", "")
    # a layer alone, as lines, with no scene wired into the output
    glass = _wiring(("hands.1.layer", "output.all.hands"), nodes=lines)
    assert output_shows(S(), True, True, 1.0, glass) == ("hands as lines", "")
    assert output_shows(S(picture=False), True, True, 1.0, inside)[1] == "no hand"
    # a hands layer through the effects: a composite whose over is the layer
    thru = _wiring(("shape.1", "scene.geometry"), ("scene", "composite.1.under"),
                   ("hands.1.layer", "composite.1.over"), ("composite.1", "output.all.image"),
                   nodes=[{"kind": "composite"}])
    assert output_shows(S(), True, False, 1.0, thru) == ("scene", "")
    assert output_shows(S(), True, True, 1.0, thru) == (
        "scene + hands through the effects", "")
    for blend, words in (("depth", "depth-aware"), ("add", "added")):
        laid = _wiring(*FACTORY_FRAME, nodes=[{"kind": "hands", "laid": blend}])
        assert output_shows(S(), True, True, 1.0, laid) == (
            f"scene + hands over the effects · {words}", "")
    two = _wiring(("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                  ("hands.2.layer", "composite.1.over"), ("composite.1", "output.all.image"),
                  nodes=[{"kind": "composite"}, {"kind": "hands", "instance": 2}])
    assert output_shows(S(), True, True, 0.5, two) == (
        "hands through the effects (2) · 50%", "")
    # the scene holds the hands whatever the output's hands switch says: the
    # words never say "off" for hands that are in the picture
    assert output_shows(S(hands=False), True, False, 1.0, inside) == (
        "scene + hands: in the scene as lines", "")
    assert G.hands_words(inside, S(hands=False)) == "hands: in the scene as lines"
    assert G.hands_words(inside, S(picture=False, hands=False)) == "hands: off"
    # why an output is black
    assert output_shows(S(picture=False, hands=False), True, True, 1.0, today)[1] == "nothing"
    assert output_shows(S(dim=0.0), True, True, 1.0, today)[1] == "dim"
    assert output_shows(S(), True, True, 0.0, today)[1] == "master"
    # an output's own wire is named
    wired_out = _wiring(*FACTORY_FRAME, ("channel.a", "output.2.image"))
    assert output_shows(S(), True, True, 1.0, wired_out, 2) == ("channel a by a wire", "")
    assert output_shows(S(), True, True, 1.0, wired_out, 1)[0] == "scene + hands over the effects"


def test_the_graph_line_says_the_wired_frame():
    """`graph_words`: the hands drawn as lines, how a layer is laid on, the
    files with several effects, then each wire in words, or why it builds nothing."""
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", "acid.1.slot.1.image"),
                              ("acid.1.slot.1", "output.all.image"),
                              ("hands.1.layer", "output.2.hands"),
                              nodes=[{"kind": "hands", "draw": "lines", "laid": "depth"}]))
    assert not spec.notes, spec.notes
    assert G.graph_words(spec) == (
        "graph: hands 1 as lines · laid depth-aware · the scene reads shape 1 · "
        "acid 1 slot 1 reads the scene · output all shows acid 1 slot 1 · hands 1 over output 2")
    dormant = {"hands.1.layer → output.2.hands": "no output 2 this frame"}
    assert G.graph_words(spec, dormant).endswith("shows acid 1 slot 1 · no output 2 this frame")
    assert G.graph_words(None) == "graph: empty"
