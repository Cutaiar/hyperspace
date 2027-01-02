"""Rigs and helpers the panel batch's tests share: the effect strip driven by the mouse, the FACES
page, the shape's panel in the pane and its body alone, a route's rows, and the Shift-drag
measurements."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

from imgui_bundle import imgui
from support.fx import PageRig
from support.ui_shell import (
    INSTANCES_BODY,
    SHAPE_BODY,
    build_rig,
    deck_of,
    frame,
    give_client,
    page_frame,
    shape_frame,
    with_instances,
)
from ui_driver import Driver

from hyperspace import fx, ui, ui_client, ui_fx, ui_graph, ui_pattern, ui_routing
from hyperspace.app import CONTROL_SIZE
from hyperspace.field import NAMES
from hyperspace.fx import FxState
from hyperspace.paramspec import Widget
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.ui import PAGE_KEYS

# ---- sliders ----


def as_sliders(monkeypatch, *pids: str) -> None:
    """The panel reads `pids` as asking for a slider, whatever the registry says: a slider's own
    behaviour under test on a param the panel ships as a knob."""
    real = ui_client.ParamView.widget.fget
    monkeypatch.setattr(ui_client.ParamView, "widget",
                        property(lambda v: Widget.SLIDER if v.id in pids else real(v)))


# ---- the effect strip ----

STRIP_PAGE = "loadable"     # the pane section whose body the strip rigs replace with a strip


def show_strip(monkeypatch, panel, sel: str) -> str:
    """Effect `sel`'s strip as the body of a section of GRAPH's pane, at the pane's width, as a
    selected effect node's view draws it; that section brought up. Returns its key."""
    monkeypatch.setattr(type(panel), f"_page_{STRIP_PAGE}",
                        lambda self, dt: ui_fx.strip(self, sel))
    panel.go_page(PAGE_KEYS.index(STRIP_PAGE))
    return STRIP_PAGE


@contextmanager
def strip(tmp_path, monkeypatch, sel: str, fx_dir=None):
    """The real panel over a live FxState (the shipped effects, or `fx_dir`'s), effect `sel`'s
    strip in GRAPH's pane (`show_strip`), a Driver recording every control."""
    st = FxState() if fx_dir is None else FxState(fx_dir)
    stand_in = SimpleNamespace(fx=SimpleNamespace(state=st, error=lambda n: ""))
    with build_rig(tmp_path, renderer=stand_in) as r:
        r.panel.desk = False
        st.set_node_counts({})                # every file, once: the effect's params declared
        fx.declare(r.reg, st)
        imgui.get_io().display_size = imgui.ImVec2(1600, 2400)
        page = show_strip(monkeypatch, r.panel, sel)
        d = Driver(step=lambda: frame(r.panel, page))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        yield r, d, st


# ---- the faces pattern's panel ----


class FacesRig(PageRig):
    """PageRig with the faces pattern's panel in its frame, at the pane's width (the control window less
    the rail), and the mode chips' and the links' rects recorded too."""

    def __init__(self, tmp_path, monkeypatch, r=None):
        super().__init__(tmp_path, monkeypatch, r)
        from hyperspace.params import declare_nodes

        declare_nodes(self.reg, "pattern", ["pattern.1"])    # the faces pattern node, its params
        real = imgui.invisible_button

        def rec(label, *a, **k):
            out = real(label, *a, **k)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            self.rects[label.split("##", 1)[-1]] = (lo.x, lo.y, hi.x, hi.y)
            return out
        monkeypatch.setattr(imgui, "invisible_button", rec)
        self.tips: list[str] = []
        real_tip = ui.tooltip
        monkeypatch.setattr(ui, "tooltip", lambda t: (self.tips.append(t), real_tip(t))[1])

    def frame(self) -> None:
        self.rects.clear()
        self.texts.clear()
        self.wrapped.clear()
        ui_client.frame(self.panel)     # first, as `Panel._draw` runs it: what was sent lands
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(ui.PANEL_W, self.size[1]))
        imgui.begin("page", None, imgui.WindowFlags_.no_title_bar | imgui.WindowFlags_.no_move)
        ui_pattern.draw(self.panel, "pattern.1", ())
        imgui.end()
        imgui.end_frame()


@contextmanager
def faces_page(tmp_path, monkeypatch):
    rig = FacesRig(tmp_path, monkeypatch)
    rig.router = Router(rig.reg, Bindings([]))
    rig.deck = give_client(rig.panel, rig.reg, control=rig.panel.control, router=rig.router,
                           view=rig.panel.view, renderer=rig.panel.renderer)[0].deck
    rig.reg["shape.1.faces"].set(True)
    try:
        yield rig
    finally:
        rig.close()


# ---- the shape's panel in the pane ----

WIDE = (1600, 900)      # the pane beside the canvas
TALL = 2400             # px: a window the shape's panel fits in whole, every section on screen
# kit slider fields the shape's panel draws (`ui_fields.slider`), linear ranges
SLIDERS = ("shape.1.points_alpha", "shape.1.lines_alpha")


@contextmanager
def shape_pane(tmp_path, monkeypatch):
    """The panel with the shape node selected, its panel in GRAPH's pane beside the canvas, the
    window tall enough that every section is on screen, driven by mouse and keys."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(WIDE[0], TALL)
        d = Driver(step=lambda: shape_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        ui_graph._state(r.panel)["side_w"] = ui_graph.SIDE_W
        d.run(d.wait(4))
        yield r, d


# ---- the shape's panel and a route's rows, for the Shift drag ----

DX = 120.0     # px the mouse travels in each drag


@contextmanager
def shape_page(tmp_path, monkeypatch):
    """The shape's panel's sections alone at the control window's width, tall enough that every
    section is on screen."""
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], TALL)
        d = Driver(step=lambda: page_frame(r.panel, SHAPE_BODY))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d


@contextmanager
def copies_page(tmp_path, monkeypatch):
    """The instancing node's panel alone (the frame copies the shape through
    `instances.1`, `with_instances`) at the control window's width, tall
    enough that every row is on screen, 12 fcc copies so the perspective
    slider shows."""
    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], TALL)
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.layout"].set(NAMES.index("fcc"))
        d = Driver(step=lambda: page_frame(r.panel, INSTANCES_BODY))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d


def shift(down: bool):
    imgui.get_io().add_key_event(imgui.Key.mod_shift, down)
    yield


def drag(d: Driver, pid: str, dx: float, *, held: bool = False, frames: int = 8):
    """Press at the control's centre, move `dx` px along it over `frames`, release, with Shift
    held throughout when `held`."""
    x, y = d.centre(pid)
    if held:
        yield from shift(True)
    yield from d.move((x, y))
    yield from d.press(True)
    yield from d.move((x + dx, y), frames)
    yield from d.press(False)
    if held:
        yield from shift(False)
    yield from d.park()


def plain_and_fine(d, pid: str, read, reset) -> tuple[float, float]:
    """The value's change under a plain drag and under a Shift drag of the same `DX`, each from
    the press (a plain press jumps to the mouse)."""
    reset()
    d.run(d.wait(1))
    x, y = d.centre(pid)
    d.run(d.move((x, y)), d.press(True))
    at_press = read()                       # a plain press lands where the mouse is
    d.run(d.move((x + DX, y), 8), d.press(False), d.park())
    plain = read() - at_press
    reset()
    d.run(d.wait(1))
    before = read()
    d.run(drag(d, pid, DX, held=True))
    return plain, read() - before


def rows_frame(r, rows):
    """One frame of a route's rows, as GRAPH's side pane draws them, wide."""
    imgui.new_frame()
    ui_client.frame(r.panel)
    r.panel._fine_frame()
    imgui.set_next_window_pos(imgui.ImVec2(10, 10))
    imgui.set_next_window_size(imgui.ImVec2(900, 300))
    imgui.begin("rows")
    ui_graph.route_rows(r.panel, rows)
    imgui.end()
    imgui.end_frame()


@contextmanager
def route_page(tmp_path, monkeypatch):
    """A rig with one lane push on shape.1.bright (rest 0.4) and its rows drawn."""
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        b = r.router.table.add(Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2, rest=0.4))
        d = Driver(step=lambda: rows_frame(r, [b]))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d, b


def open_set_up(r, b) -> None:
    """Route `b`'s folded set-up, open."""
    ui_routing._state(r.panel).setdefault("set_up", {})[(b.source, b.target)] = False


@contextmanager
def raw_slider_page(tmp_path, monkeypatch):
    """A rig drawing two `Panel._raw_slider`s over values of their own: "depth", and "dur",
    logarithmic."""
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        held = SimpleNamespace(value=0.2, ms=200.0)

        def step():
            imgui.new_frame()
            ui_client.frame(r.panel)
            r.panel._fine_frame()
            imgui.set_next_window_pos(imgui.ImVec2(10, 10))
            imgui.set_next_window_size(imgui.ImVec2(900, 300))
            imgui.begin("raw")
            held.value = r.panel._raw_slider("depth", held.value, -1.0, 1.0, "%+.2f", "Depth")[1]
            held.ms = r.panel._raw_slider("dur", held.ms, 50.0, 5000.0, "%.0f ms", "Time", 160, True)[1]
            imgui.end()
            imgui.end_frame()
        d = Driver(step=step)
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d, held


def turned(d, key, read, reset, dy=-40):
    """How far a Shift drag and a plain drag up a raw knob turn it, `dy` px."""
    out = []
    for held in (True, False):
        reset()
        d.run(d.wait(1), d.reveal(key))
        before = read()
        x, y = d.centre(key)
        d.run(d.move((x, y)), shift(held), d.press(True), d.wait(1), d.move((x, y + dy), 8),
              d.press(False), shift(False), d.park())
        out.append(read() - before)
    return out


def fine_and_plain(d, key, read, reset, dx=DX):
    """How far a Shift drag and a plain drag of `dx` move a raw slider, each read from the press
    (a plain press lands where the mouse is)."""
    reset()
    d.run(d.reveal(key))
    x, y = d.centre(key)
    d.run(d.move((x, y)), d.press(True))
    at_press = read()
    d.run(d.move((x + dx, y), 8), d.press(False), d.park())
    plain = read() - at_press
    reset()
    d.run(d.wait(1))
    before = read()
    d.run(drag(d, key, dx, held=True))
    return read() - before, plain


# ---- a modulated param ----


def hold(reg, offsets: dict):
    """One frame of a source riding those params, as the router would."""
    for pid, u in offsets.items():
        reg[pid].modulate(u)
    reg.apply()


def rows(panel) -> None:
    """One frame of the route rows as GRAPH's side pane draws them, the panel's ghost count
    started afresh as `Panel.draw` does."""
    panel.ghosts = 0
    imgui.new_frame()
    imgui.begin("rows")
    ui_graph.route_rows(panel, deck_of(panel).router.table.routes())
    imgui.end()
    imgui.end_frame()

