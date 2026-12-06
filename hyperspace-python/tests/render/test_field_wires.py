"""Fields wired into a pass or a knob: the field maker's raw float32 and its
grey in a picture, Displace reading a field, a knob moved per pixel."""

from __future__ import annotations

import frame_runs
import numpy as np
import pytest
from support.faces_view import faces_view
from support.field_wire import _views
from support.graph_faces import _faces, _fbo, _px

from hyperspace import fx
from hyperspace import graph as G
from hyperspace.fx import FxChain, FxState
from hyperspace.view import SHAPE, ShapeState, shape_of

from ._12 import (
    BASIC,
    FH,
    FIELD_MAKERS,
    FW,
    ON,
    H,
    W,
    draw_knob,
    draw_rig,
    face_frame,
    field_tex,
    knob_wired,
    one_pass,
    pictures,
    render_knob,
    rig,
    shots,
    spec_of,
    wired,
)

moderngl = pytest.importorskip("moderngl")

FIELD_INTO = {"tofield": [("pattern.1", "tofield.1.slot.1.image")],
              "waveform": [("rings.1.slot.1", "waveform.1.slot.1.image")],
              "combine": [("rings.1.slot.1", "combine.1.slot.1.image"), ("line.1.slot.1", "combine.1.slot.1.field")],
              "cellaction": [("cells.1.slot.1", "waveform.1.slot.1.image"), ("waveform.1.slot.1", "cellaction.1.slot.1.image"),
                             ("cells.2.slot.1", "cellaction.1.slot.1.field")]}


@pytest.mark.slow
def test_a_depth_changed_alone_reaches_the_picture(ctx):
    """A wiring that differs only in a wire's depth draws the new depth on the
    next frame."""
    from hyperspace.outputs import OutputDraw, Switches
    from hyperspace.render import Renderer

    def section(d):
        return knob_wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"),
                          {"from": "line.1.slot.1", "to": "wave.1.amount", "depth": d})
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.fx.state.values["line.1"].update(on=True, angle=0.0)
    r.fx.state.values["wave.1"].update(on=True, amount=0.0, waves=2.0)
    vs = [OutputDraw(Switches(), (160, 120), target=_fbo(ctx, 160, 120))]

    def draw(d):
        r.wiring = spec_of(section(d)).wiring()
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0)
        return _px(vs[0].target).astype(int)
    still = draw(0.0)
    assert not np.array_equal(draw(0.1), still)
    assert np.array_equal(draw(0.0), still)


@pytest.mark.slow
def test_a_displace_slot_takes_a_field(ctx):
    """A field wired into `displace.1.slot.2.field` moves that slot's picture."""
    section = wired(("scene", "displace.1.slot.2.image"), ("rings.1.slot.1", "displace.1.slot.2.field"),
                    ("displace.1.slot.2", "output.1.image"))
    section["nodes"] = [{"kind": "effect", "file": "rings"},
                        {"kind": "effect", "file": "displace", "slots": 2}]
    a, b = shots(ctx, section, {"rings": {"on": True, "out": 1}})
    assert (np.abs(b - a).max(axis=2) > 20).mean() > 0.05


@pytest.mark.slow
def test_a_field_is_raw_signed_and_unbounded(ctx):
    got, _ = one_pass(ctx, "line", {"scale": 4.0})   # the line, across, x 4
    x = ((np.arange(W) + 0.5) / W - 0.5) * (W / H) * 4.0
    assert np.allclose(got[H // 2, :, 0], x, atol=1e-4)
    assert got[..., 0].min() < -2.0 and got[..., 0].max() > 2.0
    assert np.all(got[..., 3] == 0.0)                              # a scalar
    vec, _ = one_pass(ctx, "line", {"out": 1, "angle": 0.0})
    assert np.allclose(vec[..., 0], 1.0) and np.allclose(vec[..., 1], 0.0, atol=1e-6)
    assert np.all(vec[..., 3] == 1.0)                              # a vector


@pytest.mark.slow
def test_a_field_on_a_knob_moves_the_picture_in_all_outputs_run(ctx):
    """Line into Wave's Amount, wired on `output.all`: a depth of 0 draws what
    no field draws; a depth moves the picture."""
    plain = knob_wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"))
    values = {"line": {"angle": 0.0}, "wave": {"amount": 0.0, "waves": 2.0}}
    alone = render_knob(ctx, plain, values)

    def with_depth(d):
        return render_knob(ctx, knob_wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"),
                                           {"from": "line.1.slot.1", "to": "wave.1.amount", "depth": d}),
                           values)
    assert np.array_equal(with_depth(0.0), alone)
    assert alone[..., :3].max() > 30                       # a picture, not black
    moved = with_depth(0.1)
    assert (np.abs(moved - alone).max(axis=2) > 20).mean() > 0.005


@pytest.mark.slow
def test_a_field_reaches_displace_in_all_outputs_run(ctx):
    """Displace wired into `output.all.image` paints by `Effect._pass`: the
    field reaches it there as it does for an effect wired to `output.1`."""
    from hyperspace.render import Renderer


    section = wired(("scene", "displace.1.slot.1.image"), ("rings.1.slot.1", "displace.1.slot.1.field"),
                    ("displace.1.slot.1", "output.all.image"))
    out = []
    for amount in (0.0, 0.15):
        r = Renderer(ctx)
        r.ghost_of("hands.1").state.on = False
        r.wiring = spec_of(section).wiring()
        r.fx.state.values["rings.1"].update(on=True, out=1)
        r.fx.state.values["displace.1"].update(on=True, amount=amount)
        vs = _views(ctx, 1)
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0)
        assert ctx.error == "GL_NO_ERROR"
        assert r.stats["effects"] == ["rings.1.slot.1", "displace.1.slot.1"]
        out.append(_px(vs[0].target).astype(int))
    assert out[0][..., :3].max() > 30                       # a picture, not black
    assert (np.abs(out[1] - out[0]).max(axis=2) > 20).mean() > 0.05


@pytest.mark.slow
def test_a_field_shown_as_a_picture_is_grey_about_the_middle(ctx):
    # the same pass into RGBA8 is the grey
    got, _ = one_pass(ctx, "line", {"scale": 1.0}, dtype="f1")
    row = got[H // 2, :, 0].astype(int)
    assert np.all(np.diff(row) >= 0) and row[0] < 60 and row[-1] > 195
    assert np.all(got[..., 0] == got[..., 1]) and np.all(got[..., 3] == 255)
    # Rings from the centre: 0 there (mid-grey), growing to the corners
    _, out2 = draw_rig(ctx, rig(ctx, BASIC, ON))
    h, w = out2.shape[:2]
    centre = out2[h // 2, w // 2, :3].astype(int)
    corner = out2[2, 2, :3].astype(int)
    assert np.all(np.abs(centre - 128) <= 2)
    assert corner[0] == corner[1] == corner[2] and corner[0] > 200
    r = h / 2 / h * np.hypot(w / h, 1.0)                      # (the corner, in frame heights)
    assert abs(corner[0] - 255 * (0.5 + 0.5 * min(r, 1.0))) < 12


@pytest.mark.slow
@pytest.mark.parametrize("name,key,lo,hi", [
    ("wave", "amount", 0.02, 0.08),
    ("palette", "hue_turn", 30.0, 200.0),
    ("fade", "level", 0.2, 0.9),
])
def test_a_field_varies_a_knob_per_pixel(ctx, name, key, lo, hi):
    spec = FxState().specs[f"{name}.1"]
    assert key in fx.field_knobs(spec), fx.knob_refusal(spec, key)
    src = pictures(ctx)
    zero = field_tex(ctx, np.zeros((H, W), np.float32))
    # a field of 0: the knob as it is
    assert np.array_equal(draw_knob(ctx, name, src, knobs={key: (zero, 1.0)}, **{key: lo}),
                          draw_knob(ctx, name, src, **{key: lo}))
    # half the frame (the top rows in GL's order) pushed from lo to hi, by a depth of 2
    split = np.zeros((H, W), np.float32)
    split[H // 2:] = (hi - lo) / 2.0
    f = field_tex(ctx, split)
    got = draw_knob(ctx, name, src, knobs={key: (f, 2.0)}, **{key: lo})
    at_lo, at_hi = draw_knob(ctx, name, src, **{key: lo}), draw_knob(ctx, name, src, **{key: hi})
    # (read back in GL's row order: row 0 is the field's row 0)
    assert np.abs(got[: H // 2].astype(int) - at_lo[: H // 2]).max() <= 1
    assert np.abs(got[H // 2:].astype(int) - at_hi[H // 2:]).max() <= 1
    assert not np.array_equal(at_lo, at_hi)
    for o in (src, zero, f):
        o.release()


@pytest.mark.slow
def test_a_fields_range_is_its_largest_magnitude_not_a_samples(ctx):
    """`FxChain.field_range` reduces every texel of the field, so a field
    repeating at the sample's spacing is not read at its zero crossings alone
    (a 27-wave sine down 1080 lines)."""
    w, h = 1920, 1080
    y = (np.arange(h) + 0.5) / h
    rows = np.sin(2 * np.pi * 27 * y)           # 27 waves: a sample a wave
    f = np.zeros((h, w, 4), np.float32)
    f[..., 0] = rows[:, None]
    tex = ctx.texture((w, h), 4, f.tobytes(), dtype="f4")
    chain = FxChain(ctx, FxState())
    assert chain.field_range(tex) == pytest.approx(float(np.abs(rows).max()), abs=1e-6)
    f[..., 0] *= 0.01
    f[..., 1] = 0.5                           # a scalar's y rides along: not counted
    tex.write(f.tobytes())
    assert chain.field_range(tex) == pytest.approx(0.01 * float(np.abs(rows).max()), abs=1e-6)
    f[..., 3] = 1.0                           # a vector: its y counts
    tex.write(f.tobytes())
    assert chain.field_range(tex) == pytest.approx(0.5, abs=1e-6)
    tex.release()
    chain.release()


@pytest.mark.slow
def test_a_keyed_displace_still_reads_its_field(ctx):
    """A keyed node is built through a `KeyNode`; the field binds to the effect
    behind it, as its aux does."""
    section = {**wired(("scene", "displace.1.slot.1.image"), ("rings.1.slot.1", "displace.1.slot.1.field"),
                       ("displace.1.slot.1", "output.1.image")), "keys": ["displace.1"]}
    a, b = shots(ctx, section, {"rings": {"on": True, "out": 1}})
    assert (np.abs(b - a).max(axis=2) > 20).mean() > 0.05


@pytest.mark.slow
def test_a_knob_stays_in_its_range_or_wraps(ctx):
    src = pictures(ctx)
    big = field_tex(ctx, np.full((H, W), 50.0, np.float32))
    # Fade's level clamps to its top
    st = FxState()
    p = next(p for p in st.specs["fade.1"].params if p.key == "level")
    assert np.array_equal(draw_knob(ctx, "fade", src, knobs={"level": (big, 1.0)}, level=0.5),
                          draw_knob(ctx, "fade", src, level=p.hi))
    # Palette's Hue turn wraps (0 ... 360): +360 is where it was
    turn = next(p for p in st.specs["palette.1"].params if p.key == "hue_turn")
    assert turn.wrap
    whole = field_tex(ctx, np.full((H, W), turn.hi - turn.lo, np.float32))
    assert np.abs(draw_knob(ctx, "palette", src, knobs={"hue_turn": (whole, 1.0)}, hue_turn=40.0)
                  .astype(int) - draw_knob(ctx, "palette", src, hue_turn=40.0)).max() <= 1
    for o in (src, big, whole):
        o.release()


@pytest.mark.slow
def test_a_refused_knob_is_left_out_of_the_pass(ctx):
    """A choice handed a field (a wire the graph would refuse) draws as unwired."""
    src = pictures(ctx)
    f = field_tex(ctx, np.full((H, W), 1.0, np.float32))
    assert np.array_equal(draw_knob(ctx, "wave", src, knobs={"along": (f, 1.0)}),
                          draw_knob(ctx, "wave", src))
    for o in (src, f):
        o.release()


def _mask_section():
    section = wired(("scene", "cut.1.image"), ("rings.1.slot.1", "cut.1.mask"), ("cut.1", "output.1.image"),
                    nodes=("rings",))
    section["nodes"].append({"kind": "cut"})
    return section


@pytest.mark.parametrize("section, said", [
    (wired(("scene", "displace.1.slot.1.field"), nodes=("rings", "displace", "wave")),
     "scene makes a picture, displace.1.slot.1.field takes a field — put a To field (tofield) between"),
    (wired(("scene", "rings.1.slot.1.image"), nodes=("rings", "displace", "wave")),
     "rings.1.slot.1 has no port 'image'"),
    (wired(("rings.1.slot.1", "wave.1.slot.1.field"), nodes=("rings", "displace", "wave")),
     "wave.1.slot.1 has no port 'field'"),
    (_mask_section(), "rings.1.slot.1 makes a field, cut.1.mask takes a mask"),
])
def test_a_wire_a_field_cannot_take_is_refused_in_words(section, said):
    spec = spec_of(section)
    assert any(said in n for n in spec.notes), spec.notes


@pytest.mark.slow
def test_displace_moves_the_picture_by_the_field(ctx):
    moved, _ = draw_rig(ctx, rig(ctx, BASIC, ON))
    still = rig(ctx, BASIC, {**ON, "displace": {**ON["displace"], "amount": 0.0}})
    plain, _ = draw_rig(ctx, still)
    assert np.abs(moved.astype(int) - plain.astype(int)).max() > 30
    off = rig(ctx, BASIC, {**ON, "rings": {"on": False}})   # off: no field, nothing moves
    same, grey = draw_rig(ctx, off)
    assert np.array_equal(same, plain)
    assert np.all(np.abs(grey[..., :3].astype(int) - 128) <= 1)
    # a vector field (1, 0) everywhere, Amount 0.25: the picture is read a
    # quarter of a frame height to the right, so a white column moves left
    _, field = one_pass(ctx, "line", {"out": 1, "angle": 0.0})
    pic = np.zeros((H, W, 4), np.uint8)
    pic[..., 3] = 255
    pic[:, W // 2, :3] = 255
    got, _ = one_pass(ctx, "displace", {"mix": 1.0, "amount": 0.25}, picture=pic, dtype="f1",
                      field=field)
    col = int(np.argmax(got[H // 2, :, 0]))
    assert abs(col - (W // 2 - 0.25 * H)) <= 1, col


@pytest.mark.slow
@pytest.mark.parametrize("name", FIELD_MAKERS)
def test_every_field_maker_shows_on_the_faces(ctx, name):
    """A field wired onto the faces is shown as its grey: every field file
    compiles there, the frame draws with no GL error, and the faces are not
    the faces without it."""
    from hyperspace.render import Renderer

    base, _ = face_frame(ctx, FxState())
    st = FxState()
    st.set_node_counts({"cells": 2})
    pairs = [*FIELD_INTO.get(name, ()), (name, "shape.1.faces")]
    for n in {name, *(a for a, _ in pairs if a != "pattern.1")}:
        st.values[n if "." in n else f"{n}.1"].update(on=True)
    if name in ("line.1", "rings.1", "spokes.1"):
        st.values[name]["out"] = 1                 # a vector: red and green, not one grey
    st.values["cells.2"]["out"] = 1
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((FW, FH))])
    r = Renderer(ctx, fx=st)
    r.wiring = G.read_graph(frame_runs.over(frame_runs.section(), *pairs)).wiring()
    s = faces_view(mode=2, nodes={SHAPE: ShapeState(form=10, faces=True, bright=1.3)})
    shape_of(s).ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
    for k in range(3):
        fbo.use()
        ctx.viewport = (0, 0, FW, FH)
        r.draw(s, FW, FH, t_now=4.0 + k / 30)
    img = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(FH, FW, 4).copy()
    fbo.release()
    assert ctx.error == "GL_NO_ERROR"
    assert r.face_error == "" and r.fx.errors == {}
    assert np.abs(img.astype(int) - base).sum() > 200, f"{name} does not show on the faces"


@pytest.mark.slow
def test_every_file_compiles_with_all_its_knobs_wired(ctx):
    st = FxState()
    chain = FxChain(ctx, st)
    for name, spec in st.specs.items():
        keys = tuple(sorted(fx.field_knobs(spec)))[:fx.KNOB_UNITS]
        if keys:
            assert chain._program(name, keys) is not None, (name, chain.errors.get(name))
    chain.release()


def test_every_knob_takes_a_field_or_says_why_not():
    st = FxState()
    for name, spec in st.specs.items():
        rates = {k for c in spec.clocks for k in c.factors}
        for p in spec.params:
            why = fx.knob_refusal(spec, p.key)
            if spec.hook:
                assert why and "Python half" in why, (name, p.key)
            elif p.choices:
                assert why and "a choice" in why, (name, p.key)
            elif p.integer:
                assert why and "count" in why, (name, p.key)
            elif p.key in rates:
                assert why and "a rate" in why, (name, p.key)
            else:
                assert why is None, (name, p.key, why)
                assert fx.ports(spec)[1][p.key] == fx.FIELD
        assert not set(fx.field_knobs(spec)) & set(fx.PORT_NAMES)


def test_no_knob_wired_is_the_files_program_string_for_string():
    st = FxState()
    for spec in st.specs.values():
        assert fx.with_knob_fields(spec, ()) == spec.source
        assert fx.knob_declarations(spec, ()) == ("", "")
        plain = fx.fragment_source(st.lib, spec.source, st.common, spec.clocks, spec.makes)
        assert fx.fragment_source(st.lib, spec.source, st.common, spec.clocks, spec.makes,
                                  ("", "")) == plain


@pytest.mark.slow
def test_the_field_is_made_once_for_every_reader(ctx):
    r = rig(ctx, BASIC, ON)
    draw_rig(ctx, r)
    g = r._graph
    m, d = g.nodes["rings.1.slot.1"], g.nodes["displace.1.slot.1"]
    assert d.inputs["field"] is m and d.INPUTS["field"] == G.FIELD
    pic = g.nodes["rings.1.slot.1(picture)"]
    assert pic.inputs["field"] is m
    assert r.stats["effects"].count("rings.1.slot.1") == 1          # once, for both readers
    assert not g.dormant


@pytest.mark.slow
def test_to_field_reads_mid_grey_as_zero_signed(ctx):
    pic = np.zeros((H, W, 4), np.uint8)
    pic[...] = (128, 128, 128, 255)
    pic[:, : W // 2] = (255, 255, 255, 255)
    got, _ = one_pass(ctx, "tofield", {"read": 0, "about": 0}, picture=pic)
    assert np.allclose(got[:, W - 4, 0], 2 * 128 / 255 - 1, atol=1e-3)
    assert np.allclose(got[:, 4, 0], 1.0, atol=1e-3)
    un, _ = one_pass(ctx, "tofield", {"read": 0, "about": 1}, picture=pic)
    assert np.allclose(un[:, 4, 0], 1.0, atol=1e-3) and np.allclose(un[:, W - 4, 0], 128 / 255,
                                                                     atol=1e-3)
    rg, _ = one_pass(ctx, "tofield", {"read": 2}, picture=pic)
    assert np.all(rg[..., 3] == 1.0)
