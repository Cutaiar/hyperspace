"""Helpers the fx tests share with other test modules."""

from types import SimpleNamespace

from hyperspace.fx import FxState
from support.analyzer import engine
from support.local_client import local_client
from support.wire import settled


class PageRig:
    """A page's body over a real Panel in a headless imgui context, with the
    mouse: `rects` holds every button's screen rect from the last frame. A
    subclass names the body (`body`), or draws its own `frame`."""

    def __init__(self, tmp_path, monkeypatch, r=None):
        from imgui_bundle import imgui, implot

        from hyperspace import ui_fx
        from hyperspace.app import CONTROL_SIZE
        from hyperspace.control import Control
        from hyperspace.library import Library
        from hyperspace.params import build_registry
        from hyperspace.ui import Panel, apply_style, load_fonts
        from hyperspace.view import ViewState

        self.imgui, self.ui_fx, self.size = imgui, ui_fx, CONTROL_SIZE
        self.ictx = imgui.create_context()
        self.pctx = implot.create_context()
        self._implot = implot
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(*CONTROL_SIZE)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        apply_style()
        load_fonts()
        if r is None:                    # a bare rig; `r` is support.undo.boot's, with an Undo
            audio, _ = engine()
            control = Control(audio)
            self.st = FxState()
            lib = Library(tmp_path, period=0.0)
            view = ViewState()
            self.reg = build_registry(view, control, audio, lib.meta_state, fx=self.st)
            lib.attach(self.reg)
            self.panel = Panel(control, audio, bank=lib.meta_state, registry=self.reg, library=lib)
            local_client(self.panel)
            self.panel.view = view
        else:
            self.st, self.reg = r.fx, r.reg
            r.audio.__dict__.update(mode="", error="", label="", sr=48000.0)
            self.panel = Panel(r.control, r.audio, bank=r.lib.meta_state, registry=r.reg, library=r.lib)
            local_client(self.panel)
            self.panel.view = r.view
        self.panel.renderer = SimpleNamespace(fx=SimpleNamespace(state=self.st,
                                                                 error=lambda n: ""))
        self.rects: dict[str, tuple[float, float, float, float]] = {}
        self.texts: list[str] = []       # every text_colored line of the last frame
        self.colors: dict[str, tuple] = {}   # …and the colour each was drawn in
        self.wrapped: list[str] = []     # every text_wrapped line of the last frame
        self.disabled: dict[str, int] = {}   # item id → begin_disabled depth it was drawn at
        self.veils: list[tuple[float, float, float, float]] = []   # ui_fx._dim's rects
        depth = [0]

        def item(fn):
            real = getattr(imgui, fn)

            def rec(label, *a, **k):
                out = real(label, *a, **k)
                lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
                key = label.split("##", 1)[-1]
                self.rects[key] = (lo.x, lo.y, hi.x, hi.y)
                self.disabled[key] = depth[0]
                return out
            monkeypatch.setattr(imgui, fn, rec)
        # (an invisible_button too: a check on the kit is one, ui_fields.inline_check)
        for fn in ("button", "checkbox", "slider_float", "slider_int", "combo", "invisible_button"):
            item(fn)
        real_text, real_begin, real_end = (imgui.text_colored, imgui.begin_disabled,
                                           imgui.end_disabled)

        def text_colored(col, text):
            self.texts.append(text)
            self.colors[text] = (col.x, col.y, col.z, col.w)
            return real_text(col, text)

        real_wrapped = imgui.text_wrapped

        def text_wrapped(text):
            self.wrapped.append(text)
            return real_wrapped(text)
        monkeypatch.setattr(imgui, "text_wrapped", text_wrapped)
        self.plain: list[str] = []       # every text_disabled line of the last frame
        real_plain = imgui.text_disabled

        def text_disabled(text):
            self.plain.append(text)
            return real_plain(text)
        monkeypatch.setattr(imgui, "text_disabled", text_disabled)

        def begin_disabled(*a, **k):
            self._stack.append(bool(a[0] if a else k.get("disabled", True)))
            depth[0] = sum(self._stack)
            return real_begin(*a, **k)

        def end_disabled():
            self._stack.pop()
            depth[0] = sum(self._stack)
            return real_end()
        self._stack: list[bool] = []
        monkeypatch.setattr(imgui, "text_colored", text_colored)
        monkeypatch.setattr(imgui, "begin_disabled", begin_disabled)
        monkeypatch.setattr(imgui, "end_disabled", end_disabled)
        real_dim = getattr(ui_fx, "_dim", None)
        if real_dim is not None:

            def dim(lo, hi):
                self.veils.append((lo.x, lo.y, hi.x, hi.y))
                return real_dim(lo, hi)
            monkeypatch.setattr(ui_fx, "_dim", dim)

    def frame(self) -> None:
        settled(self.panel, self._frame)

    def _frame(self) -> None:
        imgui = self.imgui
        self.rects.clear()
        self.texts.clear()
        self.colors.clear()
        self.wrapped.clear()
        self.plain.clear()
        self.disabled.clear()
        self.veils.clear()
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(*self.size))
        imgui.begin("page", None, imgui.WindowFlags_.no_title_bar | imgui.WindowFlags_.no_move)
        self.body(self.panel, 1 / 60)
        imgui.end()
        imgui.end_frame()

    def body(self, panel, dt: float) -> None:
        raise NotImplementedError

    def click(self, item: str, at: float = 0.5) -> None:
        """A left click on the button whose id is `item`, `at` of the way
        along it: the mouse moves there, presses, releases, and leaves."""
        io = self.imgui.get_io()
        self.frame()
        x0, y0, x1, y1 = self.rects[item]
        io.add_mouse_pos_event(x0 + (x1 - x0) * at, (y0 + y1) / 2)
        self.frame()
        io.add_mouse_button_event(0, True)
        self.frame()
        io.add_mouse_button_event(0, False)
        self.frame()
        io.add_mouse_pos_event(-1.0, -1.0)
        self.frame()

    def drag(self, src: str, dst: str, dst_at: float = 0.5, release: bool = True) -> None:
        """Press on the item `src`, drag it — past imgui's drag threshold,
        a few frames of travel — to `dst_at` of the way along the item
        `dst`, and (with `release`) let go there."""
        io = self.imgui.get_io()
        self.frame()
        x0, y0, x1, y1 = self.rects[src]
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        io.add_mouse_pos_event(x, y)
        self.frame()
        io.add_mouse_button_event(0, True)
        self.frame()
        for k in range(1, 6):
            io.add_mouse_pos_event(x + 4 * k, y - 2 * k)
            self.frame()
        x0, y0, x1, y1 = self.rects[dst]
        io.add_mouse_pos_event(x0 + (x1 - x0) * dst_at, (y0 + y1) / 2)
        self.frame()
        self.frame()
        if release:
            self.release()

    def release(self) -> None:
        """Let go of the mouse button where it is, and take the mouse away."""
        io = self.imgui.get_io()
        io.add_mouse_button_event(0, False)
        self.frame()
        self.frame()
        io.add_mouse_pos_event(-1.0, -1.0)
        self.frame()

    def pick(self, item: str, index: int) -> None:
        """Choose entry `index` of the combo whose id is `item`, with the
        mouse: a click opens its list (under it, with the popup's padding),
        a second click lands on the entry."""
        imgui = self.imgui
        io, style = imgui.get_io(), imgui.get_style()
        self.click(item)
        x0, _, x1, y1 = self.rects[item]
        line = imgui.get_text_line_height_with_spacing()
        io.add_mouse_pos_event((x0 + x1) / 2, y1 + style.window_padding.y + (index + 0.5) * line)
        self.frame()
        io.add_mouse_button_event(0, True)
        self.frame()
        io.add_mouse_button_event(0, False)
        self.frame()
        io.add_mouse_pos_event(-1.0, -1.0)
        self.frame()

    def close(self) -> None:
        self._implot.destroy_context(self.pctx)
        self.imgui.destroy_context(self.ictx)
