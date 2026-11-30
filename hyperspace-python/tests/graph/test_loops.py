"""A loop wire is refused pointing at a delay; a loop through a delay is
legal and reads last frame."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest
from support.graph_delay import _frame as _delay_frame
from support.graph_faces import Still, _empty, _faces, _fbo, _media, _renderer, _rgba
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace.media.frame import MediaFrame
from hyperspace.outputs import Switches, View
from hyperspace.view import ResizeState


def note(pair, words):
    return f"wire {G.Wire(*pair)} — {words}"


FILES = {"warp", "acid", "palette", "kaleido"}
RUN = ("frame", "fx.image")
RED = (255, 0, 0)
DELAY = {"kind": "delay"}
RESIZE = {"kind": "resize"}
WIDE = (160, 90)
ALL = "output.all.image"


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _wires(*pairs):
    return [{"from": a, "to": b} for a, b in pairs]


@pytest.mark.parametrize("sec, effects, loop, found, stands, notes, placed", [
    (section(("acid.2", "palette.image"), ("palette", "acid.2.image"),
             ("hands", "output.1.hands"),
             nodes=[{"kind": "effect", "file": "acid", "instance": 2}]),
     FILES, [("acid.2", "palette.image"), ("palette", "acid.2.image")], 2,
     [("hands", "output.1.hands")],
     ("wire acid.2 → palette.image — that makes a loop (palette → acid.2 → palette)",
      "wire palette → acid.2.image — that makes a loop (acid.2 → palette → acid.2)"), ()),
    (section(("acid.2", "tripcolour.2.image"), ("tripcolour.2", "acid.2.aux")),
     None, [("acid.2", "tripcolour.2.image"), ("tripcolour.2", "acid.2.aux")], 2, [], None, ()),
    ({"wires": _wires(("history", "acid.image"), ("acid", "history.image"))},
     None, [("history", "acid.image"), ("acid", "history.image")], 2, [], None, ()),
    # a short-key placement takes part in the loop
    ({"nodes": [{"kind": "effect", "file": "palette", "after": "acid"}],
      "wires": _wires(("palette", "acid.image"))},
     None, [("palette", "acid.image")], 0, [],
     ("wire palette → acid.image — that makes a loop (acid → palette → acid)",),
     (G.EffectAt("palette", 1, after="acid"),)),
    (section(RUN, ("delay", "delay.image"), nodes=[DELAY]), None, [("delay", "delay.image")], 0,
     [RUN], None, ()),
], ids=["two-nodes", "through-aux", "through-the-history", "through-a-placement",
        "delay-into-itself"])
def test_a_wire_closing_a_loop_is_refused_and_the_rest_stand(
        sec, effects, loop, found, stands, notes, placed):
    spec = G.read_graph(sec, effects=effects)
    assert len(spec.notes) == len(loop), spec.notes
    assert all("makes a loop" in n for n in spec.notes), spec.notes
    for src, dst in loop:
        assert any(f"wire {src} → {dst}" in n for n in spec.notes), spec.notes
    if notes is not None:
        assert spec.notes == notes
    assert spec.wires == tuple(G.Wire(*p) for p in stands)
    assert spec.wiring().placed == placed
    assert len(G.wire_loops([G.Wire(*p) for p in loop])) == found
    assert G.wire_loops([G.Wire("scene", "acid.image")]) == {}


def test_loop_words_name_the_faces_the_backdrop_or_a_plain_loop():
    assert G.loop_words("a → b → a", {("scene", "shape"), ("lookback", "backdrop")}) == (
        G.LOOP_FACES.format(path="a → b → a"))
    assert G.loop_words("a → b → a", {("scene", "hands")}) == (
        G.LOOP_FACES.format(path="a → b → a"))
    assert G.loop_words("a → b → a", {("lookback", "backdrop")}) == (
        G.LOOP_BACKDROP.format(path="a → b → a"))
    assert G.loop_words("a → b → a", {("backdrop", "scene")}) == (
        G.LOOP_BACKDROP.format(path="a → b → a"))
    assert G.loop_words("lookback → acid → lookback", {("acid", "lookback")}) == (
        G.LOOP_PLAIN.format(path="lookback → acid → lookback"))
    assert G.loop_words("a → b → a", {("acid", "b")}) == G.LOOP_PLAIN.format(path="a → b → a")
    for words in (G.LOOP_FACES, G.LOOP_BACKDROP, G.LOOP_PLAIN):
        assert "delay" in words


def test_a_loop_through_a_delay_is_legal():
    spec = G.read_graph(section(RUN, ("scene", "delay.image"), ("delay", "shape.faces"),
                                nodes=[DELAY]))
    assert spec.notes == ()
    pairs = [("delay", "zoomblur.2.image"), ("zoomblur.2", "composite.under"),
             ("scene", "composite.over"), ("composite", "delay.image"),
             ("composite", "output.1.image")]
    spec = G.read_graph(section(*pairs, nodes=[
        {"kind": "composite"}, {"kind": "effect", "file": "zoomblur", "instance": 2}, DELAY]))
    assert spec.notes == ()
    assert G.wire_loops(list(spec.wires)) == {}


def _wired_renderer(ctx, media, pairs, nodes, instances=None, values=None):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost.state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name].update(v)
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=nodes), effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def _views(ctx, size, n=2):
    return [View(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]


def _written(r, name):
    pair = getattr(r, "_delays", {}).get(name)
    return pair.write[0].glo if pair is not None and pair.write is not None else None


def test_a_feedback_loop_never_samples_its_own_target(ctx):
    # an inline loop of effects: zoomblur, palette and a composite round a delay
    pairs = [("delay", "zoomblur.2.image"), ("zoomblur.2", "palette.image"),
             ("palette", "composite.under"), ("scene", "composite.over"),
             ("composite", "delay.image"), ("composite", "output.1.image")]
    nodes = [{"kind": "composite"}, DELAY, {"kind": "effect", "file": "zoomblur", "instance": 2},
             {"kind": "effect", "file": "palette"}]
    r = _wired_renderer(ctx, None, pairs, nodes, {"zoomblur": 2},
                        {"zoomblur.2": {"on": True, "mix": 1.0},
                         "palette": {"on": True, "mix": 1.0}})
    seen: list[tuple[int, int, int | None]] = []
    ran: set[str] = set()
    real_run = r.fx.run_one

    def spy_run(name, src, dst, *a, **k):
        ran.add(name)
        seen.append((src.glo, dst.color_attachments[0].glo, _written(r, "delay")))
        return real_run(name, src, dst, *a, **k)

    r.fx.run_one = spy_run
    s, vs = _faces(), _views(ctx, WIDE, 1)
    for k in range(8):
        _delay_frame(ctx, r, s, vs, WIDE, k)
    assert ctx.error == "GL_NO_ERROR"
    assert {"zoomblur.2", "palette"} <= ran, (ran, r.stats["effects"])
    for src, dst, write in seen:
        assert src != dst, (src, dst)
        assert src != write, (src, write)

    # a delay through a resize and back
    pairs = [("delay", "resize.image"), ("resize", "delay.image"), ("delay", "output.2.image")]
    assert not G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=[DELAY, RESIZE])).notes
    r = _wired_renderer(ctx, None, pairs, [DELAY, RESIZE])
    seen2: list[tuple[int, int | None]] = []
    real = r._refit

    def spy(tex, dst, *a, **k):
        seen2.append((tex.glo, _written(r, "delay")))
        return real(tex, dst, *a, **k)

    r._refit = spy
    # an empty loop stays empty: the pair is seeded with a red frame
    pair = r.delay_pair("delay")
    pair.target(ctx, WIDE).clear(1.0, 0.0, 0.0, 1.0)
    pair.wrote = True
    s, vs = _faces(resize={"resize": ResizeState(size=2)}), _views(ctx, WIDE)
    outs = []
    for k in range(8):
        outs.append(_delay_frame(ctx, r, s, vs, WIDE, k)[1])
    assert ctx.error == "GL_NO_ERROR"
    assert r.delay_pair("delay").holds and r.delay_pair("delay").read[0].size == (64, 36)
    assert tuple(outs[-1][45, 80, :3]) == RED
    assert len(seen2) >= 2 * len(outs)              # the refit runs twice a frame
    for tex, write in seen2:
        assert tex != write, (tex, write)


LOOP = {("composite", "delay.image"), ("delay", "fade.image"), ("fade", "composite.under")}
FB_PAIRS = [("scene", "composite.over"), ("composite", "output.1.image"), *LOOP]
FB_NODES = [{"kind": "composite"}, {"kind": "delay"}]
FB_VALUES = {"fade": {"on": True, "mix": 1.0, "level": graphview.FEEDBACK_LEVEL}}


def test_the_feedback_starter_draws_and_its_trail_fades_to_clear(ctx):
    size = (160, 120)
    r = _renderer(ctx, None, FB_PAIRS, FB_NODES, None, FB_VALUES)
    add = _renderer(ctx, None, FB_PAIRS, [{"kind": "composite", "blend": "add"}, FB_NODES[1]],
                    None, FB_VALUES)
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    va = [View(Switches(), size, target=_fbo(ctx, *size))]
    (first,) = _delay_frame(ctx, r, _faces(), vs, size, 0)
    assert int(first[..., :3].max()) > 0 and "fade" in r.stats["effects"]
    for k in range(1, 8):                                   # (on the opaque ground, a window's)
        (over,) = _delay_frame(ctx, r, _faces(), vs, size, k)
        (piled,) = _delay_frame(ctx, add, _faces(), va, size, k)
    assert int(over[..., :3].sum()) < int(piled[..., :3].sum())
    assert (over[..., :3] == 255).mean() < (piled[..., :3] == 255).mean()  # fewer burnt pixels
    r = _renderer(ctx, None, FB_PAIRS, FB_NODES, None, FB_VALUES)
    r.bg_alpha = 0.0                                        # the see-through ground (cut through)
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    for k in range(8):
        _delay_frame(ctx, r, _faces(), vs, size, k)
    rgb, alpha = [], []
    for k in range(8, 30):
        (px,) = _delay_frame(ctx, r, _empty(), vs, size, k)
        rgb.append(int(px[..., :3].sum()))
        alpha.append(int(px[..., 3].sum()))
    assert rgb[0] > 0 and alpha[0] > 0, (rgb, alpha)            # the trail shows, and covers
    assert all(b < a for a, b in pairwise(rgb[:10])), rgb       # and fades, frame on frame
    assert all(b < a for a, b in pairwise(alpha[:10])), alpha   # alpha with it: towards clear
    assert all(b <= a for a, b in pairwise(rgb)) and all(b <= a for a, b in pairwise(alpha))
    assert int(px.max()) <= 2, int(px.max())                    # gone, alpha included

    # a half-covered pixel decays as fast as a covered one
    size = (64, 48)
    px0 = _rgba(16, 8, (255, 255, 255))
    px0[:, 8:, 3] = 128                                      # the right half: a fringe
    still = Still(px0)
    pairs = [("media.a", "composite.over"), ("composite", "output.1.image"), *LOOP]
    r = _renderer(ctx, _media(a=still), pairs, FB_NODES, None, FB_VALUES)
    r.bg_alpha = 0.0
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    for k in range(4):
        _delay_frame(ctx, r, _empty(), vs, size, k)
    still.f = MediaFrame(np.zeros((8, 16, 4), np.uint8), 1.0, 4)   # the still gone: clear
    (gone,) = _delay_frame(ctx, r, _empty(), vs, size, 4)
    left, right = gone[24, 8], gone[24, 56]                  # one interior, one fringe pixel
    assert left[3] > right[3] > 20, (left, right)
    (later,) = _delay_frame(ctx, r, _empty(), vs, size, 5)
    ratios = [later[24, x, 3] / gone[24, x, 3] for x in (8, 56)]
    assert all(abs(q - graphview.FEEDBACK_LEVEL) < 0.06 for q in ratios), ratios
    ratios = [later[24, x, 0] / gone[24, x, 0] for x in (8, 56)]
    assert all(abs(q - graphview.FEEDBACK_LEVEL) < 0.06 for q in ratios), ratios


def test_loops_in_a_wired_frame_keep_the_loop_words():
    spec = G.read_graph(wired(("shape", "scene.geometry"), ("scene", "shape.faces")))
    assert note(("scene", "shape.faces"),
                G.LOOP_FACES.format(path="shape → scene → shape")) in spec.notes
    assert G.Wire("scene", "shape.faces") not in spec.wires
    spec = G.read_graph(wired(("scene", "backdrop.scene"), ("backdrop", "acid.image"),
                              ("acid", "backdrop.image")))
    # (an effect between the backdrop and itself is a plain loop)
    w = ("acid", "backdrop.image")
    assert note(w, G.LOOP_PLAIN.format(path="backdrop → acid → backdrop")) in spec.notes
    assert G.Wire(*w) not in spec.wires
    # (what a delay keeps is for the frames after: the backdrop's past under
    # the backdrop is no loop)
    assert G.read_graph(wired(("scene", "backdrop.scene"), ("backdrop", "delay.image"),
                              ("delay", "backdrop.image"),
                              nodes=[{"kind": "delay"}])).notes == ()
    # the cover reads the scene's faces by its drawn wire — a pin of the
    # scene, so a loop through it runs through the scene; unwired, no edge
    # is read (the cover into a cut's mask)
    cut = [{"kind": "cut"}]
    loop = (("channel.a", "cut.image"), ("shape", "scene.geometry"), ("cut", "shape.faces"))
    assert G.read_graph(wired(*loop, nodes=cut)).notes == ()
    spec = G.read_graph(wired(*loop, ("scene.cover", "cut.mask"), nodes=cut))
    assert note(("cut", "shape.faces"), G.LOOP_FACES.format(
        path="shape → scene → scene.cover → cut → shape")) in spec.notes
    assert G.Wire("cut", "shape.faces") not in spec.wires
    assert not hasattr(G, "HIDDEN_EDGES") and not hasattr(G, "IMPLICIT_EDGES")
    # a wire into what a delay keeps is for the frames after: no loop
    spec = G.read_graph(wired(("delay", "acid.image"), ("acid", "delay.image"),
                              ("acid", "output.all.image"), nodes=[{"kind": "delay"}]))
    assert spec.notes == ()
    # (the look-back is retired — a live read refuses any wire
    # to or from it, its old capture port too, and an entry of it, in words)
    retired = f"lookback: {G.LOOKBACK_RETIRED}"
    for pair, name in ((("scene", "lookback.capture"), "lookback"),
                       (("scene", "lookback.image"), "lookback"),
                       (("lookback", "output.all.image"), "lookback"),
                       (("lookback.echo.3", "output.all.image"), "lookback.echo.3")):
        spec = G.read_graph(wired(pair))
        assert spec.notes == (note(pair, f"{name}: {G.LOOKBACK_RETIRED}"),), pair
        assert spec.wires == (), pair
    assert G.read_graph(wired(nodes=[{"kind": "lookback"}])).notes == (retired,)
    # through a delay a loop is legal
    spec = G.read_graph(wired(("shape", "scene.geometry"), ("scene", "delay.image"),
                              ("delay", "shape.faces"), nodes=[{"kind": "delay"}]))
    assert spec.notes == ()
