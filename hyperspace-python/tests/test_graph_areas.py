"""Plan 28 N9 — the GRAPH page organised by concern; idle macros off the canvas.

The owner's words of 2026-10-20: "all things audio need to live in one
area; all things geometry should be grouped in another area; all things
shader should be grouped in another area … Also, there are macros sitting
there that don't connect to anything." So the auto layout lays the canvas
in titled areas left to right — controllers → audio (the small *other*
under it) → modulation → geometry → shaders (`graphview.AREA`, the one
table) — each laid out by its own depth, the shaders' chain wrapped in
rows of four; and a node with nothing in and nothing out (an unused
macro, an unpatched LFO, a group no cable reaches, an effect switched off
with no cable) is not drawn: its area shows one idle line that expands to
show them, and the chain a through wire over the off effects. The head's
area chips and a click on a title frame an area.

Headless, on N7's harness (tests/test_graph_legible.py): the shell's rig
with a loadable patch loaded through the scratch library, a render graph
built by `graph.default_graph` — a two-effect graph, and the
real chain of every effect file this build has, wired by each graph
fixture under tests/fixtures/presets — the APC40 as a real
`devices.MidiDevice` over a stand-in adapter, the page drawn for real on
`imgui_node_editor`. No loadable patch is edited or added."""

import json
from pathlib import Path

import pytest
from imgui_bundle import imgui
from test_graphview import views
from test_ui_shell import frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import graphview, ui_graph
from hyperspace.fx import FxState
from hyperspace.outputs import Switches

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "presets"
# (plan 33 T6: the `/5` fixtures — T4's and T5's proofs, a channel's own
# shaders into the faces, the backdrop, a switch — are laid out with the rest)
WIRED = sorted(p.stem for p in FIXTURES.glob("*.json")
               if "graph" in json.loads(p.read_text()))
# every effect file, by its @order: the chain an old loadable patch with every one
# on lands as (plan 33 T7: `names()` is by name — there is no stack)
# (plan 67 F1: the picture effects — a field maker takes no picture to chain)
# (the picture effects that take one: a field maker, or Colour, takes no picture)
REAL = tuple(sorted((n for n, s in FxState().specs.items()
                     if s.makes != "field" and "image" in G.effect_ports(n)[1]),
                    key=lambda n: (FxState().specs[n].order, n)))
@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def drawn_ids(rig, monkeypatch):
    """The nodes the page draws next frame (its `_node_shown` calls)."""
    seen: list[str] = []
    real = ui_graph._node_shown
    monkeypatch.setattr(ui_graph, "_node_shown", lambda st, n, drawn: (seen.append(n.id),
                                                                        real(st, n, drawn)))
    frame(rig.panel, "graph")
    monkeypatch.setattr(ui_graph, "_node_shown", real)
    return seen


def back_wires(view, idle_open=()):
    """The drawn wires (cables between drawn nodes, the through wires) whose
    end is not right of their start on the laid-out canvas, less the
    shaders' row returns (`graphview.returns`)."""
    lay = graphview.layout(view, collapsed=lambda nid: True, idle_open=idle_open)
    shown = {n.id for n in view.nodes if not n.idle or n.area in set(idle_open)}
    x = {nid: xy[0] for nid, xy in lay.nodes.items()}
    ok = graphview.returns(view, lay)
    out = []
    for c in (*view.cables, *lay.throughs):
        a, b = graphview.node_of(view, c.src_port), graphview.node_of(view, c.dst_port)
        if a in shown and b in shown and x[a] >= x[b] and c.id not in ok:
            out.append(c.id)
    return out


# ---------------------------------------------------------------- the areas

# the bands left to right, held here rather than read from `graphview.BANDS`,
# so two bands given one rank there fail this test instead of merging in it
BANDS = (
    {graphview.CONTROLLERS, graphview.AUDIO, graphview.OTHER},  # what moves the params
    {graphview.MODULATION},
    {graphview.MEDIA, graphview.SCENE_AREA},                    # what makes a picture
    {graphview.EFFECTS_AREA},                                   # what works on a picture
    {graphview.OUTPUTS_AREA},
)


def test_the_bands_are_the_layouts():
    """Each band here is one rank of `graphview.BANDS`, each rank its own,
    left to right, and every area is in one band."""
    ranks = [{graphview.BANDS[a] for a in band} for band in BANDS]
    assert all(len(r) == 1 for r in ranks), ranks
    flat = [r.pop() for r in ranks]
    assert flat == sorted(set(flat)) and len(flat) == len(set(flat)), flat
    assert set().union(*BANDS) == set(graphview.BANDS) == set(graphview.ORDER)


def test_a_scene_picture_into_a_switch_runs_back_by_design(rig):
    """Plan 33 T6: an effect on the scene wired into a switch (`scene →
    acid.2 → switch.in1`, the switch into output 2) is the scene's
    picture — it stays with the effects — so its cable into the switch,
    which sits with the media, runs back: one of `returns` (as a wrapped
    row's is). No other wire runs back. (Into the faces, the pattern or the
    backdrop a scene picture is a loop — the scene draws them — and is
    never built.)"""
    from hyperspace.params import declare_switches
    spec = G.read_graph({"frame": "wired",
                         "nodes": [{"kind": "effect", "file": "acid", "instance": 2},
                                   {"kind": "switch"}],
                         "wires": [{"from": "shape", "to": "scene.geometry"},
                                   {"from": "scene", "to": "output.all.image"},
                                   {"from": "scene", "to": "acid.2.image"},
                                   {"from": "acid.2", "to": "switch.in1"},
                                   {"from": "switch", "to": "output.2.image"}]})
    assert not spec.notes
    declare_switches(rig.reg, ["switch"])
    g = G.build_graph(views(Switches(), Switches()), spec.wiring(),
                        effects=REAL + ("acid.2",))
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    assert view.node("render:acid.2").area == graphview.EFFECTS_AREA
    assert view.node("render:switch").area == graphview.MEDIA
    lay = graphview.layout(view, collapsed=lambda nid: True)
    back = graphview.returns(view, lay)
    into = next(c for c in view.cables if c.dst_port == "rin:switch/in1")
    assert into.id in back
    assert back_wires(view) == []


# ---------------------------------------------------------------- idle nodes


def test_idle_rule_per_kind():
    """`is_idle` by kind: a macro idle only while empty and uncabled; an
    LFO and a group node on no cable alone; a device only while lost or
    off (a connected one is drawn unmapped, a placeholder has rows); a
    modifier, the analyzer, a render node never by this rule (an off
    effect is `build`'s: `effect_off`). The idle words name an off device
    and a lost one apart."""
    from hyperspace.routing import Macro, Sub
    V = graphview.VNode
    assert graphview.is_idle(V("macro.1", "macro", "m"), {})
    assert not graphview.is_idle(V("macro.1", "macro", "m"), {"macro.1": Macro("named")})
    assert not graphview.is_idle(V("macro.1", "macro", "m"),
                                 {"macro.1": Macro("", [Sub(base="view.bright")])})
    assert not graphview.is_idle(V("macro.1", "macro", "m", wires=1), {})
    assert graphview.is_idle(V("lfo.2", "lfo", "LFO 2"))
    assert graphview.is_idle(V("group:cloud", "group", "cloud"))
    knob = graphview.VPort("param:lfo.2.rate", "rate", "in", param="lfo.2.rate")
    assert not graphview.is_idle(V("lfo.2", "lfo", "LFO 2", ports=[knob]), named={"lfo.2.rate"})
    assert graphview.is_idle(V("device:pad", "device", "pad", grey=True))
    assert not graphview.is_idle(V("device:pad", "device", "pad"))
    assert not graphview.is_idle(V("device:pad", "device", "pad", grey=True, placeholder=True))
    for kind in ("modifier", "analyzer", "render", "output", "source", "template"):
        assert not graphview.is_idle(V("x", kind, "x"))
    off = V("device:bridge", "device", "bridge", grey=True, status="bridge · off")
    lost = V("device:pad", "device", "pad", grey=True, status="gamepad · not connected")
    assert graphview.idle_words([off, lost]) == "1 off device · 1 lost device"


def _flowed(links, bands=None):
    """`graphview.flow` over hand-made nodes named by `links`' ends, each
    in the modulation (or its area in `bands`), every node 60 tall."""
    names = list(dict.fromkeys(k for ab in links for k in ab))
    nodes = [graphview.VNode(k, "lfo", k) for k in names]
    for n in nodes:
        n.area = (bands or {}).get(n.id, graphview.MODULATION)
    return graphview.flow(nodes, dict.fromkeys(links, 1.0), lambda n: 60.0)


def test_a_cable_past_a_column_is_given_room_there():
    """a → b → c and a → c: the cable a → c passes b's column, and is
    given a lane there — b sits off the straight line from a's pins to
    c's, so the cable is not drawn behind it."""
    cols, tops = _flowed([("a", "b"), ("b", "c"), ("a", "c")])
    assert (cols["a"], cols["b"], cols["c"]) == (0, 1, 2)
    pin = graphview.PIN_DY
    mid = (tops["a"] + tops["c"]) / 2 + pin           # the cable, half way: b's column
    assert not tops["b"] - graphview.LANE_H / 2 < mid < tops["b"] + 60.0 + graphview.LANE_H / 2


def test_the_flow_uncrosses_two_cables():
    """Two makers fed into two takers crosswise in view order: the order
    down the second column follows the first, so the cables do not cross;
    a node fed by nothing of its band sits just left of what it feeds."""
    cols, tops = _flowed([("a1", "b2"), ("a2", "b1"), ("b1", "c"), ("b2", "c"), ("z", "c")])
    assert (tops["a1"] < tops["a2"]) == (tops["b2"] < tops["b1"])
    assert cols["z"] == cols["c"] - 1


# ---------------------------------------------------------------- framing an area


# ---------------------------------------------------------------- the titles


# ---------------------------------------------------------------- plan 37 P3

def area_column(area):
    """An area's place left to right on the canvas (`AREAS`; *other* in the
    audio's column, `SHARES`)."""
    return graphview.AREAS.index(graphview.SHARES.get(area, area))


def backward_across_areas(view):
    """The cables whose two ends sit in different areas, the maker's area
    not left of the taker's — less the loops by design (`graphview.returns`:
    what is kept for the next frame, into a look-back's or a delay's
    `image`; a picture the scene made, taken back into the faces, the
    pattern, the backdrop or a switch — `echo-faces`' look-back into
    `shape.faces`)."""
    by_design = graphview.returns(view, graphview.layout(view, collapsed=lambda nid: True))
    out = []
    for c in view.cables:
        a = view.node(graphview.node_of(view, c.src_port))
        b = view.node(graphview.node_of(view, c.dst_port))
        if a is None or b is None or a.area == b.area or c.id in by_design:
            continue
        if area_column(a.area) >= area_column(b.area):
            out.append(c.id)
    return out


def test_a_node_is_laid_where_its_consumers_are(rig):
    """Plan 37 C3: an effect whose consumers sit left of the effects is laid
    in the leftmost of their areas that is not left of what feeds it — an
    effect fed by nothing into the faces in SCENE; one kept into a delay (a
    loop by design: the cable is not counted as a consumer) stays with the
    effects. (Plan 90 H2: the look-back's area, where acid-scene's acid.2
    was laid, is retired with it.)"""
    from hyperspace.params import declare_delays
    spec = G.read_graph({
        "frame": "wired",
        "nodes": [{"kind": "effect", "file": "acid", "instance": 2},
                  {"kind": "effect", "file": "kaleido", "instance": 2}, {"kind": "delay"}],
        "wires": [{"from": "shape", "to": "scene.geometry"},
                  {"from": "acid.2", "to": "shape.faces"},              # fed by nothing
                  {"from": "scene", "to": "kaleido.2.image"},
                  {"from": "kaleido.2", "to": "delay.image"},           # kept: a loop
                  {"from": "delay", "to": "output.2.image"},
                  {"from": "kaleido.2", "to": "output.all.image"}]})
    declare_delays(rig.reg, ["delay"])
    g = G.build_graph(views(Switches(), Switches()), spec.wiring(),
                      effects=(*REAL, "acid.2", "kaleido.2"))
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    area = {n.id: n.area for n in view.nodes}
    assert area["render:acid.2"] == graphview.SCENE_AREA
    assert area["render:kaleido.2"] == graphview.EFFECTS_AREA
    assert not spec.notes and backward_across_areas(view) == []


def test_backdrop_is_letterboxed_and_fixed_to_the_page():
    """Output 1 behind the canvas (2026-10-26): fitted whole and centred in
    the page's canvas rect, whatever the canvas's pan or zoom."""
    a, b = ui_graph.backdrop_rect((10.0, 20.0), (400.0, 400.0), (1920, 1080))
    assert a == (10.0, 20.0 + (400 - 225) / 2) and b == (410.0, 20.0 + (400 + 225) / 2)
    a, b = ui_graph.backdrop_rect((0.0, 0.0), (400.0, 100.0), (100, 100))
    assert a == (150.0, 0.0) and b == (250.0, 100.0)


def test_preview_is_copied_only_on_a_frame_after_the_page_asked():
    """`outputs.Preview`: wanted → taken once by the render loop; the page
    that stops drawing it costs no copy."""
    from hyperspace.outputs import Preview
    pv = Preview()
    assert not pv.take()
    pv.want()
    assert pv.take() and not pv.take()
    pv.publish("tex", 0.0)
    assert pv.tex == "tex" and pv.status == "sending"
    pv.fail("lost")
    assert pv.tex is None


def test_two_fingers_pan_and_cmd_keeps_the_zoom():
    """2026-10-26: a scroll over the canvas pans it (canvas units: the
    zoom's pixels), ⌘ with it is the editor's zoom and pans nothing."""
    st = {"pan": (0.0, 0.0)}
    assert ui_graph.scroll_pan(st, 2.0, -1.0, 1.0, cmd=False)
    assert st["pan"] == (-ui_graph.PAN_PX, 2 * ui_graph.PAN_PX)
    assert ui_graph.scroll_pan(st, 1.0, 0.0, 2.0, cmd=False)
    assert st["pan"] == (-ui_graph.PAN_PX, 4 * ui_graph.PAN_PX)
    assert not ui_graph.scroll_pan(st, 3.0, 3.0, 1.0, cmd=True)
    assert not ui_graph.scroll_pan(st, 0.0, 0.0, 1.0, cmd=False)
    assert st["pan"] == (-ui_graph.PAN_PX, 4 * ui_graph.PAN_PX)


def test_a_pinch_zooms_by_just_what_the_fingers_spread(monkeypatch):
    """2026-10-26: GLFW drops the trackpad's pinch; `pinch` sums the
    magnify events once, a stale sum is dropped, and the editor's smooth
    zoom (1.1 a wheel unit) grows the picture by the magnification."""
    import math

    from hyperspace import pinch
    now = [100.0]
    monkeypatch.setattr(pinch.time, "monotonic", lambda: now[0])
    pinch._add(0.05)
    pinch._add(0.05)
    assert pinch.take() == pytest.approx(0.1) and pinch.take() == 0.0
    pinch._add(0.2)
    now[0] += 1.0                                       # nothing took it in time
    assert pinch.take() == 0.0
    w = ui_graph.pinch_wheel(0.1)
    assert 1.1 ** w == pytest.approx(1.1) and ui_graph.pinch_wheel(0.0) == 0.0
    assert ui_graph.pinch_wheel(-0.1) < 0 and math.isfinite(ui_graph.pinch_wheel(-5.0))


def test_a_pinch_over_the_canvas_is_the_editors_wheel_and_pans_nothing(monkeypatch):
    from hyperspace import pinch
    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(400, 400)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.add_mouse_pos_event(50, 50)
        imgui.new_frame()
        monkeypatch.setattr(pinch, "take", lambda: 0.1)
        st = {"pan": (0.0, 0.0)}
        ui_graph._scroll(st, (0, 0), (400, 400))
        assert io.mouse_wheel == pytest.approx(ui_graph.pinch_wheel(0.1))
        assert st["pan"] == (0.0, 0.0)
        imgui.end_frame()
    finally:
        imgui.destroy_context(ctx)


def _press(rig, key, focus=True):
    """`key` pressed and let go on GRAPH, the canvas focused (`focus`: as a
    click on it leaves it), then a frame for the editor's delete query."""
    if focus:
        page = next(w for w in imgui.get_current_context().windows if "##page" in w.name)
        imgui.internal.focus_window(page)
    io = imgui.get_io()
    io.add_key_event(key, True)
    frame(rig.panel, "graph")
    io.add_key_event(key, False)
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")


# ---------------------------------------------------------------- the selection, published


# ---------------------------------------------------------------- a cable that runs back (2026-11-19)

def test_a_sling_goes_round_the_short_way_and_clears_every_node():
    """A cable from a node back to one left of it: under (or over) every
    node across its run, whichever way is shorter, `BACK_CLEAR` clear —
    its curve, as the widget draws it from the sling pins, never inside a
    node it does not end at."""
    src, dst = (700.0, 100.0, 937.0, 160.0), (0.0, 100.0, 237.0, 160.0)
    tall_below = (350.0, 200.0, 587.0, 600.0)          # in the way below: go over
    side, s = graphview.sling(src, dst, [src, dst, tall_below])
    assert side == graphview.UP
    curve = graphview.sling_curve((src[2] - 12, src[1]), (dst[0] + 12, dst[1]), side, s, 64)
    for x, y in curve:
        assert not (tall_below[0] < x < tall_below[2] and tall_below[1] < y < tall_below[3])
    assert min(y for _, y in curve) <= 100.0 - graphview.BACK_CLEAR + 1.0
    above = (350.0, -400.0, 587.0, 60.0)              # in the way above: go under
    side, s = graphview.sling(src, dst, [src, dst, above])
    assert side == graphview.DOWN and s >= graphview.BACK_MIN
    curve = graphview.sling_curve((src[2] - 12, src[3]), (dst[0] + 12, dst[3]), side, s, 64)
    assert max(y for _, y in curve) >= 160.0 + graphview.BACK_CLEAR - 1.0
    assert not any(n[0] < x < n[2] and n[1] < y < n[3] for x, y in curve for n in (above,))


def test_only_a_cable_whose_end_is_left_of_its_start_runs_back():
    assert graphview.runs_back((500.0, 0.0), (100.0, 0.0))
    assert graphview.runs_back((500.0, 0.0), (500.0, 300.0))          # straight below
    assert not graphview.runs_back((500.0, 0.0), (600.0, 300.0))


def test_turbo_tidys_flames_rise_while_hovered_and_die_down_after():
    """Hovered, the chip throws embers that rise and cool; a click throws
    a burst; off it, no new ones are born and the last go out."""
    from imgui_bundle import imgui
    f = ui_graph.Flames()
    lo, hi = imgui.ImVec2(100, 100), imgui.ImVec2(190, 122)
    for _ in range(30):
        f.step(lo, hi, True, 1 / 30)
    assert f.embers and f.heat == 1.0
    assert all(e[1] < hi.y for e in f.embers)                  # risen off its top
    n = len(f.embers)
    f.burst = ui_graph.FLAME_BURST
    f.step(lo, hi, True, 1 / 30)
    assert len(f.embers) >= n
    for _ in range(60):
        f.step(lo, hi, False, 1 / 30)
    assert f.embers == [] and f.heat == 0.0
    assert ui_graph.flame_rgb(0.0)[1] > ui_graph.flame_rgb(0.8)[1]  # white-hot, then red


def test_a_drop_onto_a_cable_finds_a_sling_where_it_is_drawn():
    """A cable drawn as a sling is a drop target along the sling, not along
    the S the widget would have drawn (review of #463: a library patch
    dragged onto a sling missed it)."""
    c = graphview.VCable("w", "rout:a", "rin:b/image", graphview.IMAGE, kind="render")
    view = graphview.View(nodes=[graphview.VNode("render:a", "render", "a"),
                                 graphview.VNode("render:b", "render", "b")],
                          cables=[c], pins={"rout:a": ("render:a", None),
                                            "rin:b/image": ("render:b", None)})
    pins = {"rout:a": (937.0, 117.0), "rin:b/image": (0.0, 117.0)}
    sling = graphview.sling_curve((925.0, 160.0), (12.0, 160.0), graphview.DOWN, 60.0)
    low = max(sling, key=lambda p: p[1])
    s_mid = graphview.bezier(pins["rout:a"], pins["rin:b/image"])[8]
    assert graphview.cable_near(view, pins, low, kinds=("render",), curves={"w": sling}) is c
    assert graphview.cable_near(view, pins, s_mid, kinds=("render",), curves={"w": sling}) is None
    assert graphview.cable_near(view, pins, s_mid, kinds=("render",)) is c   # (no sling: the S)
