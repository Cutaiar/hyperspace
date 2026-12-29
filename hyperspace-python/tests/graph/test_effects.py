"""Effects: off reads through, a shared effect is made once into a held texture, a missing file is dormant, instances and slots."""

from __future__ import annotations

import os
import shutil

import frame_runs
import numpy as np
import pytest
from support.graph_faces import Still, _faces, _fbo, _media, _renderer, _rgba
from support.graph_wired import wired
from support.graphview import views as plain_views
from support.outputs import H, W, fbo, rig, run, views, wviews
from wiredframe import Thru

from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, ShapeState

from ._2 import _count, _effects, _end

S = Switches
RED, BLUE = (255, 0, 0), (0, 0, 255)
ALL = "output.all.image"
# the run's end in `frame_runs.section`: under the hands laid over it
UNDER = f"{frame_runs.HANDS_OVER}.under"

moderngl = pytest.importorskip("moderngl")


def _instance(file: str, n: int) -> dict:
    return {"kind": "effect", "file": file, "instance": n}


def note(pair, words):
    return f"wire {G.Wire(*pair)} — {words}"


def _picture(r):
    """A node making last frame's scene as an image."""
    class Picture(G.Node):
        OUTPUT = G.IMAGE

        def image(self, frame):
            return r.scene_pass_of("scene").target.tex

    return Picture


def test_an_off_effect_reads_through_and_runs_no_pass(ctx):
    """Every effect off: no pass and no texture of the pool, the frame
    the one with no effect nodes at all. One on among the off ones: that
    one pass a frame, no other."""

    def every_one_wired(r):
        """Every effect in the run (by its file's @order), switched off."""
        st = r.fx.state
        # (the picture effects that take a picture — a field
        # maker takes none, nor does a generator with no input, Colour)
        names = sorted((n for n, s in st.specs.items()
                        if s.makes != "field" and "image" in G.effect_ports(n)[1]),
                       key=lambda n: (st.specs[n].order, n))
        r.wiring = frame_runs.run(*names)
        return r

    r = every_one_wired(rig(ctx, effects=()))
    calls = _count(r)
    got = run(ctx, r, views(ctx, S()), frames=3)[0]
    assert calls == [] and r.stats["effects"] == [] and r.stats["chain_runs"] == 0
    assert r.fx._tex == []                                # no texture taken
    assert len(_effects(r._graph, _end(r._graph))) >= 12
    bare = rig(ctx, effects=())
    bare._graph_for = lambda vs: G.build_graph(vs, frame_runs.run())   # no effect nodes
    want = run(ctx, bare, views(ctx, S()), frames=3)[0]
    bare_graph = bare._graph_for(views(ctx, S()))
    assert not _effects(bare_graph, _end(bare_graph))
    assert np.array_equal(got, want)
    # one on: one pass a frame, the off ones around it none
    r = every_one_wired(rig(ctx, effects=("warp.1",)))
    calls = _count(r)
    run(ctx, r, views(ctx, S()), frames=3)
    assert [n for n, _ in calls] == ["warp.1"] * 3 and r.stats["effects"] == ["warp.1.slot.1"]
    assert r.stats["chain_runs"] == 1


def test_an_effect_read_twice_runs_once_into_a_held_texture_never_its_consumers_target(ctx):
    """An effect with two consumers (what a placement can make) is painted
    once a frame into a pool texture held for the frame, and each consumer
    shows that; the pool grows by one for it. An on effect whose input is an
    effect with two readers: the held picture is made into a pool texture that
    is not the one its consumer paints into (no feedback loop), no pass reads
    the texture it writes, and the picture is the straight run's, byte for
    byte (the held texture is shown 1:1, half float to half float)."""
    r = rig(ctx, effects=("warp.1",))
    run(ctx, r, views(ctx, S()), frames=1)                 # the scene's texture exists
    Picture = _picture(r)                                  # last frame's scene as the source

    g = G.Graph()
    scene = g.add(Picture("picture"))
    warp = g.add(G.Effect("warp.1", image=scene))
    g.add(G.Shown("fx", image=warp))
    g.add(G.Shown("fx(hands)", image=warp))
    assert g.readers(warp) == 2 and g.pool == 3
    frame = G.Frame(r, ctx, None, W, H, 1.0, 2.0, [], (W, H), 0, r.scene_pass_of("scene").target.fbo, (0, 0, W, H),
                    fx_on=True, stats={"chain_runs": 0})
    frame.graph = g
    calls = _count(r)
    a, b = fbo(ctx), fbo(ctx)
    for end, out in (("fx", a), ("fx(hands)", b)):
        out.use()
        ctx.viewport = (0, 0, W, H)
        g.nodes[end].paint(frame, out)
    assert [n for n, _ in calls] == ["warp.1"] and frame.stats["effects"] == ["warp.1"]
    assert len(r.fx._tex) == 3 and len(frame.data["fx#held"]) == 1
    pa = np.frombuffer(a.read(components=4), dtype=np.uint8)
    assert np.array_equal(pa, np.frombuffer(b.read(components=4), dtype=np.uint8))
    assert pa.any()
    r.scene_pass_of("scene").target.fbo.use()

    r = rig(ctx, effects=("warp.1", "kaleido.1"))
    run(ctx, r, views(ctx, S()), frames=1)                 # the scene's texture exists
    Picture = _picture(r)

    def draw(held: bool):
        g = G.Graph()
        pic = g.add(Picture("picture"))
        warp = g.add(G.Effect("warp.1", image=pic))
        kal = g.add(G.Effect("kaleido.1", image=warp))
        g.add(G.Shown("fx", image=kal))
        if held:                                           # a second reader of warp
            g.add(G.Shown("fx(hands)", image=warp))
        assert g.readers(warp) == (2 if held else 1) and g.pool == (3 if held else 2)
        frame = G.Frame(r, ctx, None, W, H, 1.0, 2.0, [], (W, H), 0, r.scene_pass_of("scene").target.fbo,
                        (0, 0, W, H), fx_on=True, stats={"chain_runs": 0})
        frame.graph = g
        calls = []
        real = r.fx.run_one

        def run_one(name, src, dst, t):
            calls.append((name, src, dst))
            real(name, src, dst, t)

        r.fx.run_one = run_one
        out = fbo(ctx)
        out.use()
        ctx.viewport = (0, 0, W, H)
        g.nodes["fx"].paint(frame, out)
        r.fx.run_one = real
        got = np.frombuffer(out.read(components=4), dtype=np.uint8).copy()
        r.scene_pass_of("scene").target.fbo.use()
        return got, calls, frame

    want, _, _ = draw(False)
    got, calls, frame = draw(True)
    assert [n for n, _, _ in calls] == ["warp.1", "kaleido.1"]
    for _, src, dst in calls:                              # no pass reads what it writes
        assert all(src is not a for a in dst.color_attachments)
    (_, _, held_dst), (_, kal_src, _) = calls
    held = frame.data["warp.1"]
    assert held_dst.color_attachments[0] is held           # warp made into the held texture ...
    assert kal_src is not held                             # ... never kaleido's own source
    assert len(frame.data["fx#held"]) == 1
    assert np.array_equal(got, want) and got.any()


def test_a_faded_composite_makes_its_under_in_a_texture_of_its_own(ctx):
    """A composite below its full under alpha, painted into a pool texture
    for the effect after it: the effect under it never writes the texture
    the composite paints into (which the composite clears before laying the
    under on it)."""
    from hyperspace.view import CompositeState, ViewState

    r = rig(ctx, effects=("warp.1", "kaleido.1"))
    run(ctx, r, views(ctx, S()), frames=1)                 # the scene's texture exists
    Picture = _picture(r)
    g = G.Graph()
    pic = g.add(Picture("picture"))
    warp = g.add(G.Effect("warp.1", image=pic))
    comp = g.add(G.Composite("composite.1", under=warp, under_alpha_of="composite.1"))
    kal = g.add(G.Effect("kaleido.1", image=comp))
    g.add(G.Shown("fx", image=kal))
    s = ViewState(nodes={SHAPE: ShapeState(), "composite.1": CompositeState(0.5)})
    frame = G.Frame(r, ctx, s, W, H, 1.0, 2.0, [], (W, H), 0, r.scene_pass_of("scene").target.fbo,
                    (0, 0, W, H), fx_on=True, stats={"chain_runs": 0})
    frame.graph = g
    painted, written = [], []
    real_paint, real_run = G.Composite.paint, r.fx.run_one

    def paint(fr, dst):
        painted.append(dst)
        real_paint(comp, fr, dst)

    def run_one(name, src, dst, t):
        written.append((name, dst))
        real_run(name, src, dst, t)

    comp.paint = paint
    r.fx.run_one = run_one
    out = fbo(ctx)
    out.use()
    ctx.viewport = (0, 0, W, H)
    try:
        g.nodes["fx"].paint(frame, out)
    finally:
        r.fx.run_one = real_run
    got = np.frombuffer(out.read(components=4), dtype=np.uint8)
    r.scene_pass_of("scene").target.fbo.use()
    assert [n for n, _ in written] == ["warp.1", "kaleido.1"]
    warp_dst = written[0][1]
    assert painted and all(warp_dst is not d for d in painted)
    assert got.any()


def test_an_effect_whose_file_is_missing_reads_through_and_comes_back(ctx, tmp_path):
    """An effect not on disk is skipped with a dormant note naming it and the
    frame equals the run without it; a branch wire on it is dropped with a
    note; putting the file back restores the node. `acid.glsl` removed from
    the effects folder while acid is wired in the run — the folder watch
    picks it up, the graph is built again with no acid node (the run reads
    through it: the picture is the run without acid), a dormant note names
    it, nothing raises and the wires stay; put back, the node is back.
    `scene → foo → acid → output.all.image` with no `foo` on this machine is
    no refused run: the section's run keeps foo (no note), and the renderer
    draws `scene → acid → output.all.image`, foo dormant and named."""
    from hyperspace.fx import FX_DIR, FxState
    from hyperspace.render import Renderer

    folder = tmp_path / "fx"
    shutil.copytree(FX_DIR, folder)
    st = FxState(folder)
    for n in ("acid.1", "warp.1"):
        st.values[n]["on"] = True
    r = Renderer(ctx, fx=st)
    spec = G.read_graph(frame_runs.section("warp.1", "acid.1"))
    r.wiring = frame_runs.wiring_of(spec)
    vs = views(ctx, Switches())
    with_acid = run(ctx, r, vs, frames=2)[0]
    end = r._graph.outputs[0].inputs["image"]
    assert [e.effect for e in G._run_of(end.inputs["image"], r._graph.wiring.overlays)] == ["warp.1", "acid.1"]
    gone = folder / "acid.glsl"
    kept = gone.read_bytes()
    gone.unlink()
    assert "acid.1" in st.poll() and "acid.1" not in st.specs
    got = run(ctx, r, vs, frames=2)[0]
    g = r._graph
    assert [e.effect for e in G._run_of(g.outputs[0].inputs["image"].inputs["image"], r._graph.wiring.overlays)
            ] == ["warp.1"]
    assert g.dormant["acid.1.slot.1"].endswith("no acid effect in this build")
    assert G.run_back(spec, ALL, frame_runs.wiring_of(spec).overlays) == ("warp.1.slot.1", "acid.1.slot.1") and G.Wire("acid.1.slot.1", UNDER) in spec.wires
    assert not np.array_equal(got, with_acid)
    # the run without acid, from a state of its own stepped the same frames
    # (the clocks: two frames, then two more from the same start)
    bare = FxState(folder)
    bare.values["warp.1"]["on"] = True
    plain = Renderer(ctx, fx=bare)
    plain.wiring = frame_runs.run("warp.1")
    pvs = views(ctx, Switches())
    run(ctx, plain, pvs, frames=2)
    assert np.array_equal(got, run(ctx, plain, pvs, frames=2)[0])
    gone.write_bytes(kept)
    os.utime(gone, (1, 1))                             # a stamp the watch has not seen
    assert "acid.1" in st.poll() and "acid.1" in st.specs
    st.values["acid.1"]["on"] = True
    run(ctx, r, vs, frames=1)
    end = r._graph.outputs[0].inputs["image"]
    assert [e.effect for e in G._run_of(end.inputs["image"], r._graph.wiring.overlays)] == ["warp.1", "acid.1"]
    assert "acid.1" not in r._graph.dormant

    spec = G.read_graph(frame_runs.section("foo.1", "acid.1"), effects={"acid", "wobble"})
    assert spec.notes == ()
    assert G.run_back(spec, ALL, frame_runs.wiring_of(spec).overlays) == ("foo.1.slot.1", "acid.1.slot.1")
    g = G.build_graph(plain_views(Switches()), frame_runs.wiring_of(spec),
                      effects=("acid.1", "wobble.1"))
    assert g.run == ("acid.1",)
    assert [e.effect for e in G._run_of(g.outputs[0].inputs["image"].inputs["image"], g.wiring.overlays)
            ] == ["acid.1"]
    assert "no foo effect in this build" in g.dormant["foo.1.slot.1"]
    # a wire on a missing effect that is no run's stays refused
    branch = G.read_graph(frame_runs.over(frame_runs.section(), ("channel.a", "foo.1.slot.1.image"),
                                          ("foo.1.slot.1", "output.2.image")), effects={"acid"})
    assert len(branch.notes) == 2 and all("no foo effect in this build" in n for n in branch.notes)


def test_two_instances_of_one_effect_are_two_passes_with_their_own_values(ctx):
    """`acid` and `acid.2`: two nodes, each its own pass with its own
    values; the second is a pass of its own in the chain (its own mix and
    clock), the frame differs from one acid's, and acid.2's own params act:
    the same rig twice, only acid.2's twist changed, another frame."""
    r = rig(ctx, effects=())
    st = r.fx.state
    st.set_node_counts({"acid": 2})
    st.values["acid.1"]["on"] = st.values["acid.2"]["on"] = True
    r.wiring = frame_runs.wiring_of(G.read_graph(frame_runs.section_of_fx(st)))
    calls = _count(r)
    run(ctx, r, views(ctx, S()), frames=2)
    g = r._graph
    assert isinstance(g.nodes["acid.1.slot.1"], G.Effect) and isinstance(g.nodes["acid.2.slot.1"], G.Effect)
    assert (g.nodes["acid.1.slot.1"].effect, g.nodes["acid.2.slot.1"].effect) == ("acid.1", "acid.2")
    assert [n for n, _ in calls] == ["acid.1", "acid.2"] * 2

    one = rig(ctx, effects=("acid.1",), hands=False)
    a = run(ctx, one, views(ctx, S()))[0]
    two = rig(ctx, effects=("acid.1",), hands=False)
    fx = two.fx.state
    fx.set_node_counts({"acid": 2})
    fx.values["acid.2"].update(on=True, twist=1.5)
    two.wiring = frame_runs.wiring_of(G.read_graph(frame_runs.section_of_fx(fx)))
    b = run(ctx, two, views(ctx, S()))[0]
    assert two.stats["chain_runs"] == 1 and not np.array_equal(a, b)
    both = G.read_graph(frame_runs.section("acid.1", "acid.2"))
    assert G.run_back(both, "output.all.image", frame_runs.wiring_of(both).overlays
                      ) == ("acid.1.slot.1", "acid.2.slot.1")
    assert {(w.src, w.dst) for w in two.wiring.wires} >= {("acid.1.slot.1", "acid.2.slot.1.image")}
    first = dict(fx.values["acid.1"])

    def frame(twist):
        r = rig(ctx, effects=("acid.1",), hands=False)
        st = r.fx.state
        st.set_node_counts({"acid": 2})
        st.values["acid.1"].update(first)
        st.values["acid.2"].update(on=True, twist=twist)
        r.wiring = frame_runs.wiring_of(G.read_graph(frame_runs.section_of_fx(st)))
        return run(ctx, r, views(ctx, S()))[0], st

    c, st_c = frame(0.2)
    d, st_d = frame(1.8)
    assert st_c.values["acid.1"] == st_d.values["acid.1"] == first
    assert not np.array_equal(c, d)


def test_a_window_with_the_hands_under_its_own_slots_runs_that_chain_once_with_one_direct_end(ctx):
    """The graph for an output whose own picture lays the hands before a
    second slot of the effect holds that slot chain and runs it whether or
    not a hand shows (no stand-down; All outputs' end, which no window
    shows, is not built)."""

    for hands in (False, True):
        r = rig(ctx, hands=hands)
        run(ctx, r, wviews(ctx, r, Thru()), frames=2)
        end = r._graph.nodes["output.1"].inputs["image"]
        assert [e.name for e in G._run_of(end.inputs["image"], r._graph.wiring.overlays)] == ["warp.1.slot.2"]
        assert not any(n.startswith("shown(") and n != end.name for n in r._graph.nodes)
        assert r.stats["ends"] == [end.name] and r.stats["effects"] == ["warp.1.slot.2"]
        assert r.stats["chain_runs"] == 1 and r.stats["hands"] is hands
        assert r.stats["direct"] is True


def test_a_slot_is_its_effects_and_an_undeclared_slot_is_refused():
    """No copy node — its entry is refused in words (a file older
    than the build has it migrated before the read); an effect's slot is
    declared by its entry's `slots` and named off it; a wire naming a slot
    the entry does not declare is a note; `slots` is a count from 1 to
    `MAX_SLOTS`."""
    for entry in ({"kind": "copy", "instance": 2}, {"kind": "copy", "of": "acid"}):
        with pytest.raises(G.GraphError, match="unknown node kind 'copy'"):
            G.read_graph(wired(nodes=[entry]))
    spec = G.read_graph(wired(("scene", "acid.2.slot.3.image"),
                              ("acid.2.slot.3", "output.all.image"),
                              nodes=[{"kind": "effect", "file": "acid", "instance": 2,
                                      "slots": 3}]))
    assert spec.notes == () and spec.slots == tuple(G.SlotAt("acid.2", k) for k in (1, 2, 3))
    assert spec.effect_names() == {"acid.2"}
    spec = G.read_graph(wired(("scene", "acid.1.slot.2.image")))
    assert spec.notes == (note(("scene", "acid.1.slot.2.image"), G.SLOT_NOT_DECLARED.format(
        name="acid.1.slot.2", effect="acid.1", have=1, s="", k=2)),)
    for bad in (0, G.MAX_SLOTS + 1, True, "2"):
        with pytest.raises(G.GraphError) as err:
            G.read_graph(wired(nodes=[{"kind": "effect", "file": "acid", "slots": bad}]))
        assert str(err.value) == G.SLOTS_RANGE.format(name="acid.1", slots=bad, most=G.MAX_SLOTS)


def test_an_effect_branch_read_at_two_sizes_is_made_once_each_and_does_not_leak(ctx):
    """acid.2 read by the faces (1024²) and by output 2's
    picture (the frame's size) runs two passes a frame — one per size — and
    neither the effects' pool nor the sized pools grow over 100 frames."""
    size = (160, 120)
    pairs = [("channel.a", "acid.2.slot.1.image"), ("acid.2.slot.1", "shape.1.faces"),
             ("acid.2.slot.1", "output.2.image")]
    r = _renderer(ctx, _media(a=Still(_rgba(16, 9, RED, right=BLUE))), pairs,
                  [_instance("acid", 2)], {"acid": 2}, {"acid.2": {"on": True, "mix": 1.0}})
    vs = [OutputDraw(Switches(), size, target=_fbo(ctx, *size)),
          OutputDraw(Switches(), size, target=_fbo(ctx, *size))]
    s = _faces()
    counts = []
    for k in range(110):
        r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
        counts.append(r.stats["effects"].count("acid.2.slot.1"))
        if k == 9:
            at10 = (len(r.fx._tex), {k: len(v) for k, v in r._pools.items()}, len(r._frames))
    assert ctx.error == "GL_NO_ERROR"
    assert set(counts) == {2}
    assert (len(r.fx._tex), {k: len(v) for k, v in r._pools.items()}, len(r._frames)) == at10
    assert (G.FACE_PIC, G.FACE_PIC) in r._pools


def test_effect_clocks_advance_once_a_frame_however_many_chains_run(ctx):
    """One effect shown by two outputs (and by two outputs with the hands under their own slots, each with
    a chain of its own) advances its clock once a frame: its phase after the
    frames equals the one-output run's."""
    def phase(*states):
        r = rig(ctx, effects=("warp.1",))
        vs = wviews(ctx, r, *states)
        run(ctx, r, vs, frames=6)
        return r.fx.state.phase["warp.1"]

    alone = phase(S())
    assert alone > 0.0
    assert phase(S(), S()) == pytest.approx(alone)
    assert phase(Thru(), Thru()) == pytest.approx(alone)
