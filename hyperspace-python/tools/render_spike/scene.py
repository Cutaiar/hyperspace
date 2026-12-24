"""The one scene every arm draws: a shape's edges and points through the default camera,
a Kaleidoscope over it, into a window; and the app's own renderer drawing it."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

FORM = 15          # the 120-cell in `geometry.SHAPES`: 600 points, 1200 edges
FX = "kaleido.1"


def window(size: tuple[int, int], title: str) -> Any:
    """A 4.1 core window, as the app's are, its context current here."""
    import glfw

    if not glfw.init():
        raise SystemExit("GLFW found no display")
    for hint, v in ((glfw.CONTEXT_VERSION_MAJOR, 4), (glfw.CONTEXT_VERSION_MINOR, 1),
                    (glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE),
                    (glfw.OPENGL_FORWARD_COMPAT, True), (glfw.RESIZABLE, False),
                    (glfw.COCOA_RETINA_FRAMEBUFFER, False)):
        glfw.window_hint(hint, v)
    win = glfw.create_window(*size, title, None, None)
    if not win:
        raise SystemExit("GLFW made no window")
    glfw.make_context_current(win)
    return win


class Scene:
    """The view and effect state, stepped as `app.frame` steps them."""

    def __init__(self, form: int = FORM):
        from hyperspace.fx import FxState
        from hyperspace.view import SHAPE, ViewState

        self.view, self.fx = ViewState(), FxState()
        self.shape = self.view.nodes[SHAPE]
        self.shape.form = form
        self.knobs = self.fx.nodes[FX]
        self.knobs["on"] = True

    def step(self, dt: float) -> None:
        self.view.integrate(dt)

    def renderer(self) -> Any:
        """The app's renderer on the current context, wired shape → scene → effect → output."""
        import moderngl
        from support.graph_wired import wired

        from hyperspace import graph
        from hyperspace.render import Renderer

        r = Renderer(moderngl.create_context(), fx=self.fx)
        r.wiring = graph.read_graph(wired(
            ("shape.1", "scene.geometry"), ("scene", f"{FX}.slot.1.image"),
            (f"{FX}.slot.1", "output.1.image"))).wiring()
        return r

    def draw(self, r: Any, size: tuple[int, int], t: float) -> None:
        """One frame by `renderer`'s `r` into the window, single-sampled as the Rust
        thread's is (the sample count said, as the app says its own)."""
        from hyperspace.outputs import OutputDraw, Switches

        view = OutputDraw(Switches(), size, target=r.ctx.screen, bg_alpha=1.0,
                          viewport=(0, 0, *size), samples=0)
        r.ctx.screen.use()
        r.draw_outputs(self.view, *size, 1.0, [view], t_now=t)
        if view.exc is not None:
            raise view.exc

    def rates(self) -> list[float]:
        """Each plane's turn, radians a second."""
        return self.shape._spin_rates(1.0, None)

    def angle(self) -> float:
        return math.fsum(self.shape.phases)
