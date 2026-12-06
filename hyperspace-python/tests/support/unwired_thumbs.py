from hyperspace import graphview, render
from support.thumbnails import SIZE, S, _views, _wire  # noqa: F401

UNWIRED = graphview.UNWIRED_PIC


def _renderer(ctx, extra=()):
    """The scene through kaleido to output 1; `wave` fed by the scene and
    feeding nothing, `acid` fed by nothing: both unreached."""
    r = render.Renderer(ctx)
    # (the thumbnails' clock held still: on the wall clock, a frame slower than
    # `THUMB_DROP_S` — a loaded CI runner compiling six effects — drops the
    # names it just made at the frame's end, and the counts here go wrong)
    r.thumbs.clock = lambda: 0.0
    r.ghost_of("hands.1").state.on = False
    for n in ("kaleido", "wave", "acid", *extra):
        r.fx.state.values[n if "." in n else f"{n}.1"].update(on=True, mix=1.0)
    assert not r.fx.compile_all()
    r.wiring = _wire(("shape.1", "scene.geometry"), ("scene", "kaleido.1.slot.1.image"),
                     ("kaleido.1.slot.1", "output.1.image"), ("scene", "wave.1.slot.1.image"),
                     nodes=({"kind": "effect", "file": "kaleido"},
                            {"kind": "effect", "file": "wave"},
                            {"kind": "effect", "file": "acid"},
                            *({"kind": "effect", "file": n} for n in extra)))
    return r
