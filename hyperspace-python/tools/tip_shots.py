"""Render the structured tooltip cards to a PNG on a standalone GL context —
what they look like, off the Mac's window server. For iterating on the card
layout where no window server can run.

    .venv/bin/python tools/tip_shots.py out.png
"""

import sys

import numpy as np
from imgui_bundle import imgui

from hyperspace import ui

W, H = 760, 1000

def shoot(tips, out):
    import moderngl
    from imgui_bundle.python_backends.opengl_backend_programmable import (
        ProgrammablePipelineRenderer,
    )
    gl = moderngl.create_context(standalone=True)
    ictx = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(W, H)
    io.display_framebuffer_scale = imgui.ImVec2(1, 1)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    ui.apply_style()
    ui.load_fonts()
    screen = gl.framebuffer(color_attachments=[gl.texture((W, H), 4)])
    impl = ProgrammablePipelineRenderer()
    def frame():
        imgui.new_frame()
        x, y = 20.0, 20.0
        style = imgui.get_style()
        for i, tip in enumerate(tips):
            cx = x + (i % 2) * 320
            cy = y + (i // 2) * 300
            imgui.set_next_window_pos(imgui.ImVec2(cx, cy))
            imgui.push_style_color(imgui.Col_.window_bg, imgui.get_style_color_vec4(imgui.Col_.popup_bg))
            imgui.push_style_var(imgui.StyleVar_.window_rounding, style.popup_rounding)
            imgui.push_style_var(imgui.StyleVar_.window_border_size, 1.0)
            imgui.begin(f"##tip{i}", None, imgui.WindowFlags_.no_decoration
                        | imgui.WindowFlags_.always_auto_resize)
            ui.draw_tip(tip)
            imgui.end()
            imgui.pop_style_var(2)
            imgui.pop_style_color()
        imgui.render()
    frame()          # the measuring pass: auto-resize learns each card's height
    imgui.end_frame()
    frame()          # the pass that is shot
    dd = imgui.get_draw_data()
    screen.use()
    screen.clear(0.08, 0.08, 0.09, 1)
    impl.render(dd)
    tex = screen.color_attachments[0]
    data = np.frombuffer(tex.read(), np.uint8).reshape(H, W, 4)[::-1]
    from PIL import Image
    Image.fromarray(data).save(out)
    impl.shutdown()
    imgui.destroy_context(ictx)
    gl.release()
    print(out)


def pin_tip():
    return ui.Tip(
        eyebrow="output · trigger",
        title="note:1:51",
        facts=(ui.Fact("reading", "not live", "warn"),
               ui.Fact("connected", "1 cable")),
    )


def cable():
    return ui.Tip(
        eyebrow="value · cable",
        route=ui.Route("key", "shape"),
        lines=("key out → shape form",),
        facts=(ui.Fact("reading", "0.50", "live"),
               ui.Fact("depth", "+0.30")))


def dormant():
    return ui.Tip(
        eyebrow="value · cable",
        route=ui.Route("key", "shape", ui.CAUTION),
        lines=("key out → shape form",),
        facts=(ui.Fact("reading", "dormant", "warn"),))


def bundle():
    rows = tuple(f"out → shape.1.{p}" for p in ("form", "depth", "hue", "spin"))
    return ui.Tip(
        eyebrow="bundle · 4 cables",
        route=ui.Route("key", "shape"),
        lines=rows,
        facts=(ui.Fact("reading", "0.50", "live"),))


def group():
    return ui.Tip(
        eyebrow="group",
        title="keys",
        lines=("3 nodes: key, key 2, sequencer", "from patch drivers",
               "K1 → shape.1.form", "M1 → shape.1.depth"),
        actions=(ui.Action("-", "folds it"),))


def decklike():
    return ui.Tip(
        eyebrow="input · value",
        title="shape.1.form",
        summary="How far the route pushes the param, and nothing else, on one line of prose.",
        lines=("set by desk keys (collapsed: + shows it)",),
        facts=(ui.Fact("reading", "not live", "warn"),
               ui.Fact("connected", "2 cables")),
        actions=(ui.Action("/", "disclose fully"),))


def longnames():
    return ui.Tip(
        eyebrow="trigger · cable",
        route=ui.Route("the step sequencer", "shape of things"),
        lines=("the step sequencer beat → shape of things form",),
        facts=(ui.Fact("reading", "not live", "warn"),))


def crowded():
    rows = tuple(f"out → shape.1.p{i}" for i in range(10)) + ("+ 2 more",)
    return ui.Tip(
        eyebrow="bundle · 12 cables",
        route=ui.Route("key", "shape", ui.CAUTION),
        lines=rows,
        facts=(ui.Fact("reading", "dormant", "warn"),))


def errorcard():
    return ui.Tip(
        eyebrow="compile error",
        title="acid",
        lines=("pass 2: 'bright' is not a param of acid — the closest is 'brightness'",))


def longsummary():
    return ui.Tip(
        eyebrow="input · value",
        title="shape.1.fractalization.iterations",
        summary=("A longer piece of prose that has to wrap within the card's own measure "
                 "and keep wrapping cleanly at whatever the window hugged, never mid-word "
                 "spilling over the edge."),
        facts=(ui.Fact("reading", "0.87", "live"),))


if __name__ == "__main__":
    shoot([pin_tip(), cable(), dormant(), bundle(), group(), decklike()] if "--stress" not in sys.argv else [longnames(), crowded(), errorcard(), longsummary()], sys.argv[1] if len(sys.argv) > 1 else "/tmp/tips.png")
