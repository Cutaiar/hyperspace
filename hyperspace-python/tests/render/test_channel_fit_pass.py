"""A channel nothing keys is drawn by the plain fit pass, byte for byte."""

from __future__ import annotations

import numpy as np
import pytest
from support.black_is_clear import Still, _media, _renderer

moderngl = pytest.importorskip("moderngl")

W, H = 16, 8

# the plain fit pass, word for word: a channel nothing
# keys must be its bytes (every saved look, every golden)
FIT_BEFORE = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform vec2 u_scale;      // frame uv → picture uv, about the centre (fit_scale)
uniform int u_flip;        // the texture's first row is the picture's top (an upload)
uniform float u_alpha;
out vec4 f_color;
void main() {
    vec2 uv = 0.5 + (v_uv - 0.5) * u_scale;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) {
        f_color = vec4(0.0);
        return;
    }
    if (u_flip != 0) uv.y = 1.0 - uv.y;
    vec4 c = texture(u_src, uv);
    f_color = vec4(c.rgb * c.a, c.a) * u_alpha;
}
"""






def _fit(r, size=(W, H), alpha=1.0, key=None) -> np.ndarray:
    """Channel a fitted (stretch) at `size`, read back rows top first, as ints."""
    r._media_frame_now().clear()
    tex = r._media_fit("a", size, alpha, key=key)
    assert r.ctx.error == "GL_NO_ERROR"
    raw = np.frombuffer(tex.read(), np.uint8).reshape(size[1], size[0], 4)
    return raw[::-1].astype(int)




def test_a_channel_nothing_keys_is_the_plain_pass_byte_for_byte(ctx):
    """No key: exactly what the plain pass
    wrote, on a random still with its own alpha, at an opacity, in each fit."""
    from hyperspace.glsl import QUAD_VS
    from hyperspace.media_tex import fit_scale

    rng = np.random.default_rng(66)
    m = _media(a=Still(rng.integers(0, 256, (23, 37, 4), dtype=np.uint8)))
    r = _renderer(ctx, m)
    prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=FIT_BEFORE)
    vao = ctx.vertex_array(prog, [])
    size = (48, 40)
    out = ctx.texture(size, 4)
    fbo = ctx.framebuffer(color_attachments=[out])
    for fit in range(3):
        for alpha in (1.0, 0.37):
            m.channels["a"].fit = fit
            got = _fit(r, size, alpha)
            src = r.media_texture("a")
            fbo.use()
            ctx.viewport = (0, 0, *size)
            ctx.disable(moderngl.BLEND)
            src.use(location=0)
            prog["u_src"].value = 0
            prog["u_scale"].value = fit_scale(fit, tuple(src.size), size)
            prog["u_flip"].value = 1
            prog["u_alpha"].value = alpha
            vao.render(moderngl.TRIANGLES, vertices=3)
            ctx.enable(moderngl.BLEND)
            before = np.frombuffer(out.read(), np.uint8).reshape(size[1], size[0], 4)[::-1]
            assert (got == before.astype(int)).all(), (fit, alpha)
