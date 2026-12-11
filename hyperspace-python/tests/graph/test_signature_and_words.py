"""The signature fingerprints what each output shows; the GRAPH and OUTPUT
words are read off the wires."""

from __future__ import annotations

import numpy as np
from support.graph_frame import views
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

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
    """`ui.output_shows` over wired sections: the picture behind the hands
    a hands overlay group's composites lay over it, then where the hands
    come from — in the scene, or over, with its node and blend; the
    black outputs say why. With no group nothing is seen through."""
    over = frozenset({"composite.8", "composite.9"})       # FACTORY_FRAME's
    in_scene = [("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                ("scene", "output.all.image")]
    scene_2 = {"kind": "scene", "instance": 2}
    today = _wiring(*FACTORY_FRAME)
    assert output_shows(S(), 1.0, today, groups=over) == (
        "scene + hands over", "", "hands: over")
    assert G.hands_words(today, groups=over) == "hands: over"
    # no group: the composite is the picture, the hands' scene one of its
    assert output_shows(S(), 1.0, today)[:2] == ("composite 9 + hands in the scene", "")
    # no wiring is the empty frame
    assert output_shows(S(), 1.0)[:2] == ("black — nothing is wired into it", "nothing")
    assert G.hands_words(G.EMPTY) == "hands: none"
    inside = _wiring(*in_scene)
    assert output_shows(S(), 1.0, inside)[:2] == ("scene + hands in the scene", "")
    assert G.hands_words(inside) == "hands: in the scene"
    # the hands' scene laid over, alone, with nothing under it, is the whole picture
    glass = _wiring(("hands.1", "scene.2.geometry"), ("scene.2", "composite.1.over"),
                    ("composite.1", "output.all.image"), nodes=[scene_2])
    laid = frozenset({"composite.1"})
    assert output_shows(S(), 1.0, glass, groups=laid)[:2] == ("hands", "")
    assert G.hands_words(glass, groups=laid) == "hands: over"
    # the blend is the composite's that lays the hands' scene
    for blend, words in (("depth", "depth-aware"), ("add", "added"), ("screen", "screened")):
        depth = [("scene.depth", "composite.8.depth")] if blend == "depth" else []
        blended = _wiring(*FACTORY_FRAME, *depth,
                          nodes=[{"kind": "composite", "instance": 8, "blend": blend}])
        assert output_shows(S(), 1.0, blended, groups=over)[:2] == (
            f"scene + hands over · {words}", "")
    two = _wiring(("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                  ("scene", "composite.1.under"), ("hands.2", "scene.2.geometry"),
                  ("scene.2", "composite.1.over"), ("composite.1", "output.all.image"),
                  nodes=[{"kind": "hands", "instance": 2}, scene_2])
    assert output_shows(S(), 0.5, two, groups=laid)[:2] == (
        "scene + hands in the scene (1) · over (2) · 50%", "")
    # why an output is black: its picture mute takes the hands laid over it too
    assert output_shows(S(picture=False), 1.0, today, groups=over)[:2] == (
        "black — its picture is muted", "nothing")
    assert output_shows(S(picture=False), 1.0, inside)[1] == "nothing"
    assert output_shows(S(dim=0.0), 1.0, today, groups=over)[1] == "dim"
    assert output_shows(S(), 0.0, today, groups=over)[1] == "master"
    # an output's own wire is named, and its hands are its own picture's
    wired_out = _wiring(*FACTORY_FRAME, ("channel.a", "output.2.image"))
    assert output_shows(S(), 1.0, wired_out, 2, groups=over)[:2] == ("channel a by a wire", "")
    assert G.hands_words(wired_out, 2, groups=over) == "hands: none"
    assert output_shows(S(), 1.0, wired_out, 1, groups=over)[0] == "scene + hands over"


def test_the_graph_line_says_the_wired_frame():
    """`graph_words`: every hands node when there are several, the files
    with several effects, then each wire in words, or why it builds nothing.
    A lone hands node is not named apart from its wires."""
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", "acid.1.slot.1.image"),
                              ("acid.1.slot.1", "output.all.image"),
                              ("acid.1.slot.1", "composite.1.under"),
                              ("hands.1", "scene.2.geometry"),
                              ("scene.2", "composite.1.over"),
                              ("composite.1", "output.2.image"),
                              nodes=[{"kind": "hands"}, {"kind": "hands", "instance": 2},
                                     {"kind": "scene", "instance": 2}]))
    assert not spec.notes, spec.notes
    assert G.graph_words(spec) == (
        "graph: hands 1 · hands 2 · scene · the scene reads shape 1 · "
        "acid 1 slot 1 reads the scene · output all shows acid 1 slot 1 · "
        "acid 1 slot 1 under in composite 1 · scene 2 reads hands 1 · "
        "scene 2 over in composite 1 · output 2 shows composite 1")
    dormant = {"composite.1 → output.2.image": "no output 2 this frame"}
    assert G.graph_words(spec, dormant).endswith(
        "scene 2 over in composite 1 · no output 2 this frame")
    one = G.read_graph(wired(("hands.1", "scene.geometry"), ("scene", "output.all.image"),
                             nodes=[{"kind": "hands"}]))
    assert G.graph_words(one) == "graph: the scene reads hands 1 · output all shows the scene"
    assert G.graph_words(None) == "graph: empty"
