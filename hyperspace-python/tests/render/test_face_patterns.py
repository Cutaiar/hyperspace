"""The faces' picture (the face target), the eight pattern inputs, the
modes and the patterns' clock."""

from __future__ import annotations

import re
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from support.faces_view import faces_view, pattern_state
from support.outputs import history
from support.params import make

from hyperspace import patterns
from hyperspace.fx import FxState
from hyperspace.patterns import INPUTS, MODES, N_INPUTS
from hyperspace.render import render_offscreen
from hyperspace.view import SHAPE, ShapeState, pattern_of, shape_of
from render._8 import (
    FH,
    FW,
    CardMedia,
    _aimed,
    _card,
    _carded,
    _count_pictures,
    _cover,
    _dim_frames,
    _dim_renderer,
    _direct,
    _echo_view,
    _face_view,
    _fdraw,
    _freeze_faces,
    _hue,
    _on_faces,
    _rgba,
    _shown,
    _unused,
    _wire,
)
from tools.migration.graphmigrate import wired_wiring

moderngl = pytest.importorskip("moderngl")

ROOT = Path(__file__).resolve().parents[2]
SHADER = ROOT / "hyperspace" / "shaders" / "patterns.glsl"
T, FID = 4.0, 5.0          # a still's time, and a face other than 0 (SPREAD shows)
VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}
EARLY = (0.137, 0.71, 7.3, 23.1, 61.7, 97.9)    # phases, seconds at speed 1
LATE = (3613.7, 7231.9)                          # an hour and two in; not round
FACTOR = 4.0
PATTERN_FLOOR = 0.5                              # levels of 255
PATTERN_FRACTION = 0.1
PATTERN_SIZE = 64


@pytest.fixture(scope="module")
def tiles():
    try:
        ctx = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    assert r.pattern_error == ""

    def tile(mode, k=0, v=1.0, fid=FID, t=T):
        mods = [1.0] * N_INPUTS
        mods[k] = v
        s = faces_view(mode=mode, mod=mods)
        return r.pattern_tile(s, 64, t, fid).astype(float)

    yield tile
    ctx.release()


def grows(early: float, late: float, floor: float) -> bool:
    return late > FACTOR * early + floor


def pattern_ups(tmp_path) -> list[float]:
    """Each pattern input's value a `PATTERN_FRACTION` of one detent up from
    the design (1.0): the detent the registry's own `pattern.1.mod.<k>`
    steps (`Param.step`), on a registry built as the app builds it."""
    reg, view = make(tmp_path)[:2]
    ups = []
    for k in range(patterns.N_INPUTS):
        pattern_of(view).mod[k] = 1.0
        reg[f"pattern.1.mod.{k}"].step(1)
        ups.append(1.0 + (pattern_of(view).mod[k] - 1.0) * PATTERN_FRACTION)
        pattern_of(view).mod[k] = 1.0
    return ups


def pattern_report(tile, mode: int, ups: list[float]) -> dict[str, tuple[float, float]]:
    """input name -> (early, late): the mean change, levels, of `ups[k]`
    against the design (1.0) at `u_ptime` = each phase (SPEED is 1, so the
    tile's clock is the phase)."""
    def at(k: int, t: float) -> float:
        return float(np.abs(tile(mode, k, ups[k], t) - tile(mode, k, 1.0, t)).mean())
    return {inp.name: (max(at(k, t) for t in EARLY), min(at(k, t) for t in LATE))
            for k, inp in enumerate(patterns.INPUTS)
            if k != patterns.SPEED}      # integrated by the renderer (_pattern_clock)


# ---- the faces' picture ----

W, H = 320, 200


def faces_run(*names):
    """The faces' run as the wiring holds it: `pattern -> names...
    -> shape.faces`, the frame's run empty."""
    from hyperspace import graph as G
    chain = ["pattern", *names]
    wires = [G.Wire(a, f"{b}.image") for a, b in zip(chain, names)]
    return G.Wiring(wires=(*wires, G.Wire(chain[-1], "shape.1.faces")) if names else ())


def face_frame(ctx, fx: FxState, frames: int = 3, pattern: int = 2, faces: tuple = ()):
    """The frame and the renderer, `faces` the effects of the faces' run."""
    from hyperspace.render import Renderer
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H))])
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(faces_run(*faces))
    s = faces_view(mode=pattern, nodes={SHAPE: ShapeState(form=10, faces=True, bright=1.3)})
    shape_of(s).ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
    for k in range(frames):
        fbo.use()
        ctx.viewport = (0, 0, W, H)
        r.draw(s, W, H, t_now=4.0 + k / 30)
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(H, W, 4).copy()
    fbo.release()
    return out, r


def _makes_field(name):
    from hyperspace.fx import FIELD, ports
    return ports(FxState().specs[name])[0] == FIELD


def _takes_picture(name):
    from hyperspace.fx import ports
    return "image" in ports(FxState().specs[name])[1]


PICTURE_EFFECTS = sorted(n for n in FxState().specs
                         if not _makes_field(n) and _takes_picture(n))


@pytest.mark.slow
def test_the_face_target_keeps_an_opaque_grounds_alpha(ctx):
    """A generator and a multiply aimed at the faces: on an opaque ground
    the window is alpha 1 everywhere, the renderer's cut-through on or off — the
    picture's alpha reaches the frame only as a face's intensity. On a
    see-through ground (overlay) cut-through still does what it did: on, a
    fill lowers the ground's alpha; off, never below it."""
    from hyperspace.fx import BLENDS
    from hyperspace.render import Renderer

    def renderer(bg_alpha):
        fx = _aimed("plasma", "tripcolour")
        fx.values["tripcolour.1"]["blend"] = BLENDS.index("multiply")
        r = Renderer(ctx, fx=fx)
        r.bg_alpha = bg_alpha
        return r

    for face_map in (0, 1):
        for cut in (True, False):
            r = renderer(1.0)
            r.cut_through = cut
            got = _fdraw(ctx, r, _face_view(mode=2, lines=True, face_map=face_map))
            assert r.face_pic.tex is not None and r.face_error == ""
            assert got[..., :3].max() > 40
            assert (got[..., 3] == 255).all(), (face_map, cut)
        ground = round(0.6 * 255)
        r = renderer(0.6)
        r.cut_through = True
        on = _fdraw(ctx, r, _face_view(mode=2, face_map=face_map))
        inside = _cover(ctx, r)
        r = renderer(0.6)
        r.cut_through = False
        off = _fdraw(ctx, r, _face_view(mode=2, face_map=face_map))
        assert (on[~inside][:, 3] == ground).all() and (off[~inside][:, 3] == ground).all()
        assert on[inside][:, 3].min() < ground - 4            # the desktop shows through a fill
        assert off[..., 3].min() >= ground                    # never below the ground
    # and with no face effect cut-through gives the same kind of frame
    plain = Renderer(ctx)
    plain.bg_alpha = 0.6
    assert plain.cut_through
    assert _fdraw(ctx, plain, _face_view(mode=2))[..., 3].min() < ground - 4


@pytest.mark.slow
def test_a_face_effect_changes_the_faces_and_nothing_else(ctx):
    """Plasma aimed at the faces: every pixel no face covers is the frame
    without it; inside the faces the frame differs."""
    from hyperspace.render import Renderer

    plain = Renderer(ctx)
    base = _fdraw(ctx, plain, _face_view())
    inside = _cover(ctx, plain)
    assert 0.1 < inside.mean() < 0.9
    r = Renderer(ctx, fx=_aimed("plasma"))
    got = _fdraw(ctx, r, _face_view())
    assert r.face_error == "" and not r.stats["fx_on"] and r.stats["effects"] == ["plasma.1"]
    assert np.array_equal(_cover(ctx, r), inside)
    assert np.array_equal(got[~inside], base[~inside])
    assert not got[~inside][:, :3].any()                     # the ground, untouched
    changed = np.abs(got[inside] - base[inside])[:, :3].sum(axis=1) > 0
    assert changed.mean() > 0.6, "plasma on the faces must show across them"
    # and it is plasma: the grey FLAT faces took on colour
    sat = got[inside][:, :3].max(axis=1) - got[inside][:, :3].min(axis=1)
    assert sat.mean() > 4 and (base[inside][:, :3].max(axis=1)
                               == base[inside][:, :3].min(axis=1)).all()


@pytest.mark.slow
def test_a_frame_effect_runs_over_a_face_effect(ctx):
    """One of each: both chains run, each over its own effects, and the
    frame is neither alone."""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer

    def run(faces: bool, frame: bool):
        fx = _aimed("plasma") if faces else FxState()
        fx.values["kaleido.1"]["on"] = frame
        r = Renderer(ctx, fx=fx)
        ran = {}
        # every effect runs one pass (`FxChain.run_one`),
        # the faces' at FACE_PIC², the frame's at its size
        one = r.fx.run_one
        r.fx.run_one = lambda name, src, *a, _one=one, **k: (
            ran.setdefault("faces" if src.size == (1024, 1024) else "frame", []).append(name),
            _one(name, src, *a, **k))
        return _fdraw(ctx, r, _face_view()), ran, fx

    both, ran, _ = run(True, True)
    assert ran == {"faces": ["plasma.1"], "frame": ["kaleido.1"]}
    only_faces, ran_a, _ = run(True, False)
    only_frame, ran_b, _ = run(False, True)
    assert ran_a == {"faces": ["plasma.1"]} and ran_b == {"frame": ["kaleido.1"]}
    assert np.abs(both - only_faces).sum() > 10000 and np.abs(both - only_frame).sum() > 10000


@pytest.mark.slow
def test_bitmap_layer(ctx):
    import numpy as np

    card = CardMedia(np.full((8, 8, 4), (40, 220, 60, 255), dtype=np.uint8))
    base = render_offscreen(
        faces_view(nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]),
                                           faces=True)}), 600, 400, ctx=ctx
    )
    lit = render_offscreen(
        faces_view(nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]), faces=True)}),
        600, 400, ctx=ctx, media=card, wiring=_on_faces("a"),
    )
    assert np.abs(lit.astype(int) - base.astype(int)).mean() > 0.005, (
        "bitmap layer invisible"
    )
    # the alpha fader at 0 removes the layer entirely
    faded = render_offscreen(
        faces_view(media_alpha=0.0, nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]),
                                                            faces=True)}),
        600, 400, ctx=ctx, media=card, wiring=_on_faces("a"),
    )
    assert np.array_equal(faded, base)
    # a channel with nothing on it (b), and no channels at all: the plain faces
    for media in (card, None):
        empty = render_offscreen(
            faces_view(nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]), faces=True)}),
            600, 400, ctx=ctx, media=media, wiring=_on_faces("b"),
        )
        assert np.array_equal(empty, base)


@pytest.mark.slow
@pytest.mark.parametrize("name", PICTURE_EFFECTS)
def test_every_effect_runs_on_the_face_target(ctx, name):
    """On the faces alone (wired `pattern → name → shape.faces`),
    every factory effect compiles, the frame draws with no GL error, the
    picture is not the seed, and the frame is not the frame without it. No
    effect is adapted and none is refused. (A field maker cannot sit in that
    chain — it takes no picture, or a field — so the next test wires each
    the way it can be.)"""
    from hyperspace.render import FACE_PIC
    base, r0 = face_frame(ctx, FxState())
    assert r0.face_pic.tex is None
    st = FxState()
    st.values[name if "." in name else f"{name}.1"].update(on=True)
    if name == "glimmer.1":
        st.values[name]["density"] = 1.0
    if name == "palette.1":                  # it starts at mix 0, which reads through
        st.values[name if "." in name else f"{name}.1"].update(mix=1.0, hue_from=155.0, hue_to=245.0)
    img, r = face_frame(ctx, st, faces=(name,))
    assert ctx.error == "GL_NO_ERROR"
    assert r.face_error == "" and r.fx.errors == {} and r.stats["fx_on"] is False
    pool = r._pools[(FACE_PIC, FACE_PIC)]
    assert r.face_pic.tex.size == (FACE_PIC, FACE_PIC) and not hasattr(r, "face_fx")
    # the faces' first texture still holds the seed (one pass: read, never written)
    seed = np.frombuffer(pool[0][0].read(), dtype=np.float16).astype(np.float32)
    seed = np.clip(seed * 255.0, 0, 255).reshape(FACE_PIC, FACE_PIC, 4)
    pic = np.frombuffer(r.face_pic.tex.read(), dtype=np.uint8).reshape(FACE_PIC, FACE_PIC, 4)
    assert seed[..., 3].max() > 100                          # the pattern is in the seed
    change = np.abs(pic.astype(np.float32) - seed).mean()
    print(f"{name}: picture differs from the seed by {change:.2f} / 255 (mean)")
    assert change > 0.25, f"{name} left the picture as the seed was"
    assert np.abs(img.astype(int) - base).sum() > 200, f"{name} does not show on the faces"


@pytest.mark.slow
def test_per_face_puts_the_picture_at_the_faces_own_uv(ctx):
    """Per face, the picture sits on a face as the pattern and the bitmap
    always have: a bitmap seen through the face target (a pass that changes
    nothing) is the bitmap drawn directly, to within the resampling."""
    from hyperspace.render import Renderer

    card = _card()
    for kw in ({}, {"instances": 4, "zoom": 0.7}):
        direct = _fdraw(ctx, _carded(Renderer(ctx), card), _face_view(card, **kw))
        r = _carded(Renderer(ctx, fx=_shown()), card)
        via = _fdraw(ctx, r, _face_view(card, **kw))
        assert r.face_pic.tex is not None and r.face_error == ""
        diff = np.abs(via - direct)[..., :3]
        assert direct[..., :3].max() > 100
        assert diff.mean() < 0.5 and np.percentile(diff, 99) <= 6, (diff.mean(), diff.max())
        # each quarter's colour is where it was
        a, b = _hue(direct), _hue(via)
        both = (a != "") & (b != "")
        assert both.sum() > 3000 and (a[both] == b[both]).mean() > 0.995
        assert {"r", "g", "b", "y"} <= set(np.unique(b))


@pytest.mark.slow
def test_per_face_turns_with_the_shape_and_screen_stays_still(ctx):
    """Two rotations of the shape, the effect's clock stopped. In screen
    mapping a pixel both frames cover shows the same colour: the faces are
    windows onto a picture that does not move. Per face it does not: the
    picture turns with the shape."""
    from hyperspace.fx import PER_FACE, SCREEN
    from hyperspace.render import Renderer

    card = _card()

    def pair(face_map):
        out = []
        for turn in (0.0, 0.9):
            r = _carded(Renderer(ctx, fx=_shown()), card)
            s = _face_view(card, face_map=face_map)
            shape_of(s).ang = [a + turn for a in shape_of(s).ang]
            img = _fdraw(ctx, r, s)
            out.append((_hue(img), _cover(ctx, r)))
        (h0, c0), (h1, c1) = out
        both = c0 & c1 & (h0 != "") & (h1 != "")
        assert (c0 != c1).mean() > 0.02, "the shape must have turned"
        assert both.sum() > 3000
        return (h0[both] == h1[both]).mean()

    assert pair(SCREEN) > 0.995
    assert pair(PER_FACE) < 0.9


@pytest.mark.slow
def test_screen_mapping_is_a_cover_fit_window_onto_the_picture(ctx):
    """Screen mapping: the square picture, centred, covers the window's
    longer side and is cropped on the shorter, upright. Every
    face pixel shows the picture's colour at its own place in the window,
    whichever face it belongs to."""
    from hyperspace.fx import SCREEN
    from hyperspace.render import Renderer

    # quarters on a 3:2 window: the picture's centre is the window's centre
    card = _card()
    r = _carded(Renderer(ctx, fx=_shown()), card)
    got = _hue(_fdraw(ctx, r, _face_view(card, face_map=SCREEN)))
    inside = _cover(ctx, r)
    yy, xx = np.mgrid[0:FH, 0:FW]
    clear = inside & (np.abs(xx - FW / 2) > 6) & (np.abs(yy - FH / 2) > 6)
    for name, where in (("r", (xx < FW / 2) & (yy < FH / 2)), ("g", (xx > FW / 2) & (yy < FH / 2)),
                        ("b", (xx < FW / 2) & (yy > FH / 2)), ("y", (xx > FW / 2) & (yy > FH / 2))):
        cell = clear & where
        assert cell.sum() > 500, name
        assert (got[cell] == name).all(), (name, np.unique(got[cell], return_counts=True))

    # bands on a 4:1 window: only the picture's middle quarter of rows shows —
    # the second band over the third; a stretch would show all four
    w, h = 640, 160
    card = _card("bands")
    r = _carded(Renderer(ctx, fx=_shown()), card)
    got = _hue(_fdraw(ctx, r, _face_view(card, zoom=1.0, face_map=SCREEN), w=w, h=h))
    inside = _cover(ctx, r, w, h)
    yy = np.mgrid[0:h, 0:w][0]
    top, bottom = inside & (yy < h / 2 - 4), inside & (yy > h / 2 + 4)
    assert top.sum() > 500 and bottom.sum() > 500
    assert (got[top] == "g").all() and (got[bottom] == "b").all()


@pytest.mark.slow
def test_the_echoes_carry_the_faces_effects(ctx):
    """The history captures the scene, and the faces' effects are in the
    scene (they are drawn by the scene pass): the echoes hold them — where
    they have never held the frame's. (The history is a tracer's
    delay, `support.outputs.with_echoes`.)"""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer

    def run(fx):
        r = Renderer(ctx, fx=fx)
        r.echoes = True                                     # (`_wire` draws them)
        _fdraw(ctx, r, _echo_view(_face_view()), frames=6, spin=0.05)
        kept, atlas = history(r)
        assert kept
        return (atlas.astype(int),
                np.frombuffer(r.scene_pass_of("scene").target.tex.read(), dtype=np.uint8).astype(int))

    atlas, scene = run(FxState())
    on_frame = FxState()
    on_frame.values["plasma.1"]["on"] = True
    atlas_f, scene_f = run(on_frame)
    assert np.array_equal(atlas_f, atlas) and np.array_equal(scene_f, scene)   # as ever
    atlas_p, scene_p = run(_aimed("plasma.1"))
    assert np.abs(scene_p - scene).sum() > 10000
    assert np.abs(atlas_p - atlas).sum() > 10000


@pytest.mark.slow
def test_the_old_frame_holds_under_frame_effects_the_hands_and_the_dim(ctx):
    """The same with the rest of the frame running: an effect on the frame,
    the ghost hands and the master dim, over echoes."""
    for bg_alpha in (1.0, 0.0):
        old = _freeze_faces(ctx, _dim_renderer(ctx, bg_alpha=bg_alpha, echoes=True))
        new = _dim_renderer(ctx, bg_alpha=bg_alpha, echoes=True)
        want = _dim_frames(ctx, old, 0.6, frames=5, spin=0.05)
        got = _dim_frames(ctx, new, 0.6, frames=5, spin=0.05)
        assert new.stats["fx_on"] and want[..., :3].max() > 60
        assert np.array_equal(got, want), bg_alpha
        assert _unused(new)


@pytest.mark.slow
def test_with_nothing_on_the_faces_no_face_pass_runs_and_the_frame_is_the_old_one(ctx):
    """Off is bit-identical: with a pattern and with a bitmap, plain and
    multisampled, opaque and see-through, one copy and four, a frame is the
    frame a face program built from the frozen source draws, with an effect
    aimed at the faces but off, at its mix 0 or the faces off. No face target exists until an effect on the faces' run is on; then
    it is FACE_PIC squared and never resized with the window."""
    from hyperspace.render import FACE_PIC, Renderer

    card = _card()
    views = ({"mode": 2}, {"mode": 5, "form": 10},
             {"bitmap": card, "media_scale": 0.9}, {"bitmap": card, "mode": 2, "media_path": 1},
             {"mode": 2, "count": 4, "zoom": 0.6, "motion": 1},
             {"mode": 3, "lines": True, "points": True, "cut_through": False})
    for bg_alpha, samples in ((1.0, 0), (0.0, 0), (1.0, 4)):
        if samples and ctx.info["GL_MAX_SAMPLES"] < samples:
            continue
        old, new = _freeze_faces(ctx, _carded(Renderer(ctx), card)), _carded(Renderer(ctx), card)
        old.bg_alpha = new.bg_alpha = bg_alpha
        for kw in views:
            kw = dict(kw)
            old.cut_through = new.cut_through = kw.pop("cut_through", True)
            want = _fdraw(ctx, old, _face_view(**kw), samples=samples, t=1.7)
            got = _fdraw(ctx, new, _face_view(**kw), samples=samples, t=1.7)
            assert want[..., :3].max() > 20, kw
            assert np.array_equal(got, want), (kw, bg_alpha, samples)
        assert _unused(new)

    old = _freeze_faces(ctx, _carded(Renderer(ctx), card))
    want = _fdraw(ctx, old, _face_view(card, mode=2))
    off = _aimed("plasma", "kaleido")
    off.values["plasma.1"]["on"] = off.values["kaleido.1"]["on"] = False
    dry_one = _aimed("plasma", mix=0.0)
    for what, fx in (("off", off), ("its mix 0", dry_one), ("none", FxState())):
        r = _carded(Renderer(ctx, fx=fx), card)
        assert np.array_equal(_fdraw(ctx, r, _face_view(card, mode=2)), want), what
        assert _unused(r) and r.face_error == "", what
    # faces off, and no copies: an effect aimed at the faces and on runs nothing
    for kw in ({"faces": False, "lines": True}, {"count": 0, "lines": True}):
        want = _fdraw(ctx, old, _face_view(card, **kw))
        r = _carded(Renderer(ctx, fx=_aimed("plasma")), card)
        assert np.array_equal(_fdraw(ctx, r, _face_view(card, **kw)), want), kw
        assert _unused(r), kw

    # the face target costs nothing while unused
    fx = _aimed("plasma")
    fx.values["plasma.1"]["on"] = False
    fx.values["warp.1"]["on"] = True                 # the frame chain runs meanwhile
    r = Renderer(ctx, fx=fx)
    calls = []
    _count_pictures(r, calls)
    _fdraw(ctx, r, _face_view(mode=2), frames=3)
    assert _unused(r) and calls == [] and r.fx.size == (FW, FH)
    fx.values["plasma.1"]["on"] = True
    _fdraw(ctx, r, _face_view(mode=2), frames=2)
    assert len(calls) == 2
    assert r.face_pic.tex.size == (FACE_PIC, FACE_PIC) and r.face_pic.tex.components == 4
    assert list(r._pools) == [(FACE_PIC, FACE_PIC)] and len(r._pools[(FACE_PIC, FACE_PIC)]) == 2
    assert FACE_PIC == 1024
    pic = r.face_pic.tex
    _fdraw(ctx, r, _face_view(mode=2), w=200, h=120)      # never resized with the window
    assert r.face_pic.tex is pic and pic.size == (FACE_PIC, FACE_PIC)

    # draw_shape is the scene pass alone: no face picture, also right after a
    # frame that showed one
    card = _card()
    s = _face_view(card, mode=2)
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((FW, FH))])
    plain = _wire(_carded(Renderer(ctx), card), s)
    _direct(ctx, plain, s, fbo, FW, FH, 2.0)
    want = _rgba(ctx, fbo, FW, FH)
    r = _carded(Renderer(ctx, fx=_aimed("plasma", "kaleido")), card)
    shown = _fdraw(ctx, r, _face_view(card, mode=2))
    assert r.face_pic.tex is not None and r._pic is None
    _direct(ctx, r, s, fbo, FW, FH, 2.0)
    got = _rgba(ctx, fbo, FW, FH)
    assert np.array_equal(got, want)
    assert not np.array_equal(shown[::-1], want)
    fbo.release()


# ---- the eight inputs and the modes ----

@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_colour_at_0_is_grey_on_every_mode(tiles, mode):
    img = tiles(mode, patterns.COLOUR, 0.0)
    assert (img.max(axis=2) - img.min(axis=2)).max() <= 2
    assert img.max() > 20                           # grey, not gone


@pytest.mark.slow
@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_every_input_moves_every_mode_from_1_to_2_6(tiles, mode):
    """By 5 levels on average, or — a mode mostly dark at rest, PULSE —
    by a quarter of the light it has (never less than 2.5 levels)."""
    for k, i in enumerate(INPUTS):
        base = tiles(mode, k, 1.0)
        d = np.abs(tiles(mode, k, 2.6) - base).mean()
        need = max(2.5, min(5.0, 0.25 * base.mean()))
        assert d > need, f"{MODES[mode].name}: {i.name} 1.0 → 2.6 barely moves the face ({d:.2f})"


@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_glow_brightens_every_mode_steadily(tiles, mode):
    means = [tiles(mode, patterns.GLOW, v).mean() for v in (0.0, 0.5, 1.0, 1.8, 2.6)]
    assert all(a < b for a, b in pairwise(means)), means


@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_hue_turns_the_palette_and_keeps_the_shape(tiles, mode):
    """HUE moves colour, not structure: the light (the max channel's
    spread aside) stays put while the channels change."""
    a, b = tiles(mode, patterns.HUE, 1.0), tiles(mode, patterns.HUE, 1.5)
    assert np.abs(a - b).mean() > 3.0
    la, lb = a @ [0.299, 0.587, 0.114], b @ [0.299, 0.587, 0.114]
    assert np.corrcoef(la.ravel(), lb.ravel())[0, 1] > 0.8


@pytest.mark.slow
def test_pattern_mod_uniform_react(ctx):
    """The patterns read u_mod[] — the pattern node's `mod`, the pattern.1.mod.*
    params a lane is routed to (routing.py); the draw takes nothing else."""
    quiet = render_offscreen(
        faces_view(mode=1, mod=[0.1] * 8, nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]), faces=True)}),
        600, 400, ctx=ctx,
    )
    loud = render_offscreen(
        faces_view(mode=1, mod=[2.0] * 8, nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]), faces=True)}),
        600, 400, ctx=ctx,
    )
    assert np.abs(loud.astype(int) - quiet.astype(int)).mean() > 0.001, (
        "pattern.mod uniforms must change the pattern"
    )


@pytest.mark.slow
def test_pattern_modes_render(ctx):
    from hyperspace.params import PATTERNS

    flat = render_offscreen(
        faces_view(mode=0, nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]),
                                                      faces=True)}), 600, 400, ctx=ctx
    )
    for mode in range(1, len(PATTERNS)):
        img = render_offscreen(
            faces_view(mode=mode, nodes={SHAPE: ShapeState(form=3, ang=list(VIEW["ang"]),
                                                             faces=True)}),
            600, 400, ctx=ctx,
        )
        assert ctx.error == "GL_NO_ERROR"
        assert img.max() > 0
        assert np.abs(img.astype(int) - flat.astype(int)).mean() > 0.005, (
            f"pattern {PATTERNS[mode]} indistinguishable from flat"
        )


@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_speed_at_0_is_frozen(tiles, mode):
    assert np.array_equal(tiles(mode, patterns.SPEED, 0.0, t=1.0),
                          tiles(mode, patterns.SPEED, 0.0, t=9.0))


@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_spread_at_0_plays_every_face_in_unison(tiles, mode):
    for fid in (1.0, 5.0, 719.0):                   # 719: the 120-cell's last face
        assert np.array_equal(tiles(mode, patterns.SPREAD, 0.0, fid=fid),
                              tiles(mode, patterns.SPREAD, 0.0, fid=0.0)), fid


def test_the_factory_routes_put_lane_i_on_input_i():
    """The order is designed for this: SUB → SCALE … AIR → SHARP."""
    from support.routing import legacy6_routes

    from hyperspace.bands import BANDS

    rows = {b.source: b.target for b in legacy6_routes() if b.target.startswith("pattern.")}
    assert rows == {f"lane:{i}": f"pattern.1.mod.{i}" for i in range(len(BANDS))}
    assert len(BANDS) == 6 and patterns.HUE == 6 and patterns.SPREAD == 7


def test_the_inputs_and_modes_keep_their_order():
    assert [i.name for i in INPUTS] == ["SCALE", "GLOW", "WARP", "SPEED", "COLOUR", "SHARP",
                                        "HUE", "SPREAD"]
    for k, i in enumerate(INPUTS):
        assert patterns.INDEX[i.name] == k
    # a loadable patch holds the mode as an index: every mode stays put, new ones come after
    assert patterns.NAMES[:12] == ["flat", "rings", "plaid", "moire", "bloom", "caustic",
                                   "hex", "spiral", "cells", "plasma", "weave", "ember"]
    assert patterns.NAMES[12:17] == ["meter", "pulse", "marble", "truchet", "kaleido"]
    assert len(set(patterns.NAMES)) == len(patterns.NAMES)


def test_the_shader_reads_each_input_and_mode_at_its_table_index():
    src = SHADER.read_text()
    cases = {int(n) for n in re.findall(r"mode == (\d+)", src)}
    assert cases == set(range(len(MODES)))
    for k, i in enumerate(INPUTS):
        assert re.search(rf"^//\s+{k} {i.name}\b", src, re.MULTILINE), f"header: {k} {i.name}"
        assert re.search(rf"float m_{i.name.lower()}\(\)\s*{{ return u_mod\[{k}\]; }}", src), (
            f"no m_{i.name.lower()}() reading u_mod[{k}]")
    # u_mod[k] appears only in the accessors; the modes call m_*() and the helpers on them
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("//"))
    raw = [ln for ln in code.splitlines() if "u_mod[" in ln]
    assert len(raw) == N_INPUTS and all(ln.startswith("float m_") for ln in raw), raw


# ---- the patterns' clock and the bands ----

@pytest.mark.slow
def test_every_input_of_every_pattern_steps_the_same_an_hour_in(ctx, tmp_path):
    """The face patterns' clock is integrated (`u_ptime`), but a mode can
    still multiply it into a term an input scales. One Renderer on the
    test's own `ctx`."""
    from hyperspace.render import Renderer

    ups = pattern_ups(tmp_path)
    assert all(1.0 < u < 1.01 for u in ups), ups     # a tenth of a detent of 0 … 2.6
    r = Renderer(ctx)
    assert r.pattern_error == ""

    def tile(mode: int, k: int, v: float, t: float) -> np.ndarray:
        mods = [1.0] * patterns.N_INPUTS
        mods[k] = v
        return r.pattern_tile(faces_view(mode=mode, mod=mods), PATTERN_SIZE, t,
                              5.0).astype(float)
    bad = {f"{patterns.MODES[mode].name} {k}": (round(e, 2), round(l, 2))
           for mode in range(1, len(patterns.MODES))
           for k, (e, l) in pattern_report(tile, mode, ups).items()
           if grows(e, l, PATTERN_FLOOR)}
    assert not bad, "an input's step grows with the clock " \
                    f"(mode input: (early levels, late levels)): {bad}"


def test_moving_speed_changes_the_rate_and_never_jumps_the_clock():
    """t · SPEED would jump a pattern by t · ΔSPEED — minutes into a set,
    a band on SPEED would strobe. The renderer integrates instead."""
    from hyperspace.render import Renderer

    r = Renderer.__new__(Renderer)          # the clock needs no GL
    r._ptime, r._ptime_at = 0.0, None
    s = faces_view()
    assert r._pattern_clock(s, 600.0) == 600.0            # the first frame anchors
    assert r._pattern_clock(s, 600.0) == 600.0            # a second pass, same frame
    pattern_state(s).mod[patterns.SPEED] = 2.0
    assert r._pattern_clock(s, 600.0) == 600.0            # no jump where it changed
    assert r._pattern_clock(s, 601.0) == pytest.approx(602.0)
    pattern_state(s).mod[patterns.SPEED] = 0.0
    assert r._pattern_clock(s, 640.0) == pytest.approx(602.0)   # frozen where it was
    assert r._pattern_clock(s, 3.0) == 0.0                # a clock run back re-anchors


@pytest.mark.slow
def test_only_meter_and_pulse_read_the_bands_and_they_show_them():
    """METER and PULSE draw the analyzer's bands whatever the routes; every
    other mode is moved by the music only through the inputs."""
    from hyperspace.render import Renderer

    try:
        ctx = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    try:
        r = Renderer(ctx)
        loud = (0.85, 0.9, 0.3, 0.35, 0.45, 0.8)
        reads = {patterns.NAMES.index("meter"), patterns.NAMES.index("pulse")}
        for mode in range(1, len(MODES)):
            s = faces_view(mode=mode)
            r.bands = ()
            quiet = r.pattern_tile(s, 64, T, FID).astype(float)
            r.bands = loud
            heard = r.pattern_tile(s, 64, T, FID).astype(float)
            d = np.abs(heard - quiet).mean()
            if mode in reads:
                assert d > 8.0, (MODES[mode].name, d)
                assert heard.mean() > quiet.mean(), MODES[mode].name     # the music lights it
            else:
                assert d == 0.0, MODES[mode].name
        # METER: a band's wedge lights out from the hub as far as it reads
        meter = faces_view(mode=patterns.NAMES.index("meter"))
        r.bands = (1.0, 0, 0, 0, 0, 0)
        one = r.pattern_tile(meter, 96, 0.0, 0.0).astype(float)
        r.bands = (0.0,) * 6
        none = r.pattern_tile(meter, 96, 0.0, 0.0).astype(float)
        top = (one - none)[: 96 // 2].sum()        # SUB's wedge is at twelve o'clock
        bottom = (one - none)[96 // 2:].sum()
        assert top > 4 * max(bottom, 1.0)
    finally:
        ctx.release()


@pytest.mark.slow
def test_pulses_hats_still_sparkle_hours_into_a_set():
    """PULSE picks its lit points by a hash of the sparkle's step. Unwrapped,
    the step (t · 6) leaves the hash no float32 fraction an hour in, and
    every point went dark together; wrapped, three hours in it scatters as
    it did at the start."""
    from hyperspace.render import Renderer

    try:
        ctx = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    try:
        r = Renderer(ctx)
        r.bands = (0.0, 0.0, 0.0, 0.0, 0.0, 0.5)          # the hats alone
        s = faces_view(mode=patterns.NAMES.index("pulse"))

        def lit(t):                                       # the ice-cyan points' share
            img = r.pattern_tile(s, 128, t, 0.0).astype(float)
            return ((img[..., 2] > 120) & (img[..., 0] < 200)).mean()
        start = lit(4.0)
        assert start > 0.01
        for t in (3604.0, 10804.0, 10804.5):
            assert 0.5 * start < lit(t) < 2.0 * start, t
    finally:
        ctx.release()


@pytest.mark.slow
def test_half_opaque_faces_under_opaque_media_never_cover_fully(ctx):
    """Each pixel of a tetrahedron is under two faces: at opacity 0.5 each
    covers half its full coverage more than its translucent one, so the
    window's alpha stays short of 1; at 1 it reaches it."""
    from hyperspace.render import Renderer

    card = _card()

    def alpha(k):
        r = _carded(Renderer(ctx), card)
        r.bg_alpha, r.cut_through = 0.0, False
        a = _fdraw(ctx, r, _face_view(card, form=26, faces_opacity=k))[..., 3]
        return int(a.max())

    assert alpha(0.0) < alpha(0.5) < 240
    assert alpha(1.0) == 255
