#!/usr/bin/env python3
"""A hands node's ghost block with every line showing, as a PNG.

Not the app and not the camera: a **hidden** GLFW window at the control
window's size with the panel drawn over the headless rig the panel's tests
use (`tests/support/ui_shell.build_rig`), on a fresh temp home of its own.
Hands node ``hands.1`` is selected on GRAPH, so the side pane shows its
block (`hands.panel.ghost_node`). The node is on in its longest style, the
tracker's mode is screentop (the "unmeasured" note) and the ghost reports
an error: every line the block can draw. The second picture is a crop
round the block; the third has its "! more ▸" notes open.

  uv run python tools/ghost_row_shots.py [name] [--out DIR]
      → DIR/<name>.png, <name>-crop.png, <name>-more.png  (default ghost-row
        in docs/plans/assets/21-outputs-and-the-hands)
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
os.environ["HYPERSPACE_HOME"] = tempfile.mkdtemp(prefix="hyperspace-ghost-")
# pyGLFW and imgui_bundle each ship a libglfw; loading both trips ObjC class
# collisions on macOS. Point pyGLFW at imgui_bundle's copy before it loads.
if "PYGLFW_LIBRARY" not in os.environ:
    _spec = importlib.util.find_spec("imgui_bundle")
    if _spec and _spec.origin:
        _dylib = Path(_spec.origin).parent / "libglfw.3.dylib"
        if _dylib.exists():
            os.environ["PYGLFW_LIBRARY"] = str(_dylib)
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

import glfw
import numpy as np
from imgui_bundle import imgui
from imgui_bundle.python_backends.glfw_backend import GlfwRenderer
from OpenGL import GL
from PIL import Image
from support.ui_shell import build_rig
from ui_driver import Driver

from hyperspace.app import CONTROL_SIZE
from hyperspace.ui import PAGE_KEYS

OUT = ROOT / "docs" / "plans" / "assets" / "21-outputs-and-the-hands"
NODE = "hands.1"
SELECT = f"render:{NODE}"
ERROR = "ghost tethers: OSError: cannot open resource"
CROP_PAD = 16       # px of panel kept round the block in the crop


def _window():
    if not glfw.init():
        raise SystemExit("GLFW failed to initialise (no display?)")
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
    glfw.window_hint(glfw.VISIBLE, False)             # never shown
    win = glfw.create_window(*CONTROL_SIZE, "ghost row shot", None, None)
    if not win:
        glfw.terminate()
        raise SystemExit("could not create the hidden window")
    glfw.make_context_current(win)
    return win


def main(name: str, out: Path) -> None:
    win = _window()
    d = Driver()
    d.record()                                  # each control's rect, by its id
    try:
        with build_rig(Path(tempfile.mkdtemp())) as r:
            impl = GlfwRenderer(win)
            panel = r.panel
            panel.desk = False
            r.deck.renderer = SimpleNamespace(made_ghosts=lambda: {NODE: SimpleNamespace(error=ERROR)})
            panel.hands.cfg["mode"] = "screentop"
            style = r.reg[f"{NODE}.style"]
            r.reg[f"{NODE}.on"].set(True)
            style.set(max(range(len(style.names)), key=lambda k: len(style.names[k])))
            panel.go_page(PAGE_KEYS.index("graph"))

            def draw() -> None:
                glfw.poll_events()
                impl.process_inputs()
                imgui.new_frame()
                GL.glClearColor(0.0, 0.0, 0.0, 1.0)
                GL.glClear(GL.GL_COLOR_BUFFER_BIT)
                panel.draw(1 / 60, 60.0)
                imgui.render()
                impl.render(imgui.get_draw_data())
                GL.glFinish()
            d.step = draw

            for _ in range(8):                  # selecting a node takes a frame of its own
                if panel.graph_selected != SELECT:
                    panel.select_graph_node(SELECT)
                draw()
            if panel.graph_selected != SELECT:
                raise SystemExit(f"{SELECT} would not select: is it in the rig's graph?")
            d.run(d.wait(4))
            block = [d.rect(f"{NODE}.{k}") for k in ("on", "more", "style", "material", "draw")
                     if f"{NODE}.{k}" in d.rects]
            _shoot(win, out, name, block)
            d.run(d.click(f"{NODE}.more"), d.park(), d.wait(4))
            _shoot(win, out, f"{name}-more")
            impl.shutdown()
    finally:
        glfw.terminate()


def _shoot(win, out: Path, stem: str, block=None) -> None:
    w, h = glfw.get_framebuffer_size(win)
    raw = GL.glReadPixels(0, 0, w, h, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
    px = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)[::-1]
    if not px.any():
        raise SystemExit("the hidden window read back black: no picture on this machine")
    out.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(px)
    img.save(out / f"{stem}.png", optimize=True)
    print(f"wrote {out / f'{stem}.png'}: framebuffer {w}×{h}")
    if block:
        s = w / CONTROL_SIZE[0]                 # screen px to framebuffer px
        x0 = min(b[0] for b in block) - CROP_PAD
        y0 = min(b[1] for b in block) - CROP_PAD
        y1 = max(b[3] for b in block) + CROP_PAD
        box = (max(int(x0 * s), 0), max(int(y0 * s), 0), w, min(int(y1 * s), h))
        img.crop(box).save(out / f"{stem}-crop.png", optimize=True)
        print(f"wrote {out / f'{stem}-crop.png'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("name", nargs="?", default="ghost-row")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    main(a.name, a.out)
