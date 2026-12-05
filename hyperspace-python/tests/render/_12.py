"""Helpers the field-wire render tests share: wired frames, a renderer rigged
for them, one-pass draws, field textures, the faces' frame."""

from __future__ import annotations

import numpy as np
from support.field_wire import _views
from support.graph_faces import _faces, _fbo, _px

from hyperspace import graph as G
from hyperspace.fx import FxChain, FxState
from hyperspace.view import SHAPE, ShapeState, shape_of
from tools.migration.graphmigrate import wired_wiring

W, H = 64, 48
FW, FH = 320, 200


def wired(*pairs, nodes=("rings", "displace")):
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in nodes],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *({"from": a, "to": b} for a, b in pairs)]}


BASIC = wired(("scene", "displace.1.image"), ("rings.1", "displace.1.field"),
              ("displace.1", "output.1.image"), ("rings.1", "output.2.image"))

ON = {"rings": {"on": True}, "displace": {"on": True, "mix": 1.0, "amount": 0.1}}


def spec_of(section):
    return G.read_graph(section, effects=set(FxState().specs))


def rig(ctx, section, values):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = spec_of(section)
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    for name, v in values.items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
    return r


def draw_rig(ctx, r, n=2):
    vs = _views(ctx, n)
    r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]


def shots(ctx, section, values):
    """Output 1 drawn twice, Displace's Amount 0 then 0.15."""
    from hyperspace.render import Renderer

    out = []
    for amount in (0.0, 0.15):
        r = Renderer(ctx)
        r.ghost_of("hands.1").state.on = False
        spec = spec_of(section)
        assert not spec.notes, spec.notes
        r.wiring = spec.wiring()
        for name, v in values.items():
            r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
        r.fx.state.values["displace.1"].update(on=True, amount=amount)
        vs = _views(ctx, 1)
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0)
        assert ctx.error == "GL_NO_ERROR"
        out.append(_px(vs[0].target).astype(int))
    return out


def one_pass(ctx, name, values, picture=None, dtype="f4", field=None):
    name = name if "." in name else f"{name}.1"
    st = FxState()
    st.values[name].update(on=True, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, (picture if picture is not None
                                  else np.zeros((H, W, 4), np.uint8)).tobytes())
    tex = ctx.texture((W, H), 4, dtype=dtype)
    out = ctx.framebuffer(color_attachments=[tex])
    chain.run_one(name, src, out, 0.0, opaque=1, res=(W, H), field=field)
    assert chain.errors == {} and ctx.error == "GL_NO_ERROR"
    np_t = np.float32 if dtype == "f4" else np.uint8
    got = np.frombuffer(out.read(components=4, dtype=dtype), np_t).reshape(H, W, 4).copy()
    return got, tex


# ---------------------------------------------------------------- knob fields

def knob_wired(*wires, nodes=("line", "wave")):
    """A wired frame: shape into the scene, `nodes` declared, `wires` (pairs,
    or dicts with a depth)."""
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in nodes],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *(w if isinstance(w, dict) else {"from": w[0], "to": w[1]} for w in wires)]}


def render_knob(ctx, section, values):
    from hyperspace.outputs import Switches, View
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.wiring = spec_of(section).wiring()
    for name, v in values.items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update(on=True, **v)
    vs = [View(Switches(), (160, 120), target=_fbo(ctx, 160, 120))]
    r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return _px(vs[0].target).astype(int)


def pictures(ctx):
    rng = np.random.default_rng(5)
    a = rng.integers(0, 256, (H, W, 4), dtype=np.uint8)
    a[..., 3] = 255
    return ctx.texture((W, H), 4, a.tobytes())


def field_tex(ctx, values: np.ndarray):
    """A scalar field texture (H, W) of `values`."""
    f = np.zeros((H, W, 4), np.float32)
    f[..., 0] = values
    return ctx.texture((W, H), 4, f.tobytes(), dtype="f4")


def draw_knob(ctx, name, src, t=0.4, knobs=None, **values) -> np.ndarray:
    name = name if "." in name else f"{name}.1"
    st = FxState()
    st.values[name].update(on=True, mix=1.0, **values)
    chain = FxChain(ctx, st)
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    chain.run_one(name, src, out, t, opaque=1, knobs=knobs)
    assert not chain.errors, chain.errors
    got = np.frombuffer(out.read(components=4), np.uint8).reshape(H, W, 4).copy()
    out.release()
    chain.release()
    return got


# ---------------------------------------------------------------- the faces

def faces_run(*names):
    """The faces' run as the wiring holds it: `pattern -> names... -> shape.faces`."""
    chain = ["pattern", *names]
    wires = [G.Wire(a, f"{b}.image") for a, b in zip(chain, names)]
    return G.Wiring(wires=(*wires, G.Wire(chain[-1], "shape.1.faces")) if names else ())


def face_frame(ctx, fx: FxState, frames: int = 3, pattern: int = 2, faces: tuple = ()):
    """The frame drawn on the faces, then the renderer."""
    from hyperspace.render import Renderer
    from hyperspace.view import ViewState

    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((FW, FH))])
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(faces_run(*faces))
    s = ViewState(pattern=pattern, nodes={SHAPE: ShapeState(form=10, faces=True, bright=1.3)})
    shape_of(s).ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
    for k in range(frames):
        fbo.use()
        ctx.viewport = (0, 0, FW, FH)
        r.draw(s, FW, FH, t_now=4.0 + k / 30)
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(FH, FW, 4).copy()
    fbo.release()
    return out, r


def _makes_field(name):
    from hyperspace.fx import FIELD, ports
    return ports(FxState().specs[name])[0] == FIELD


FIELD_MAKERS = sorted(n for n in FxState().specs if _makes_field(n))
