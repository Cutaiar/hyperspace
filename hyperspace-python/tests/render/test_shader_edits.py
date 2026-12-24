"""A shader edit that fails keeps the last good program drawing and says why."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from support.faces_view import faces_view

from hyperspace.fx import FX_DIR, FxChain, FxState
from hyperspace.view import SHAPE, ShapeState

from ._1 import (
    VIEW,
    aimed,
    face_view,
    fdraw,
    rgba,
    unused,
)

moderngl = pytest.importorskip("moderngl")

ROOT = Path(__file__).resolve().parents[2]
SHADER = ROOT / "hyperspace" / "shaders" / "patterns.glsl"
W, H = 320, 200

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


def _palette_state(tmp_path) -> FxState:
    """The factory effects, copied to a folder of their own."""
    d = tmp_path / f"fx{len(list(tmp_path.iterdir()))}"
    shutil.copytree(FX_DIR, d)
    return FxState(d)


# ---- an effect file ----

@pytest.mark.slow
@pytest.mark.parametrize("how", ["header", "compile"])
def test_a_broken_effect_edit_keeps_the_last_good_program_and_says_its_line(ctx, fxdir, how):
    if how == "header":
        write(fxdir, "test", EFFECT)
        st = FxState(fxdir)
        write(fxdir, "test", EFFECT.replace("vec4 effect(", "vec4 oops("))
        st.poll()
        assert "no 'vec4 effect" in st.errors["test"]
        assert "test.1" in st.specs and st.specs["test.1"].params
        return

    # a file that does not compile says why (`error`), and its node reads
    # through: `run_one` copies its source across, so the picture arrives
    write(fxdir, "good", EFFECT.replace("@blend add", "@blend mix"))
    write(fxdir, "bad", EFFECT.replace("src(uv) * u_amount", "src(uv) * nope"))
    st = FxState(fxdir)
    for n in ("good", "bad"):
        st.values[f"{n}.1"]["on"] = True
    chain = FxChain(ctx, st)
    errs = chain.compile_all()
    assert set(errs) == {"bad"} and "line" in errs["bad"]
    assert chain.error("bad") == errs["bad"]
    assert chain.ready("good.1") and not chain.ready("bad.1")
    (src, src_fbo), (_, dst_fbo) = chain.pool((8, 8))
    src_fbo.use()
    ctx.clear(0.5, 0.25, 0.75, 1.0)
    chain.run_one("bad.1", src, dst_fbo, 0.0)
    px = np.frombuffer(dst_fbo.read(components=4, dtype="f2"), dtype=np.float16)
    assert np.allclose(px.reshape(8, 8, 4)[4, 4], [0.5, 0.25, 0.75, 1.0], atol=1e-3)


@pytest.mark.slow
def test_a_pass_builds_its_source_once_and_again_only_after_an_edit(ctx, fxdir, monkeypatch):
    """The whole source is put together at an effect's first pass, and again
    when its file, the lib or the common text is saved; each edit reaches the
    program."""
    import hyperspace.fx as F

    write(fxdir, "test", EFFECT)
    write(fxdir, "other", EFFECT)
    st = FxState(fxdir)
    chain = FxChain(ctx, st)
    built: list[str] = []
    real = F.fragment_source
    monkeypatch.setattr(F, "fragment_source", lambda *a, **k: built.append(a[1]) or real(*a, **k))

    def passes() -> tuple:
        got = [chain._program(n) for _ in range(3) for n in ("test.1", "other.1")]
        assert got[:2] == got[2:4] == got[4:] and not chain.errors
        return tuple(got[:2])

    first = passes()
    assert len(built) == 2
    write(fxdir, "test", EFFECT.replace("* u_amount", "* u_amount * 0.5"))
    st.poll()
    edited = passes()
    assert edited[0] is not first[0] and edited[0][0] is not first[0][0]
    assert edited[1][0] is first[1][0] and "0.5" in built[-1] + built[-2]
    write(fxdir, "_lib", (fxdir / "_lib.glsl").read_text() + "\nfloat more_lib() { return 1.0; }\n")
    st.poll()
    lib = passes()
    assert all(a[0] is not b[0] for a, b in zip(lib, edited, strict=True))
    st.common += "\nfloat more_common() { return 1.0; }\n"
    common = passes()
    assert all(a[0] is not b[0] for a, b in zip(common, lib, strict=True))
    n = len(built)
    chain.on_reload()                       # the shared parts of the source are module text
    passes()
    assert len(built) == n + 2


def test_a_compile_error_names_its_file_and_line_on_either_compiler():
    """Apple's compiler and Mesa's (the CI runner's) word an error
    differently; both come out as the file's own line."""
    from hyperspace.glsl import gl_error

    names = {1: "_common.glsl:", 3: "line "}
    apple = RuntimeError("ERROR: 3:11: 'nope' : undeclared identifier")
    mesa = RuntimeError("3:11(41): error: `nope' undeclared")
    assert gl_error(apple, names) == "line 11: 'nope' : undeclared identifier"
    assert gl_error(mesa, names) == "line 11: `nope' undeclared"
    assert gl_error(RuntimeError("1:1(1): error: bad"), names) == "_common.glsl:1: bad"


# ---- the face program ----

@pytest.mark.slow
def test_a_face_program_that_did_not_build_runs_no_face_pass(ctx, monkeypatch):
    import hyperspace.render as R

    with monkeypatch.context() as m:
        m.setattr(R, "FACE_PX", "void face_px(vec2 uv, float fid, out vec3 rgb, out float shade) "
                                "{ nope; }")
        m.setattr(R, "FACE_FS_TAIL", R.FACE_PX + "void main() { nope; }")
        r = R.Renderer(ctx, fx=aimed("plasma"))
    assert r.pattern_error and r._face_prog is None and r._seed_prog is None
    got = fdraw(ctx, r, face_view(mode=2, lines=True), frames=2)
    assert unused(r) and r.face_error == ""
    assert np.array_equal(got, fdraw(ctx, R.Renderer(ctx), face_view(faces=False, lines=True),
                                     frames=2))


@pytest.mark.slow
def test_a_pattern_file_that_reads_the_faces_inputs_builds_the_seed_too(ctx, tmp_path,
                                                                        monkeypatch):
    """patterns.glsl is the owner's to edit, and the face fragment's inputs
    (v_fid, v_alpha) are in scope there: a file that reads them by name
    must not lose the faces because the seed could not compile."""
    import hyperspace.render as R

    f = tmp_path / "patterns.glsl"
    f.write_text("vec4 pattern(int mode, vec2 uv, float fid) "
                 "{ return vec4(uv, v_fid * 0.1 + u_mod[0] + u_mod[1] + 0.001 * u_time, 0.5 * v_alpha + 0.3); }\n")
    monkeypatch.setattr(R, "PATTERNS_GLSL", f)
    r = R.Renderer(ctx, fx=aimed("plasma"))
    assert r.pattern_error == "" and r._face_prog is not None and r._seed_prog is not None
    got = fdraw(ctx, r, face_view(mode=1))
    assert r.face_error == "" and r.face_pics["shape.1"].tex is not None and got[..., :3].max() > 20


@pytest.mark.slow
def test_a_reload_rebuilds_the_face_seed_and_wire_programs_and_draws(ctx, monkeypatch):
    """The face program and the seed are one build: replaced together on a
    reload, kept together on a bad edit. A reload also makes the faces'
    picture again and lets a faces chain of an older renderer (`face_fx`) go;
    every wire program is recompiled, the buffers and the fx / cover objects
    persist, and the next frame draws."""
    import hyperspace.render as R

    r = R.Renderer(ctx, fx=aimed("plasma"))
    want = fdraw(ctx, r, face_view(mode=2))
    face, seed, pic = r._face_prog, r._seed_prog, r.face_pics["shape.1"]
    assert seed is not None and pic.tex is not None
    r.face_fx = R.FxChain(ctx, r.fx.state)          # a renderer with the older faces chain
    keep = (r.fx, r.cover, r._lbuf, r._pbuf, r._fbuf)
    old = (r._lines, r._points, r._cover_prog)
    r.on_reload()
    assert r._face_prog is not face and r._seed_prog is not seed
    assert r.face_pics["shape.1"] is not pic and pic.tex is None and not hasattr(r, "face_fx")
    assert (r.fx, r.cover, r._lbuf, r._pbuf, r._fbuf) == keep
    assert all(a is not b for a, b in zip(old, (r._lines, r._points, r._cover_prog)))
    assert np.array_equal(fdraw(ctx, r, face_view(mode=2)), want)

    # the next frame draws, lit
    w, h = 320, 200
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
    s = faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]), faces=True)})
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    r.draw_shape(s, w, h, t_now=0.3)
    assert ctx.error == "GL_NO_ERROR"
    assert rgba(ctx, fbo, w, h, 0).max() > 0
    fbo.release()

    # a bad edit to the seed's source: both last good programs stay
    face, seed = r._face_prog, r._seed_prog
    with monkeypatch.context() as m:
        m.setattr(R, "SEED_FS_TAIL", R.FACE_PX + "void main() { nope; }")
        r._build_face_program()
    assert r.pattern_error and r._face_prog is face and r._seed_prog is seed
    assert np.array_equal(fdraw(ctx, r, face_view(mode=2)), want)
    r._build_face_program()
    assert r.pattern_error == "" and r._seed_prog is not seed


@pytest.mark.slow
def test_build_wire_programs_releases_what_it_made_when_a_step_raises():
    """A VAO build that fails after the programs compiled must not leak them
    (and the live set stays untouched) — headless, over a fake context."""
    from types import SimpleNamespace

    from hyperspace.render import Renderer

    released = []

    class Prog:
        def __init__(self):
            self.uniforms = {}

        def __getitem__(self, k):
            return self.uniforms.setdefault(k, SimpleNamespace())

        def release(self):
            released.append(self)

    def vertex_array(*_, **__):
        raise RuntimeError("no VAO today")

    r = Renderer.__new__(Renderer)
    r.ctx = SimpleNamespace(program=lambda **_: Prog(), vertex_array=vertex_array)
    r._lbuf = r._pbuf = r._fbuf = r._ibuf = r._qbuf = object()
    r._lines = r._points = r._lvao = r._cover_prog = r._cvao = r._pvao = "live"
    with pytest.raises(RuntimeError):
        r._build_wire_programs()
    assert len(released) == 2                      # both compiled programs
    assert r._lines == "live" and r._lvao == "live"   # the old set was not replaced


# ---- the shipped files ----

@pytest.mark.slow
def test_every_factory_effect_compiles(ctx):
    assert FxChain(ctx).compile_all() == {}


@pytest.mark.parametrize("check", [
    "shadowing",
    pytest.param("glslang", marks=pytest.mark.skipif(
        shutil.which("glslangValidator") is None,
        reason="glslangValidator (the Khronos reference compiler) not installed")),
])
def test_the_face_shaders_pass_the_strict_compilers(check):
    """A local named like a function is legal GLSL that Mesa and glslang
    take, and a classic for a stricter compiler to refuse; the face shaders
    keep the names apart. And glslang holds #version 330 to the letter
    (tools/check_glsl.py) where Mesa is lenient."""
    if check == "shadowing":
        common = (ROOT / "hyperspace" / "shaders" / "_common.glsl").read_text()
        src = common + SHADER.read_text()
        types = r"(?:float|int|bool|[biu]?vec[234]|mat[234])"
        funcs = set(re.findall(rf"^{types}\s+(\w+)\s*\(", src, re.MULTILINE))
        names = set(re.findall(rf"\b{types}\s+(\w+)\s*[=;,)]", src))
        assert funcs and not funcs & names, funcs & names
        return
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "check_glsl.py")],
                         capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stdout + out.stderr


@pytest.mark.slow
def test_the_file_hot_reloads(ctx, tmp_path):
    st = _palette_state(tmp_path)
    chain = FxChain(ctx, st)
    assert chain.compile_all() == {}
    path = st.dir / "palette.glsl"
    path.write_text(path.read_text().replace('@param 0 360 360 "Hue to"',
                                             '@param 0 360 180 "Hue to"'))
    later = path.stat().st_mtime + 5
    os.utime(path, (later, later))
    assert "palette.1" in st.poll()
    assert {p.key: p.default for p in st.specs["palette.1"].params}["hue_to"] == 180.0
    assert chain.compile_all() == {}


@pytest.mark.slow
def test_the_shared_helpers_are_written_once(ctx):
    """TAU, LUMA, hsv, pal and the hue rotation live in
    shaders/_common.glsl and nowhere else; it compiles on its own (it reads
    no uniform); an edit to it counts as a change to every effect."""
    from hyperspace import glsl
    from hyperspace.render import PATTERNS_GLSL

    shared = glsl.common()
    ctx.program(vertex_shader=glsl.QUAD_VS,
                fragment_shader="#version 330\n" + shared
                + "\nout vec4 f; void main() { f = vec4(hsv(0.1, 1.0, 1.0), luma(pal(0.0, "
                  "vec3(0.5), vec3(0.5), vec3(1.0), vec3(0.0)))); }")
    defs = re.compile(r"(?m)^(?:const\s+\w+\s+(TAU|LUMA)\b|vec3\s+(hsv|hsv2rgb|pal|hue_rotate|rotate_hue)\s*\()")
    # the dream's shader is an effect file, shaders/fx/dream.glsl
    for text in (PATTERNS_GLSL.read_text(), (FX_DIR / "_lib.glsl").read_text(),
                 (FX_DIR / "dream.glsl").read_text()):
        assert not defs.search(text), defs.search(text).group(0)
    assert "_common" in FxState()._scan()
    assert glsl.FALLBACK == shared, "glsl.FALLBACK must be the shipped _common.glsl"
