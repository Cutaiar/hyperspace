"""Rigs for the ghost tests: a two-hand skeleton set, a tracker stand-in and
the mask of where the ghost covers a frame."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
from fake_hands import hand

from hyperspace.hands import skeleton
from hyperspace.render import Renderer

W, H = 480, 320


def both(left="open", right="fist") -> dict:
    return {"left": skeleton(hand("left", left, (-90.0, 210.0, 0.0))),
            "right": skeleton(hand("right", right, (90.0, 200.0, 10.0)))}


def tracker(skel=None, mode="desktop") -> NS:
    """What the Ghost reads of a HandsIO: the skeletons present, the mode."""
    return NS(skeleton=both() if skel is None else skel, cfg={"mode": mode})


def hand_mask(ctx, src, solid: bool = False) -> np.ndarray:
    """Where the hands cover the frame: the ghost alone over black.
    `solid`: only where they cover it fully (the hands' own alpha 1)."""
    r = Renderer(ctx)
    gh = r.ghost
    gh.state.on, gh.state.alpha, gh.source = True, 1.0, src
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4)])
    fbo.use()
    ctx.viewport = (0, 0, W, H)
    ctx.clear(0.0, 0.0, 0.0, 1.0)
    for k in range(4):
        gh.draw(fbo, (0, 0, W, H), k / 30)
    rgb = np.frombuffer(fbo.read(components=3), dtype=np.uint8).reshape(H, W, 3)[::-1]
    fbo.release()
    if solid:
        a = np.frombuffer(gh._tex.read(), dtype=np.uint8).reshape(H, W, 4)[::-1, :, 3]
        return a == 255
    return rgb.max(axis=2) > 0
