"""An effect is one GLSL file: its header and `@param` lines parse into a
spec, its params are declared as ordinary registry params, its ports say what
they carry, a poll picks up added, edited and deleted files, and the shared
field library agrees with its numpy oracles on the GPU."""

from __future__ import annotations

import math
import os
import shutil
import time
from types import SimpleNamespace

import numpy as np
import pytest

from hyperspace import fx
from hyperspace import graph as G
from hyperspace.fx import (
    BLENDS,
    FS_HEAD,
    FX_DIR,
    FxState,
    SpecError,
    declare,
    parse,
    ports_of,
)
from hyperspace.glsl import QUAD_VS, common
from hyperspace.params import Registry

EFFECT = """// @label Test
// @order 12
// @blend add
// @speed 0.5
// @tip first line
// @tip second line
uniform float u_amount;  // @param 0 2 0.5 "Amount" how much
uniform float u_scale;   // @param 0.5 16 3 log "Scale" cells
uniform float u_turn;    // @param -3.14 3.14 0 wrap "Turn"
uniform int u_count;     // @param 1 8 9 "Count" clamped default
vec4 effect(vec2 uv) { return src(uv) * u_amount; }
"""

LW, LH = 48, 32
TAU = 2.0 * math.pi


def write(d, name, text):
    (d / f"{name}.glsl").write_text(text)
    # the folder is watched by mtime; make each write a distinct one
    t = time.time() + len(list(d.iterdir()))
    os.utime(d / f"{name}.glsl", (t, t))


@pytest.fixture()
def fxdir(tmp_path):
    d = tmp_path / "fx"
    d.mkdir()
    shutil.copy(FX_DIR / "_lib.glsl", d / "_lib.glsl")
    return d


def wired(*pairs, nodes=("rings", "displace")):
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in nodes],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *({"from": a, "to": b} for a, b in pairs)]}


def _spec(section):
    return G.read_graph(section, effects=set(FxState().specs))


def _built(section):
    from hyperspace.outputs import Switches, View
    from hyperspace.view import ViewState

    st = FxState()
    views = [View(i, ViewState(), Switches()) for i in (1, 2)]
    return G.build_graph(views, G.read_graph(section, effects=set(st.specs)).wiring(),
                         effects=tuple(sorted(st.specs)),
                         generators=tuple(sorted(G.generators_of(st))))


def effect_field(name):
    return G.effect_ports(name)[0] == G.FIELD


# ---------------------------------------------------------------- the file format

def test_parse_reads_the_header_and_params():
    s = parse("test", EFFECT)
    assert (s.label, s.order, s.blend, s.speed) == ("Test", 12, BLENDS.index("add"), 0.5)
    assert s.tip == "first line second line"
    by = {p.key: p for p in s.params}
    assert list(by) == ["amount", "scale", "turn", "count"]
    assert (by["amount"].lo, by["amount"].hi, by["amount"].default) == (0.0, 2.0, 0.5)
    assert by["amount"].label == "Amount" and by["amount"].tip == "how much"
    assert by["scale"].log and not by["scale"].wrap
    assert by["turn"].wrap and by["turn"].tip == ""
    assert by["count"].integer and by["count"].default == 8    # held in range


@pytest.mark.parametrize("bad, why", [
    (EFFECT.replace("vec4 effect(", "vec4 fx("), "no 'vec4 effect"),
    (EFFECT.replace("u_amount", "u_mix"), "taken"),
    (EFFECT.replace("0 2 0.5", "2 0 0.5"), "lo < hi"),
    (EFFECT.replace("0.5 16 3 log", "0 16 3 log"), "lo must be > 0"),
    (EFFECT.replace('"Amount"', "Amount"), "@param wants"),
    (EFFECT + "// @param 0 1 0 \"Loose\"\n", "needs 'uniform"),
    (EFFECT.replace("@order 12", "@order soon"), "bad @order"),
    (EFFECT.replace("@blend add", "@blend dodge"), "bad @blend"),
])
def test_parse_refuses_a_bad_header_or_name_in_words(bad, why):
    with pytest.raises(SpecError, match=why):
        parse("test", bad)
    with pytest.raises(SpecError):
        parse("Trip-Warp", EFFECT)


def test_every_factory_effect_parses():
    st = FxState()
    assert st.errors == {}
    assert len(st.specs) >= 10
    for name, spec in st.specs.items():
        assert spec.params, f"{name} has nothing to automate"
        assert all(p.tip for p in spec.params), f"{name}: a fader without a tooltip"
        assert spec.tip


def test_the_choice_form_is_parsed_and_refused_when_bad():
    body = "vec4 effect(vec2 uv) { return src(uv); }\n"
    ok = parse("e", 'uniform int u_way; // @param choice [a|b c|d] 2 "Way" which way\n' + body)
    (p,) = ok.params
    assert (p.choices, p.default, p.lo, p.hi, p.label, p.tip) == (
        ("a", "b c", "d"), 2.0, 0.0, 2.0, "Way", "which way")
    for bad, why in [
        ('uniform float u_way; // @param choice [a|b] 0 "Way"\n', "int"),
        ('uniform int u_way; // @param choice [a] 0 "Way"\n', "two or more"),
        ('uniform int u_way; // @param choice [a|a] 0 "Way"\n', "two or more"),
        ('uniform int u_way; // @param choice a|b 0 "Way"\n', "choice wants"),
        ('uniform int u_on; // @param choice [a|b] 0 "On"\n', "taken"),
    ]:
        with pytest.raises(SpecError, match=why):
            parse("e", bad + body)
    # the signature carries the names: a renamed choice re-declares
    other = parse("e", 'uniform int u_way; // @param choice [a|x|d] 2 "Way" which way\n' + body)
    assert other.signature() != ok.signature()


def test_an_amount_flag_wants_a_float_from_zero():
    good = 'uniform float u_a; // @param 0 2 0.5 amount "A" t\nvec4 effect(vec2 uv) { return vec4(0); }'
    assert fx.parse("t", good).params[0].amount
    for bad in (good.replace("0 2 0.5 amount", "0.1 2 0.5 amount"),
                good.replace("0 2 0.5 amount", "0.5 2 1 log amount"),
                good.replace("amount", "wrap amount"),
                good.replace("uniform float", "uniform int")):
        with pytest.raises(fx.SpecError, match="amount"):
            fx.parse("t", bad)
    # the flag is part of the spec's signature: a file edited to add it re-declares
    a, b = fx.parse("t", good), fx.parse("t", good.replace(" amount", ""))
    assert a.signature() != b.signature()


def test_a_knob_flag_declares_the_param_as_a_knob_and_is_part_of_the_signature(fxdir):
    from hyperspace.params import Widget

    src = ('uniform float u_a; // @param 0 6.2832 0 wrap knob "A" t\n'
           'uniform float u_b; // @param 0 2 1 bipolar knob "B" t\n'
           'uniform float u_c; // @param 0 2 1 "C" t\n'
           'uniform float u_d; // @param 0 2 1 amount knob "D" t\n'
           'vec4 effect(vec2 uv) { return vec4(0); }')
    spec = fx.parse("t", src)
    by = {p.key: p for p in spec.params}
    assert [by[k].knob for k in "abcd"] == [True, True, False, True]
    assert by["a"].wrap and by["b"].polarity == "bipolar"
    write(fxdir, "t", src)
    st = FxState(fxdir)
    st.set_instances({})
    reg = Registry()
    declare(reg, st)
    assert [reg[f"t.1.{k}"].widget for k in "abcd"] == [Widget.KNOB, Widget.KNOB, Widget.SLIDER,
                                                        Widget.KNOB]
    assert fx.parse("t", src.replace(" knob", "")).signature() != spec.signature()


def test_the_file_declares_its_hook_and_a_wrong_hook_is_refused():
    assert FxState().specs["mandel.1"].hook == "mandel"
    with pytest.raises(SpecError, match="@hook"):
        parse("x", "// @hook nothing\nvec4 effect(vec2 uv) { return vec4(0.0); }")


# ---------------------------------------------------------------- ports

def test_each_file_says_what_its_ports_carry():
    # (`tests/render/test_field_wires.py` holds the port of each knob that takes a field;
    # here, the picture and field ports)
    def own(file):
        makes, takes = ports_of(file)
        return makes, {k: v for k, v in takes.items() if k in fx.PORT_NAMES}
    assert own("rings") == ("field", {"aux": "image", "field": "field"})   # no input; a point
    assert own("tofield") == ("field", {"image": "image", "aux": "image"})
    assert own("displace") == ("image", {"image": "image", "aux": "image", "field": "field"})
    assert own("wave") == ("image", {"image": "image", "aux": "image"})
    assert ports_of("wave")[1]["amount"] == "field" and "along" not in ports_of("wave")[1]
    assert ports_of("no_such_file") == ("image", {"image": "image", "aux": "image"})


def test_a_bad_directive_is_refused_in_words():
    body = "vec4 effect(vec2 uv) { return vec4(0.0); }\n"
    with pytest.raises(SpecError, match="@makes 'colour': image or field"):
        parse("x", "// @makes colour\n" + body)
    with pytest.raises(SpecError, match="@takes 'aux field'"):
        parse("x", "// @takes aux field\n" + body)      # the aux stays a picture
    with pytest.raises(SpecError, match="@takes 'image mask'"):
        parse("x", "// @takes image mask\n" + body)


def test_a_field_crossing_a_saved_patch_edge_is_saved_a_field():
    """Save-as-patch types each wire crossing the group's edge (`patches.
    wire_type`) by the lookup the wire checks use: a field into Displace's
    `field`, into a Displace slot's, and out of a field maker are fields, not
    pictures."""
    from hyperspace import patches

    def into(dst):
        return patches.wire_type(G.Wire("rings.1", dst), patches.INTO)

    assert into("displace.1.field") == G.FIELD
    assert into("displace.1.slot.2.field") == G.FIELD
    assert into("displace.1.image") == G.IMAGE
    assert into("displace.1.slot.2.image") == G.IMAGE
    assert patches.wire_type(G.Wire("rings.1", "displace.1.field"), patches.OUT) == G.FIELD
    assert patches.wire_type(G.Wire("displace.1", "output.1.image"), patches.OUT) == G.IMAGE


def test_one_rule_for_running_with_no_input():
    """`graph.runs_unfed` is the one rule: the field generators (no input
    port) and the Mandelbrot's Python half (GENERATOR) run fed
    by nothing; every other effect does not. The builder builds exactly what
    it says (`_Build._effect`), `unfed` leaves exactly those out, so GRAPH and
    the FX pane say "fed by nothing" of exactly what the builder leaves
    dormant — a picture effect as a field op."""
    from hyperspace import graphview, ui_fx

    assert G.runs_unfed("rings") and G.runs_unfed("point.2") and G.runs_unfed("mandel")
    assert G.runs_unfed("mandel.1.slot.2")             # (a generator's slot)
    assert not G.runs_unfed("wave") and not G.runs_unfed("waveform")
    assert not G.runs_unfed("testcard")              # draws over its picture: needs one
    assert G.generators_of(FxState()) >= {"mandel.1", "rings.1", "point.1"}
    # each wired onward with nothing in: what the builder does, the views say
    for name, runs in (("mandel", True), ("wave", False), ("acid", False),
                       ("waveform", False), ("rings", True)):
        port = "displace.1.field" if effect_field(name) else "output.1.image"
        file, name = name, f"{name}.1"
        section = wired((name, port), ("scene", "displace.1.image"),
                        ("displace.1", "output.2.image"), nodes=(file, "displace"))
        g, spec = _built(section), _spec(section)
        assert (name in g.dormant) is not runs, (name, g.dormant)
        assert (name in G.unfed(spec)) is not runs and (name in G.hungry(spec)) is not runs
        assert (name in graphview.unreached(spec)) is not runs
        grouped = dict(ui_fx.groups(spec))
        assert (name in grouped.get(ui_fx.UNFED, ())) is not runs, grouped
        if not runs:
            assert g.dormant[name] == f"{name} is fed by nothing here: wire its input"
            assert not [t for t, ns in grouped.items() if name in ns and t != ui_fx.UNFED]
    # wired to nothing at all, it reaches nothing, fed or not
    alone = _spec(wired(nodes=("wave",)))
    assert "wave.1" in G.unfed(alone) and not G.hungry(alone)
    assert dict(ui_fx.groups(alone)) == {ui_fx.UNREACHED: ["wave.1"]}


def test_a_field_makers_slot_is_never_built():
    """A slot is a picture effect's — a
    field maker's slot has no field node — so with nothing in it is left
    dormant, never built as a picture `Slot`; it
    has no input to wire, so it is not "fed by nothing — wire its input"
    (`hungry`). A picture generator's slot (the Mandelbrot's, Colour's) runs fed by nothing."""
    from hyperspace import graphview

    assert not G.runs_unfed("rings.1.slot.2") and not G.runs_unfed("point.1.slot.2")
    assert G.runs_unfed("rings") and G.runs_unfed("mandel.1.slot.2") and G.runs_unfed("colour.1.slot.2")

    def two(file):
        return {"frame": "wired", "nodes": [{"kind": "effect", "file": file, "slots": 2}],
                "wires": [{"from": "shape.1", "to": "scene.geometry"},
                          {"from": f"{file}.1", "to": "output.1.image"},
                          {"from": f"{file}.1.slot.2", "to": "output.2.image"}]}
    g = _built(two("colour"))
    assert "colour.1.slot.2" in g.nodes and "colour.1.slot.2" not in g.dormant
    sec = two("rings")
    g, spec = _built(sec), _spec(sec)
    assert "rings.1.slot.2" not in g.nodes and "rings.1.slot.2" in g.dormant
    assert "rings.1.slot.2" in G.unfed(spec) and "rings.1.slot.2" not in G.hungry(spec)
    # (a slot is drawn on its effect's node: Rings is lit by slot 1)
    assert "rings.1" not in graphview.unreached(spec)


# ---------------------------------------------------------------- the registry

def test_the_effect_params_are_declared_as_ordinary_params():
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.params import build_registry
    from hyperspace.view import ViewState

    st = FxState()
    r = Registry()
    declare(r, st)
    for pid in ("warp.1.on", "warp.1.mix",
                "warp.1.speed", "warp.1.blend", "warp.1.amount", "kaleido.1.segments"):
        assert pid in r, pid
    for pid in ("fx.select", "warp.1.order", "warp.1.target", "fx.on", "fx.mix"):  # retired
        assert pid not in r, pid
    assert all(p.group == "fx" for p in r)
    assert r["kaleido.1.segments"].integer
    assert r["warp.1.scale"].log
    # a fader writes the state the chain reads, and back (an amount is on
    # the zero-safe log taper, so `set_value` lands the nearest detent,
    # 3.5 % apart)
    r["warp.1.amount"].set_value(1.25)
    assert st.values["warp.1"]["amount"] == pytest.approx(1.25, rel=0.04)
    assert r["warp.1.amount"].taper is fx.amount_taper(2.0)
    st.values["warp.1"]["on"] = True
    assert r["warp.1.on"].value is True
    # the whole registry build declares the group too
    audio = SimpleNamespace(chain=SimpleNamespace())
    chain = Analyzer(Analyser())
    audio.chain = chain
    st = FxState()
    r = build_registry(ViewState(), Control(chain), audio, fx=st)
    assert "acid.1.bend" in r and st.on_specs is not None


def test_a_lane_rides_an_effect_param():
    st = FxState()
    r = Registry()
    declare(r, st)
    p = r["warp.1.amount"]
    p.set_value(0.5)                # a detent of the log taper (2 · 2^−2)
    p.modulate(0.1)                 # a tenth of the throw: one of its ten octaves
    r.apply()
    assert st.values["warp.1"]["amount"] == pytest.approx(1.0)
    assert p.base == pytest.approx(0.5)
    r.apply()                        # nobody held it this frame: base comes back
    assert st.values["warp.1"]["amount"] == pytest.approx(0.5)


def test_face_map_is_one_switch_for_every_effect():
    """`shape.1.face_map`: how a picture wired into the faces sits on them —
    one enum for all of them (the mapping is a move, modulatable),
    persisted and watched by undo. No per-effect target goes with
    it: an effect is on the faces where a wire puts it."""
    from hyperspace import undo
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.fx import FACE_MAPS, PER_FACE, SCREEN
    from hyperspace.params import Kind, build_registry
    from hyperspace.view import ViewState, shape_of
    assert FACE_MAPS == ["per face", "screen"] and (PER_FACE, SCREEN) == (0, 1)
    st = FxState()
    chain = Analyzer(Analyser())
    v = ViewState()
    r = build_registry(v, Control(chain), SimpleNamespace(chain=chain), fx=st)
    m = r["shape.1.face_map"]
    assert m.kind is Kind.ENUM and m.names == FACE_MAPS and m.value == PER_FACE
    assert m.persist and m.modulatable and m.group == "view" and undo.watched(m)
    assert not [p.id for p in r if p.id.endswith(".target")]
    r["shape.1.face_map"].set(SCREEN)
    assert shape_of(v).face_map == SCREEN


# ---------------------------------------------------------------- live files

def test_a_poll_picks_up_new_edited_and_deleted_files(fxdir):
    st = FxState(fxdir)
    r = Registry()
    declare(r, st)
    st.on_specs = lambda names: declare(r, st, names)
    assert st.specs == {}
    # a file added while running is declared on poll
    write(fxdir, "test", EFFECT)
    st.poll()
    assert "test.1.amount" in r
    # an edit re-declares its params and keeps the values set
    r["test.1.amount"].set_value(1.5)
    r["test.1.on"].set(True)
    assert st.poll() == set()        # nothing moved
    write(fxdir, "test", EFFECT.replace(
        "vec4 effect", 'uniform float u_extra; // @param 0 1 0.25 "Extra" new\nvec4 effect'))
    assert st.poll() == {"test.1"}
    assert r["test.1.extra"].value == pytest.approx(0.25)
    assert r["test.1.amount"].value == pytest.approx(1.5)     # kept across the edit
    assert r["test.1.on"].value is True
    # dropping the uniform drops its id
    write(fxdir, "test", EFFECT.replace("* u_amount", "* u_amount * 0.5"))
    assert st.poll() == {"test.1"}
    assert "test.1.extra" not in r
    # a body-only edit changes no params: nothing re-declared, new source kept
    write(fxdir, "test", EFFECT.replace("* u_amount", "* u_amount * 0.25"))
    assert st.poll() == set()
    assert "0.25" in st.specs["test.1"].source
    # a deleted file drops its params and values
    (fxdir / "test.glsl").unlink()
    st.poll()
    assert "test.1.amount" not in r and "test" not in st.values


# ---------------------------------------------------------------- the field library on the GPU

def _run(ctx, body: str, **uniforms) -> np.ndarray:
    """`body` (a GLSL expression of `v_uv` giving a vec4) evaluated at every
    pixel through the real library, read back as float32 (H, W, 4)."""
    import moderngl

    lib = FxState().lib
    src = f"{FS_HEAD}{common()}\n{lib}\nuniform float u_a; uniform float u_b; uniform int u_k;\n" \
          f"void main() {{ vec2 uv = v_uv; f_color = {body}; }}\n"
    prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=src)
    for k, v in {"u_res": (float(LW), float(LH)), **uniforms}.items():
        if k in prog:
            prog[k].value = v
    tex = ctx.texture((LW, LH), 4, dtype="f4")
    fbo = ctx.framebuffer(color_attachments=[tex])
    fbo.use()
    ctx.disable(moderngl.BLEND)
    ctx.vertex_array(prog, []).render(moderngl.TRIANGLES, vertices=3)
    out = np.frombuffer(fbo.read(components=4, dtype="f4"), np.float32).reshape(LH, LW, 4).copy()
    for o in (fbo, tex, prog):
        o.release()
    return out


def _uv():
    x = (np.arange(LW) + 0.5) / LW
    y = (np.arange(LH) + 0.5) / LH
    return np.meshgrid(x, y)


def _centred():
    u, v = _uv()
    return (u - 0.5) * (LW / LH), v - 0.5


def _close(a, b, tol=2e-5):
    assert np.allclose(a, b, atol=tol, rtol=tol), float(np.abs(a - b).max())


def _check_point(ctx):
    got = _run(ctx, "vec4(point_at(u_a, u_b), from_point(uv, u_a, u_b))", u_a=-0.6, u_b=0.8)
    cx, cy = -0.6 * 0.5 * LW / LH, 0.8 * 0.5
    _close(got[..., 0], cx)
    _close(got[..., 1], cy)
    px, py = _centred()
    _close(got[..., 2], px - cx)
    _close(got[..., 3], py - cy)


def _check_line(ctx):
    for angle in (0.0, 0.7, math.pi / 2, 4.0):
        got = _run(ctx, "vec4(measure_line(centred(uv), u_a).x, measure_line(centred(uv), u_a).g, 0.0)",
                   u_a=angle)
        px, py = _centred()
        g = (math.cos(angle), math.sin(angle))
        _close(got[..., 0], px * g[0] + py * g[1])
        _close(got[..., 1], g[0])
        _close(got[..., 2], g[1])


def _check_rings(ctx):
    got = _run(ctx, "vec4(measure_rings(from_point(uv, u_a, u_b)).x, "
                    "measure_rings(from_point(uv, u_a, u_b)).g, 0.0)", u_a=0.3, u_b=-0.2)
    px, py = _centred()
    qx, qy = px - 0.3 * 0.5 * LW / LH, py + 0.2 * 0.5
    r = np.hypot(qx, qy)
    _close(got[..., 0], r)
    _close(got[..., 1], qx / r, 1e-4)
    _close(got[..., 2], qy / r, 1e-4)
    assert np.allclose(np.hypot(got[..., 1], got[..., 2]), 1.0, atol=1e-4)


def _check_spokes(ctx):
    got = _run(ctx, "vec4(measure_spokes(centred(uv)).x, measure_spokes(centred(uv)).g, 0.0)")
    px, py = _centred()
    _close(got[..., 0], np.arctan2(py, px) / TAU, 1e-4)
    assert got[..., 0].min() >= -0.5 and got[..., 0].max() <= 0.5
    r = np.hypot(px, py)
    _close(got[..., 1], -py / r, 1e-4)
    _close(got[..., 2], px / r, 1e-4)


def _check_the_centre_has_no_direction(ctx):
    got = _run(ctx, "vec4(measure_rings(vec2(0.0)).g, measure_spokes(vec2(0.0)).g)")
    assert np.all(got == 0.0)


def _check_cells(ctx):
    """The cell `id` is the pixel's column − 24 and row − 16, so every rule
    meets negative and positive cells."""
    for rule in range(5):
        got = _run(ctx, "vec4(measure_cells(floor(uv * u_res) - vec2(24.0, 16.0), u_k, u_a))",
                   u_k=rule, u_a=0.5)[..., 0]
        ix = np.arange(LW)[None, :] - 24.0
        iy = np.arange(LH)[:, None] - 16.0
        ix, iy = np.broadcast_to(ix, (LH, LW)), np.broadcast_to(iy, (LH, LW))
        want = {0: iy * 0.5, 1: ix * 0.5, 2: (ix + iy) * 0.5,
                3: np.maximum(np.abs(ix), np.abs(iy)) * 0.5}.get(rule)
        if want is None:      # random: a hash, the same in every cell of one id; in 0 … 32
            assert got.min() >= 0.0 and got.max() <= 32.0 and len(np.unique(got)) > LW
            again = _run(ctx, "vec4(measure_cells(floor(uv * u_res) - vec2(24.0, 16.0), u_k, u_a))",
                         u_k=rule, u_a=0.0)[..., 0]
            assert np.all(again == 0.0)        # Spread 0: every cell in step
            continue
        _close(got, want)


def _check_read_signed(ctx):
    got = _run(ctx, "vec4(read_signed(uv.x, 1.0), read_signed(0.0, 0.0), read_signed(vec2(uv.x, 0.25), 0.5))")
    u, _ = _uv()
    _close(got[..., 0], (u - 0.5) * 2.0)
    assert np.all(got[..., 1] == 0.0)
    _close(got[..., 2], (u - 0.25) * 2.0)
    _close(got[..., 3], 0.0)


def _check_quantise(ctx):
    """The oracle reads x back from the GPU and rounds in float32: a pixel whose
    x · steps + ½ lands on a whole number is decided by the last bit."""
    for steps in (0, 1, 3, 8):
        out = _run(ctx, "vec4(quantise(uv.x * 2.0 - 1.0, u_k), uv.x * 2.0 - 1.0, 0.0, 0.0)", u_k=steps)
        got, x = out[..., 0], out[..., 1]
        s = np.float32(steps)
        want = x if steps == 0 else np.floor(x * s + np.float32(0.5)) / s
        _close(got, want)
        if steps:
            assert len(np.unique(got)) <= 2 * steps + 1


def _check_soft_key(ctx):
    got = _run(ctx, "vec4(threshold_soft(uv.x, u_a, u_b), threshold_soft(uv.x, u_a, 0.0), 0.0, 0.0)",
               u_a=0.5, u_b=0.1)
    u, _ = _uv()
    _close(got[..., 0], np.clip((u - 0.5 + 0.1) / 0.2, 0.0, 1.0), 1e-4)
    assert set(np.unique(got[..., 1])) <= {0.0, 1.0}            # soft 0: a hard step
    assert np.all(got[..., 1][u > 0.5 + 1e-3] == 1.0) and np.all(got[..., 1][u < 0.5 - 1e-3] == 0.0)


def _check_remap_and_combine(ctx):
    got = _run(ctx, "vec4(remap(uv.x, 0.0, 1.0, -2.0, 2.0), combine(uv.x, uv.y, u_k), "
                    "combine(uv.x, uv.y, 0), combine(uv.x, uv.y, 3))", u_k=1)
    u, v = _uv()
    _close(got[..., 0], u * 4.0 - 2.0)
    _close(got[..., 1], u * v)
    _close(got[..., 2], u + v)
    _close(got[..., 3], np.maximum(u, v))
    mn = _run(ctx, "vec4(combine(uv.x, uv.y, 2))")[..., 0]
    _close(mn, np.minimum(u, v))


@pytest.mark.slow
@pytest.mark.parametrize("check", [
    _check_point, _check_line, _check_rings, _check_spokes,
    _check_the_centre_has_no_direction, _check_cells, _check_read_signed,
    _check_quantise, _check_soft_key, _check_remap_and_combine,
], ids=lambda f: f.__name__.removeprefix("_check_"))
def test_each_field_library_function_matches_its_numpy_oracle(ctx, check):
    check(ctx)


def test_a_spec_parsed_before_the_knob_flag_existed_still_declares_as_sliders(fxdir):
    """A spec held across a reload of the module keeps its old `ParamSpec`s, which have no
    `knob`: its signature and its declaration read the flag as off."""
    import dataclasses
    st = FxState(fxdir)
    r = Registry()
    declare(r, st)
    st.on_specs = lambda names: declare(r, st, names)
    write(fxdir, "test", EFFECT)
    st.poll()
    spec = st.specs["test.1"]
    sig = spec.signature()
    spec.params = [SimpleNamespace(**{f.name: getattr(p, f.name) for f in dataclasses.fields(p)
                                      if f.name != "knob"}) for p in spec.params]
    assert spec.signature() == sig
    declare(r, st, {"test.1"})
    assert r["test.1.amount"].widget.value == "slider"
