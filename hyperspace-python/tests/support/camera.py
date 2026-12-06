"""Camera test helpers: the golden views and the scene draws on a plain
framebuffer."""

import json
from pathlib import Path

import numpy as np

from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from support.faces_view import COPIES, COPIES_FIELDS, copies_of
from support.turns import turned

GOLDEN = Path(__file__).resolve().parent.parent / "golden" / "geometry"


def golden_views() -> list[dict]:
    """The three view configurations the traces were taken at, and
    their viewport (each trace holds the same three)."""
    seen: dict[str, dict] = {}
    for path in sorted(GOLDEN.glob("*.json")):
        d = json.loads(path.read_text())
        for v in d["views"]:
            key = json.dumps([v["ang"], v["yaw"], v["pitch"]])
            seen.setdefault(key, {"ang": v["ang"], "yaw": v["yaw"], "pitch": v["pitch"],
                                  "size": (d["viewport"]["width"], d["viewport"]["height"])})
    return list(seen.values())


def _view(**kw) -> ViewState:
    """The 5-cell's points at the first golden view; `kw` its copies' fields
    (an instancing node's, `copies_of`: `count`, `fit` …), or the deck's or
    its shape's (`ShapeState`'s, its placement among them)."""
    v = golden_views()[0]
    s = ViewState(nodes={SHAPE: ShapeState.at(form=0, ang=list(v["ang"]), yaw=v["yaw"],
                                              pitch=v["pitch"], faces=False, lines=False,
                                              points=True)})
    shape = shape_of(s)
    for k, val in turned(kw).items():
        if k in COPIES_FIELDS:
            setattr(copies_of(s), k, val)
        else:
            setattr(shape if hasattr(shape, k) else s, k, val)
    return s


def _draw(ctx, s, w=600, h=400, depth=False, t=0.0):
    """One `draw_shape` of `s`'s copies (its instancing node's, `COPIES`;
    one copy with none) into a plain framebuffer, with or without a depth
    texture: (RGBA as ints, top row first; the depth, top row first, or None)."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    tex = ctx.texture((w, h), 4)
    dep = ctx.depth_texture((w, h)) if depth else None
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=dep)
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    try:
        r.draw_shape(s, w, h, t_now=t, copies=s.nodes.get(COPIES))
        img = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(h, w, 4)[::-1]
        z = None
        if dep is not None:
            z = np.frombuffer(dep.read(), dtype=np.float32).reshape(h, w)[::-1]
        assert ctx.error == "GL_NO_ERROR"
        return img.astype(int), (None if z is None else z.copy())
    finally:
        for res in (fbo, tex, dep):
            if res is not None:
                res.release()


def _rows(ctx, monkeypatch, s, **draw_kw):
    """One draw of `s`, and what it uploaded: the edges' and the points'
    vertex rows (edges: column 8 the width at scale 1, 9 the alpha; points:
    5 the radius at scale 1), the copies' rows (centre, scale, alpha), and
    the stroke-scale uniform the line and point programs were drawn with
    (1 world space: × the copy's scale in the shader; 0 screen space)."""
    from hyperspace.render import Renderer

    seen = {}
    real = Renderer.draw_shape

    def spy(self, *a, **k):
        real(self, *a, **k)
        seen["lines"] = np.frombuffer(self._lbuf.read(), dtype="f4").reshape(-1, 13).copy()
        seen["points"] = np.frombuffer(self._pbuf.read(), dtype="f4").reshape(-1, 10).copy()
        seen["copies"] = np.frombuffer(self._ibuf.read(), dtype="f4").reshape(-1, 4).copy()
        seen["wscale"] = (self._lines["u_wscale"].value, self._points["u_wscale"].value)
        seen["model"] = np.frombuffer(self._scene_mats[1], dtype="f4").reshape(4, 4).T.copy()

    monkeypatch.setattr(Renderer, "draw_shape", spy)
    try:
        _draw(ctx, s, **draw_kw)
    finally:
        monkeypatch.setattr(Renderer, "draw_shape", real)
    return seen
