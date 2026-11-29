"""Plan 35 B, M (T2): the builder and today's frame as wires.

`graph.build_graph` builds a wired frame from its wires alone — nothing
unreached, one end (`Shown`) per picture, the mutes read per window each
frame and never a rebuild, an effect's slots (`Slot`, plan 89) with its knobs and
a hands mute reaching into a through chain (plan 36 T1: the stand-down
is gone). `graphmigrate.
frame_wires` / `output_wires` write today's frame (`default_graph` from
the switches) as those wires, and `signature` proves the two equal node
for node over every golden case (Review Focus 1) — against the live
`default_graph` and against the recorded reference
(`tests/fixtures/frame-signatures.json`, `tools/golden_frames.py
--signatures`), which T4 keeps when the switch half goes.

The GL half (the mutes' pixels, the through chain, the one end) draws through
the golden tool's rig with two synthetic hands, and skips without a
standalone context."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from hyperspace import graph as G
from hyperspace import graphmigrate as M
from hyperspace.outputs import Switches, View

ROOT = Path(__file__).resolve().parents[1]
SIZE = (240, 150)


def w(a, b):
    return {"from": a, "to": b}


def wires_of(pairs):
    return [w(a, b) for a, b in pairs]


def wired(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes), "wires": wires_of(pairs)}


def views(n=2, **sw):
    return [View(Switches(**sw), SIZE) for _ in range(n)]


def the_frame(section: dict | None = None, **kw) -> dict:
    """`section` (an old one, before the wired frame) as `migrate` will
    land it from T3: renamed, then written as a wired frame — the step
    before plan 36 T4's look-back split (read it with `placements`, as
    the migration does)."""
    section = section or {}
    return M.wired_section(M.renamed(section), G.read_graph(section), **kw)


def landed(section: dict | None = None, look: str = "off", **kw) -> dict:
    """`the_frame` with its look-back split as `look` says (plan 36 T4):
    the frame a load lands."""
    return M.split_lookback(the_frame(section, **kw), look)


# ---------------------------------------------------------------- frame_wires

def test_frame_wires_of_the_default_section():
    entries, got = M.frame_wires(G.read_graph({}))
    assert entries == []
    assert got == wires_of([("shape", "scene.geometry"), ("scene", "lookback.image"),
                            ("lookback", "output.all.image"),
                            ("hands.layer", "output.all.hands"),
                            ("hands.layer", "output.all.guide"),
                            ("scene", "lookback.capture")])


RUN = {"wires": wires_of([("frame", "acid.image"), ("acid", "palette.image"),
                          ("palette", "fx.image")])}
BACK = {"wires": wires_of([("frame", "fx.image"), ("media.c", "backdrop.image")])}
VARIANTS = {
    "run": (RUN, {}, [], [
        ("shape", "scene.geometry"), ("scene", "lookback.image"), ("lookback", "acid.image"),
        ("acid", "palette.image"), ("palette", "output.all.image"),
        ("hands.layer", "output.all.hands"), ("hands.layer", "output.all.guide"),
        ("scene", "lookback.capture")]),
    "backdrop": (BACK, {}, [], [
        ("shape", "scene.geometry"), ("scene", "backdrop.scene"), ("backdrop", "lookback.image"),
        ("scene", "lookback.occluder"), ("lookback", "output.all.image"),
        ("hands.layer", "output.all.hands"), ("hands.layer", "output.all.guide"),
        ("scene", "lookback.capture")]),
    "backdrop.history": (BACK, {"backdrop_history": True}, [], [
        ("shape", "scene.geometry"), ("scene", "backdrop.scene"), ("backdrop", "lookback.image"),
        ("lookback", "output.all.image"), ("hands.layer", "output.all.hands"),
        ("hands.layer", "output.all.guide"), ("backdrop", "lookback.capture")]),
    "holds": ({"nodes": [{"kind": "history", "holds": "scene+hands"}]}, {},
              [{"kind": "composite"}], [
        ("shape", "scene.geometry"), ("scene", "lookback.image"),
        ("lookback", "output.all.image"), ("hands.layer", "output.all.hands"),
        ("hands.layer", "output.all.guide"), ("scene", "composite.under"),
        ("hands.layer", "composite.over"), ("composite", "lookback.capture")]),
    "in-scene": ({"nodes": [{"kind": "hands", "into": "scene"}]}, {}, [], [
        ("hands", "scene.geometry"), ("shape", "scene.geometry"), ("scene", "lookback.image"),
        ("lookback", "output.all.image"), ("hands.guide", "output.all.guide"),
        ("scene", "lookback.capture")]),
    "depth": ({"nodes": [{"kind": "hands", "laid": "depth"}]}, {}, [], [
        ("shape", "scene.geometry"), ("scene", "lookback.image"),
        ("lookback", "output.all.image"), ("hands.layer", "output.all.hands"),
        ("hands.layer", "output.all.guide"), ("scene", "lookback.capture")]),
    "holds+depth": ({"nodes": [{"kind": "history", "holds": "scene+hands"},
                               {"kind": "hands", "laid": "depth"}]}, {},
                    [{"kind": "composite", "blend": "depth"}], [
        ("shape", "scene.geometry"), ("scene", "lookback.image"),
        ("lookback", "output.all.image"), ("hands.layer", "output.all.hands"),
        ("hands.layer", "output.all.guide"), ("scene", "composite.under"),
        ("hands.layer", "composite.over"), ("composite", "lookback.capture")]),
}


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_frame_wires_variants(name):
    section, kw, entries, pairs = VARIANTS[name]
    got_entries, got = M.frame_wires(G.read_graph(section), **kw)
    assert got_entries == entries
    assert got == wires_of(pairs)


def test_the_wired_section_reads_as_a_wired_frame():
    """`wired_section`: the marker first, the run's wires gone (`frame`
    and `fx` named nowhere), the hands' `into` and the look-back's `holds`
    taken out (they are wires now), the frame appended; it reads with no
    note."""
    sec = {"nodes": [{"kind": "hands", "into": "scene", "draw": "lines"},
                     {"kind": "hands", "instance": 2},
                     {"kind": "history", "holds": "scene+hands"}],
           "wires": [*RUN["wires"], w("hands.2", "output.2.hands")]}
    got = the_frame(sec)
    assert list(got) == ["frame", "nodes", "wires"]
    assert got["nodes"] == [{"kind": "hands", "draw": "lines"}, {"kind": "hands", "instance": 2}]
    assert not any(x in ("frame", "fx") for e in got["wires"]
                   for x in (e["from"], e["to"].rpartition(".")[0]))
    assert got["wires"][0] == w("hands.2.layer", "output.2.hands")
    spec = G.read_graph(got, placements=True)
    assert spec.wired and spec.notes == ()


# ---------------------------------------------------------------- output_wires

ACID = {"wires": wires_of([("frame", "acid.image"), ("acid", "fx.image")])}
THROUGH = [{"kind": "composite"}, {"kind": "effect", "file": "acid", "slots": 2},
           w("lookback", "composite.under"), w("hands.layer", "composite.over"),
           w("composite", "acid.slot.2.image"), w("acid.slot.2", "output.N.image"),
           w("ground", "output.N.hands")]
STATES = {
    (True, True, False): [],
    (True, True, True): THROUGH,
    (True, False, False): [w("ground", "output.N.hands"), w("ground", "output.N.guide")],
    (True, False, True): [w("ground", "output.N.hands"), w("ground", "output.N.guide")],
    (False, True, False): [w("ground", "output.N.image")],
    (False, True, True): [e for e in THROUGH if e != w("lookback", "composite.under")],
    (False, False, False): [w("ground", "output.N.image"), w("ground", "output.N.hands"),
                            w("ground", "output.N.guide")],
    (False, False, True): [w("ground", "output.N.image"), w("ground", "output.N.hands"),
                           w("ground", "output.N.guide")],
}


def _for(n: int, got: list[dict]) -> list[dict]:
    return [{k: v.replace("output.N.", f"output.{n}.") if isinstance(v, str) else v
             for k, v in e.items()} for e in got]


@pytest.mark.parametrize("state", sorted(STATES))
def test_output_wires_for_each_state(state):
    """The eight `Shows` against today's `outputs.route` table, output 3 of
    the default section with the run `acid`."""
    spec = G.read_graph(the_frame(ACID), placements=True)
    shows = M.Shows(*state)
    assert M.output_wires(spec, 3, shows) == _for(3, STATES[state])


def test_through_with_an_empty_run_writes_the_composite_alone():
    spec = G.read_graph(the_frame({}), placements=True)
    assert M.output_wires(spec, 2, M.Shows(through=True)) == [
        {"kind": "composite"}, w("lookback", "composite.under"),
        w("hands.layer", "composite.over"), w("composite", "output.2.image"),
        w("ground", "output.2.hands")]


def test_two_throughs_take_their_own_instances():
    sec = the_frame(ACID)
    sec = M.with_output_wires(sec, 2, M.Shows(through=True))
    got = M.output_wires(G.read_graph(sec, placements=True), 3,
                         M.Shows(scene=False, through=True))
    assert got[:2] == [{"kind": "composite", "instance": 2},
                       {"kind": "effect", "file": "acid", "slots": 3}]
    assert G.read_graph(M.with_output_wires(sec, 3, M.Shows(scene=False, through=True)),
                        placements=True).notes == ()


# ---------------------------------------------------------------- Review Focus 1


# ---------------------------------------------------------------- Review Focus 2

def test_nothing_unreached_is_built():
    g = G.build_graph(views(), G.read_graph(G.read_graph({"frame": "wired"}).to_json()).wiring())
    assert g.order and all(isinstance(n, G.Output) for n in g.order)
    g = G.build_graph(views(), G.read_graph(wired(("shape", "scene.geometry"))).wiring())
    assert all(isinstance(n, G.Output) for n in g.order)
    assert g.run == ()


def test_a_scene_on_a_backdrop_is_drawn_see_through():
    on = wired(("shape", "scene.geometry"), ("channel.a", "backdrop.image"),
               ("scene", "backdrop.scene"), ("backdrop", "output.all.image"))
    g = G.build_graph(views(1), G.read_graph(on).wiring())
    assert g.nodes["scene"].ground == 0.0
    alone = wired(("shape", "scene.geometry"), ("scene", "output.all.image"))
    g = G.build_graph(views(1), G.read_graph(alone).wiring())
    assert g.nodes["scene"].ground is None


def test_a_scene_laid_over_by_a_composite_is_drawn_see_through():
    """A scene into a composite's `over` — straight, or through effects —
    clears see-through as one on the backdrop does, and the effects between
    keep that ground (`Effect.laid_over`), so `over` covers the `under` only
    where the shape draws. A scene that is the `under`, or an effect that is
    not laid over anything, keeps the window's opaque ground."""
    comp, kal = {"kind": "composite"}, {"kind": "effect", "file": "kaleido"}
    fx = frozenset({"kaleido"})

    def built(*pairs, nodes=(comp,)):
        return G.build_graph(views(1), G.read_graph(wired(*pairs, nodes=nodes)).wiring(),
                             effects=fx)

    g = built(("shape", "scene.geometry"), ("channel.a", "composite.under"),
              ("scene", "composite.over"), ("composite", "output.all.image"))
    assert g.nodes["scene"].ground == 0.0
    g = built(("shape", "scene.geometry"), ("channel.a", "composite.under"),
              ("scene", "kaleido.image"), ("kaleido", "composite.over"),
              ("composite", "output.all.image"), nodes=(comp, kal))
    assert g.nodes["scene"].ground == 0.0
    assert g.nodes["kaleido"].laid_over and g.nodes["kaleido"].see_through
    g = built(("shape", "scene.geometry"), ("channel.a", "composite.over"),
              ("scene", "composite.under"), ("composite", "output.all.image"))
    assert g.nodes["scene"].ground is None
    g = built(("shape", "scene.geometry"), ("scene", "kaleido.image"),
              ("kaleido", "output.all.image"), nodes=(kal,))
    assert g.nodes["scene"].ground is None
    assert not g.nodes["kaleido"].laid_over and not g.nodes["kaleido"].see_through
    # "add" ignores the over's alpha (black adds nothing): nothing to keep
    g = built(("shape", "scene.geometry"), ("channel.a", "composite.under"),
              ("scene", "composite.over"), ("composite", "output.all.image"),
              nodes=({"kind": "composite", "blend": "add"},))
    assert g.nodes["scene"].ground is None


def test_a_delays_write_runs_once_after_every_end():
    """(Plan 90 H2: the look-back's capture, which ran after every end, is
    retired; a delay's write is the sink that keeps the frame's picture
    for the frames after.) Each delay writes once a frame, after every end
    — what the windows show this frame is drawn before it is kept."""
    sec = wired(("shape", "scene.geometry"), ("scene", "output.all.image"),
                ("channel.a", "output.2.image"), ("scene", "delay.image"),
                ("delay", "output.3.image"), nodes=[{"kind": "delay"}])
    g = G.build_graph(views(3), G.read_graph(sec).wiring())
    writes = [n for n in g.order if isinstance(n, G.DelayWrite)]
    assert [n.name for n in writes] == ["delay(write)"]
    ends = [n for n in g.order if isinstance(n, G.Shown)]
    assert len(ends) == 3                         # three ends
    at = g.order.index(writes[0])
    assert all(g.order.index(n) < at for n in ends)
    assert writes[0].inputs == {"image": g.nodes["scene"]}


def test_a_slot_reads_its_effects_knobs():
    c = G.Slot("acid.slot.2", "acid")
    assert c.effect == "acid" and c.name == "acid.slot.2" and c.placed == "wire"


def test_one_end_for_two_outputs_of_one_picture_is_built_once():
    g = G.build_graph(views(2), G.read_graph(landed({})).wiring())
    ends = [n for n in g.order if isinstance(n, G.Shown)]
    assert len(ends) == 1
    assert all(out.inputs["image"] is ends[0] for out in g.outputs)


def test_the_hands_guide_is_its_layers_own_while_the_layer_is_built():
    """`hands.guide` is the layer's split-out guide while `hands.layer` is
    built (the default graph's `scene_readout`), else the guide alone."""
    alone = landed({"nodes": [{"kind": "hands", "into": "scene"}]})
    g = G.build_graph(views(1), G.read_graph(alone).wiring())
    assert isinstance(g.outputs[0].inputs["readout"], G.Readout)
    both = M.with_output_wires(alone, 2, M.Shows(scene=False))
    g = G.build_graph(views(2), G.read_graph(both).wiring())
    layer = g.outputs[1].inputs["hands"]
    assert isinstance(layer, G.HandsLayer) and g.outputs[0].inputs["readout"] is layer
    assert layer.readout == "always"              # the hands are in the scene too


# ---------------------------------------------------------------- the GL half

@pytest.fixture(scope="module")
def ctx():
    try:
        import moderngl

        c = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    yield c


@pytest.fixture(autouse=True)
def _current(request):
    """This module's context current again before each test that draws on
    it: a test on this worker since may have made and released its own
    (tests/conftest.py's `ctx`), which leaves none current."""
    if "ctx" in request.fixturenames:
        request.getfixturevalue("ctx").__enter__()


def _fbo(ctx):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer(SIZE, 4)])


def _px(f) -> np.ndarray:
    w_, h_ = f.size
    return np.frombuffer(f.read(components=4), np.uint8).reshape(h_, w_, 4)[::-1].astype(int)


def test_a_mute_never_reaches_a_composite_another_reader_takes():
    """A composite a delay also records (or any reader outside the
    window's chain) keeps its hands: one window's mute cannot reach
    another's picture, nor what is kept for the frames after. (Plan 90 H2:
    the delay where the look-back's capture was.)"""
    d = [{"kind": "composite"}, {"kind": "delay"}]
    shared = wired(("shape", "scene.geometry"), ("composite", "delay.image"),
                   ("scene", "composite.under"), ("hands.layer", "composite.over"),
                   ("composite", "output.2.image"),
                   ("delay", "output.all.image"), nodes=d)
    g = G.build_graph(views(2), G.read_graph(shared).wiring())
    assert g.nodes["composite"].mute_hands == ()
    alone = wired(("shape", "scene.geometry"), ("scene", "delay.image"),
                  ("scene", "composite.under"), ("hands.layer", "composite.over"),
                  ("composite", "output.2.image"),
                  ("delay", "output.all.image"), nodes=d)
    g = G.build_graph(views(2), G.read_graph(alone).wiring())
    assert g.nodes["composite"].mute_hands == (1,)


def test_laid_on_a_second_hands_entry_reads_in_a_wired_frame():
    """Carried from T2: in a wired frame any hands node may have a layer, so
    `laid` sits on the entry whose layer is laid — hands 2's here (hands 1
    in the scene, hands 2 the layer laid depth-aware), migrated and read
    with no note, said back on the same entry, and built depth-aware."""
    old = {"nodes": [{"kind": "hands", "into": "scene"},
                     {"kind": "hands", "instance": 2, "laid": "depth"}]}
    assert G.read_graph(old).laid == "depth"
    sec, notes = M.seven({"values": {}, "graph": old}, {})
    spec = G.read_graph(sec["graph"])
    assert notes == [] and spec.notes == () and spec.wired
    assert (spec.laid, spec.laid_on) == ("depth", 2)
    assert {"kind": "hands", "instance": 2, "laid": "depth"} in spec.to_json()["nodes"]
    again = G.read_graph(spec.to_json())
    assert (again.laid, again.laid_on) == ("depth", 2) and again.to_json() == spec.to_json()
    # (plan 36 T2: `laid` is hands 2's layer's own — how an output lays that
    # layer; this frame lays none, the hands are in the scene)
    g = G.build_graph(views(1), spec.wiring())
    assert g.outputs[0].inputs["hands"] is None and g.outputs[0].blend == "over"
    laid = G.read_graph({**spec.to_json(), "wires": [
        *spec.to_json()["wires"], {"from": "hands.2.layer", "to": "output.all.hands"},
        {"from": "hands.2", "to": "hands.2.layer.hands"}]})
    assert laid.notes == ()
    g = G.build_graph(views(1), laid.wiring())
    assert g.outputs[0].inputs["hands"].name == "hands.2.layer"
    assert g.outputs[0].blend == "depth"
    with pytest.raises(G.GraphError, match="laid twice"):
        G.read_graph(wired(nodes=[{"kind": "hands", "laid": "add"},
                                  {"kind": "hands", "instance": 2, "laid": "depth"}]))


def test_the_signature_follows_what_the_sinks_read():
    """T3 review: two frames alike but for what a delay writes (`scene` or
    `backdrop → delay.image`) differ in `signature` — the sinks are read by
    their chains. (Plan 90 H2: the look-back's record, the other sink, is
    retired.)"""
    head = (("shape", "scene.geometry"), ("channel.a", "backdrop.image"),
            ("scene", "backdrop.scene"), ("backdrop", "output.all.image"))

    def sig(*pairs, nodes=()):
        spec = G.read_graph(wired(*head, *pairs, nodes=nodes))
        assert not spec.notes, spec.notes
        # (two windows: a wire into an output not open builds nothing, T4)
        return G.signature(G.build_graph(views(2), spec.wiring()))

    d = [{"kind": "delay"}]
    assert (sig(("scene", "delay.image"), ("delay", "output.2.image"), nodes=d)
            != sig(("backdrop", "delay.image"), ("delay", "output.2.image"), nodes=d))


