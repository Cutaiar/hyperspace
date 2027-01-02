"""imgui ids, the ``##<param id>`` a param widget keeps, and ``HYPERSPACE_KIT=0``: every widget on a
view has an id of its own, a param is found by the same id on the kit and off it, and a section that
draws on the kit draws its stock widgets, with the same ids, without it."""

from __future__ import annotations

import shutil
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui, implot
from support.analyzer import engine
from support.fx import PageRig
from support.local_client import local_client
from support.routing import legacy6_routes
from support.ui_pane import WIDE, _only
from support.ui_shell import (
    build_rig,
    deck_of,
    frame,
    give_client,
    instances_frame,
    shape_frame,
    with_instances,
)
from support.wire import settled
from ui_driver import WIDGETS, Driver

from hyperspace import (
    envelope,
    fx,
    lfo,
    routing,
    sequencer,
    tempo,
    ui,
    ui_client,
    ui_env,
    ui_fields,
    ui_graph,
    ui_kit,
    ui_lfo,
    ui_menu,
    ui_pane,
    ui_pattern,
    ui_seq,
    ui_tempo,
)
from hyperspace.app import CONTROL_SIZE
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.patterns import INPUTS, MODES
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.ui import PAGE_KEYS, Panel, apply_style, load_fonts
from hyperspace.view import ViewState
from panel._1 import show_strip
from panel._4 import bank, lfo_frame, lfo_rig, no_repeats, record_ids

# ---- no two widgets on a view share an id ----

PANE_WIDGETS = ("button", "checkbox", "slider_float", "slider_int", "combo", "invisible_button",
                "small_button", "selectable")
ROUTING_WIDGETS = ("button", "checkbox", "slider_float", "slider_int", "combo", "begin_combo",
                   "invisible_button", "arrow_button")
SEQ_WIDGETS = (*WIDGETS, "arrow_button")
LFO_WIDGETS = ("button", "combo", "invisible_button", "arrow_button", "slider_float",
               "slider_int", "checkbox", "small_button")


def _every_pane_body(tmp_path, monkeypatch):
    """Each view in turn, the sections menu open: the bodies reuse their pages' labels, the chips
    and the menu rows share ``##pane.<key>`` and two sections draw preset strips."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        frame(r.panel, "graph")
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        view = ui_graph.view_of(r.panel)
        r.panel.select_graph_node(view.nodes[0].id)
        ids: list[tuple[int, str]] = []
        for fn in PANE_WIDGETS:
            real = getattr(imgui, fn)

            def rec(label, *a, _real=real, **k):
                ids.append((imgui.get_id(label), label))
                return _real(label, *a, **k)
            monkeypatch.setattr(imgui, fn, rec)
        d.run(d.click("pane.sections"), d.park(), d.wait(1))
        for key in ui_pane.KEYS:
            _only(r, key)
            d.run(d.wait(2))
            ids.clear()
            d.step()                        # one frame's ids
            assert ids, key
            try:
                no_repeats(ids)
            except AssertionError as e:
                raise AssertionError((key, str(e))) from None


def _shape_panel(tmp_path, monkeypatch, form):
    """The shape node selected, on a polytope and on a fractal: its panel's sections draw no
    id twice."""
    from hyperspace.geometry import shape_index
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        r.reg["shape.1.form"].set(shape_index(form))
        d = Driver(step=lambda: shape_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        ids: list[tuple[int, str]] = []
        for fn in PANE_WIDGETS:
            real = getattr(imgui, fn)

            def rec(label, *a, _real=real, **k):
                ids.append((imgui.get_id(label), label))
                return _real(label, *a, **k)
            monkeypatch.setattr(imgui, fn, rec)
        d.step()
        assert any("shape.1.rate.XY" in label for _, label in ids)
        no_repeats(ids)


def _instances_panel(tmp_path, monkeypatch):
    """The instancing node selected, every copies row up: its panel draws no id twice."""
    from hyperspace.field import NAMES
    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.layout"].set(NAMES.index("fcc"))
        r.reg["instances.1.motion"].set(1)
        d = Driver(step=lambda: instances_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        ids: list[tuple[int, str]] = []
        for fn in PANE_WIDGETS:
            real = getattr(imgui, fn)

            def rec(label, *a, _real=real, **k):
                ids.append((imgui.get_id(label), label))
                return _real(label, *a, **k)
            monkeypatch.setattr(imgui, fn, rec)
        d.step()
        assert any("instances.1.perspective" in label for _, label in ids)
        no_repeats(ids)


def _rows(panel) -> None:
    """One frame of the route rows as GRAPH's side pane draws them."""
    panel.ghosts = 0
    imgui.new_frame()
    imgui.begin("rows")
    ui_graph.route_rows(panel, deck_of(panel).router.table.routes())
    imgui.end()
    imgui.end_frame()


def _routing_page(tmp_path, monkeypatch):
    """The macro strip and every route row, with a source for each kind of line."""
    with build_rig(tmp_path) as rig:
        panel = rig.panel
        table = Bindings.factory(path=routing.bindings_path(tmp_path))
        table.set_routes(legacy6_routes())
        rig.router = rig.deck.router = router = Router(rig.reg, table)
        router.table.add(Binding("hand:0", "macro.2", "position"))
        router.table.set_macros({
            "macro.1": {"subs": [{"base": "shape.1.depth4"}, {"base": "shape.1.speed"},
                                 {"depth": {"source": "hand:0", "target": "macro.2"}}]},
            "macro.2": {"subs": [{"base": "shape.1.depth4"}]}})
        router.feed("hand", [0.5] * 20)
        router.labels["hand"] = [f"ax{i}" for i in range(12)]
        router.gates["hand"] = [(14, "L ind")]
        ids: list[int] = []
        for fn in ROUTING_WIDGETS:
            real = getattr(imgui, fn)

            def rec(label, *a, _real=real, **k):
                ids.append(imgui.get_id(label))
                return _real(label, *a, **k)
            monkeypatch.setattr(imgui, fn, rec)
        frame(panel, "routing")
        ids.clear()
        frame(panel)
        assert len(ids) > 8 * 1                       # eight knobs (the rows are GRAPH's)
        assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
        ids.clear()
        _rows(panel)
        assert len(ids) > 13 * 4                      # four-plus widgets a row
        assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)


@contextmanager
def _seq_rig(tmp_path):
    ictx = imgui.create_context()
    pctx = implot.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(*CONTROL_SIZE)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    audio, _ = engine()
    control = Control(audio)
    view = ViewState()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(view, control, audio, lib.meta_state)
    clock = tempo.Clock(now=lambda: 0.0)
    lfos = lfo.LFOs(seed=2)
    envs = envelope.Envelopes()
    seq = sequencer.Sequencer()
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    envelope.register(reg, envs, clock)
    sequencer.register(reg, seq, clock)
    lib.attach(reg)
    panel = Panel(control, audio, bank=lib.meta_state, registry=reg, library=lib)
    local_client(panel)
    panel.clock, panel.view, panel.envs, panel.seq = clock, view, envs, seq
    try:
        yield SimpleNamespace(panel=panel, reg=reg, envs=envs)
    finally:
        implot.destroy_context(pctx)
        imgui.destroy_context(ictx)


def _draw_page(page, panel):
    imgui.new_frame()
    imgui.begin("page")
    page(panel, 1 / 60)
    imgui.end()
    imgui.end_frame()


def _seq_page(tmp_path, monkeypatch, extras):
    """With the five lane envelopes, and with extras up to the cap."""
    with _seq_rig(tmp_path) as rig:
        for _ in range(extras):
            rig.envs.add()
        assert len(rig.envs) == 5 + extras
        for _ in range(2):
            rig.panel.go_page(PAGE_KEYS.index("seq"))
            imgui.new_frame()
            rig.panel.draw(1 / 60, 60.0)
            imgui.end_frame()
        for opened in (None, rig.envs.ids()[-1]):
            ui_env.open_drawer(rig.panel, opened)
            seen = record_ids(monkeypatch, *SEQ_WIDGETS)
            _draw_page(ui_seq.page, rig.panel)
            no_repeats(seen)
            cells = [lb for _, lb in seen if lb.startswith("##seq.") and lb.count(".") == 2
                     and lb.rsplit(".", 1)[1].isdigit() and "head" not in lb]
            assert len(cells) == 40
            assert len([lb for _, lb in seen if lb.endswith(".row")]) == len(rig.envs)
            monkeypatch.undo()


def _tempo_row(tmp_path, monkeypatch, ids):
    """The tempo node's view (the head's block, the bpm slider, nudge) beside an LFO's view (its
    scope and where line), with 4, 16 or a gapped bank: no id built twice."""
    with lfo_rig(tmp_path) as rig:
        bank(rig.lfos, ids)
        rig.lfos.step(1 / 60, 0.5, rig.clock)
        for _ in range(2):
            lfo_frame(rig.panel)

        def drawn(panel, dt):
            ui_tempo.view(panel)
            return ui_lfo.view(panel, f"lfo.{ids[-1]}")
        settled(rig.panel, lambda: (ui_client.frame(rig.panel), _draw_page(drawn, rig.panel)))
        seen = record_ids(monkeypatch, *LFO_WIDGETS)

        def body(panel, dt):
            assert drawn(panel, dt)
        _draw_page(body, rig.panel)
        assert seen
        no_repeats(seen)


def _nudge_popups(tmp_path, monkeypatch):
    """A right-click on either nudge chip, or either bpm step, draws its own menu: no popup id is
    built twice on the tempo node's view, whichever param it stands for."""
    with lfo_rig(tmp_path) as rig:
        popups: list[str] = []
        real = imgui.begin_popup_context_item

        def rec(popup_id=None, *a, **k):
            popups.append(popup_id)
            return real(popup_id, *a, **k)
        monkeypatch.setattr(imgui, "begin_popup_context_item", rec)
        _draw_page(lambda panel, dt: ui_tempo.view(panel), rig.panel)
        assert popups
        assert len(popups) == len(set(popups)), sorted(p for p in popups if popups.count(p) > 1)
        assert len([p for p in popups if p.startswith("##ctx.tempo.nudge.")]) == 2, popups
        assert len([p for p in popups if p.startswith("##ctx.tempo.bpm.")]) == 2, popups


ID_CASES = [
    pytest.param(_every_pane_body, (), id="every pane view"),
    pytest.param(_routing_page, (), id="ROUTING"),
    *(pytest.param(_shape_panel, (form,), id=f"the shape's panel on {form}")
      for form in ("24-cell", "Menger sponge")),
    pytest.param(_instances_panel, (), id="the instancing node's panel"),
    *(pytest.param(_seq_page, (n,), id=f"SEQ with {5 + n} envelopes") for n in (0, 3, 11)),
    *(pytest.param(_tempo_row, (ids,), id=f"the clock and an LFO's view with {name}")
      for name, ids in (("4", [1, 2, 3, 4]), ("16", list(range(1, 17))),
                        ("a gapped bank", [1, 3, 9]))),
    pytest.param(_nudge_popups, (), id="the nudge and bpm step popups"),
]


@pytest.mark.parametrize("run, args", ID_CASES)
def test_no_two_widgets_on_a_view_share_an_id(tmp_path, monkeypatch, run, args):
    run(tmp_path, monkeypatch, *args)


# ---- a param widget keeps its label and its param id ----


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
        settled(self.panel, self._frame)

    def _frame(self) -> None:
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


@pytest.fixture()
def faces(tmp_path, monkeypatch):
    rig = FacesRig(tmp_path, monkeypatch)
    rig.router = Router(rig.reg, Bindings([]))
    rig.deck = give_client(rig.panel, rig.reg, control=rig.panel.control, router=rig.router,
                           view=rig.panel.view, renderer=rig.panel.renderer)[0].deck
    rig.reg["shape.1.faces"].set(True)
    yield rig
    rig.close()


@pytest.mark.parametrize("mode", range(1, len(MODES)), ids=[m.name for m in MODES[1:]])
def test_a_param_widget_keeps_its_label_and_param_id(faces, mode):
    from hyperspace import patterns

    faces.reg["pattern.1.mode"].set(mode)
    faces.frame()
    for k, i in enumerate(INPUTS):
        assert f"pattern.1.mod.{k}" in faces.rects, i.name    # the slider, or SPEED's knob
        if k == patterns.SPEED:        # in the clock row, with no line of its own
            assert f"neutral.pattern.1.mod.{k}" not in faces.rects
            continue
        assert f"neutral.pattern.1.mod.{k}" in faces.rects
        assert patterns.effect(mode, k) in faces.texts, (i.name, patterns.effect(mode, k))
    assert f"inputs · {MODES[mode].name}" in faces.texts


# ---- without the kit ----

HEAD = "vec4 effect(vec2 uv) { return src(uv); }\n"


def _packed_pad(tmp_path, monkeypatch):
    """A pad over keys the strip packs (`sat_lo`, `sat_hi`) is the packed row of sliders it always
    was, never a pad."""
    src = fx.FX_DIR
    dst = tmp_path / "fx"
    dst.mkdir()
    for f in ("_lib.glsl", "prism.glsl"):
        shutil.copy(src / f, dst / f)
    (dst / "packed.glsl").write_text(
        '// @label Packed\n// @pair u_sat_lo u_sat_hi "Saturation"\n'
        'uniform float u_sat_lo; // @param 0 1 0 "Sat lo"\n'
        'uniform float u_sat_hi; // @param 0 1 1 "Sat hi"\n' + HEAD)
    pads = []
    monkeypatch.setattr(ui_fields, "inline_pad", lambda *a, **k: pads.append(a) or {})
    monkeypatch.setattr(ui_kit, "ready", lambda: False)
    st = FxState(dst)
    stand_in = SimpleNamespace(fx=SimpleNamespace(state=st, error=lambda n: ""))
    with build_rig(tmp_path / "home", renderer=stand_in) as r:
        r.panel.desk = False
        st.set_node_counts({})                # every file, once: the effect's params declared
        fx.declare(r.reg, st)
        imgui.get_io().display_size = imgui.ImVec2(1600, 2400)
        page = show_strip(monkeypatch, r.panel, "packed.1")
        d = Driver(step=lambda: frame(r.panel, page))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        assert not st.errors
        assert not pads
        assert "packed.1.sat_lo" in d.rects and "packed.1.sat_hi" in d.rects


def _shape_stock_slider(tmp_path, monkeypatch):
    """``HYPERSPACE_KIT=0``: the stock widgets, at the stock frame's height."""
    monkeypatch.setenv(ui_kit.ENV, "0")
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        d = Driver(step=lambda: shape_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        ui_graph._state(r.panel)["side_w"] = ui_graph.SIDE_W
        d.run(d.wait(4))
        assert ui_kit.STATE not in r.panel.__dict__
        rect = d.rect("shape.1.points_alpha")
        assert rect[3] - rect[1] == pytest.approx(imgui.get_frame_height())


@pytest.mark.parametrize("run", [_packed_pad, _shape_stock_slider],
                         ids=["a packed pad", "the shape's panel"])
def test_without_the_kit_sections_draw_stock_imgui_with_the_same_ids(tmp_path, monkeypatch, run):
    run(tmp_path, monkeypatch)


# ---- a menu described once ----


def _menu_on(tmp_path, monkeypatch, kit: bool):
    """A menu described once, opened and clicked on row `t.alpha` with the kit on or off: the ids
    its rows drew, and what each action saw of the rows submitted when it ran."""
    if kit:
        monkeypatch.delenv(ui_kit.ENV, raising=False)
    else:
        monkeypatch.setenv(ui_kit.ENV, "0")
    ran: list[tuple] = []
    submitted: list[str] = []
    rects: dict[str, tuple] = {}
    with build_rig(tmp_path) as r:
        assert ui_kit.ready() is kit
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(800, 600)
        real_item, real_button = imgui.menu_item_simple, imgui.invisible_button

        def item(label, *a, **k):
            out = real_item(label, *a, **k)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rects[label.split("##")[-1]] = (lo.x, lo.y, hi.x, hi.y)
            submitted.append(label.split("##")[-1])
            return out

        def button(label, *a, **k):
            out = real_button(label, *a, **k)
            if label.startswith("##t."):
                submitted.append(label[2:])
            return out
        monkeypatch.setattr(imgui, "menu_item_simple", item)
        monkeypatch.setattr(imgui, "invisible_button", button)

        def build(m: ui_menu.Menu) -> None:
            m.heading("things")
            m.item("alpha", lambda: ran.append(("alpha", tuple(submitted))), id="t.alpha")
            m.sep()
            m.item("beta", lambda: ran.append(("beta", tuple(submitted))), id="t.beta")
        opened = []

        def step() -> None:
            submitted.clear()
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.begin("host")
            if not opened:
                imgui.open_popup("t.menu")
                opened.append(True)
            ui_graph._popup(r.panel, "t.menu", build, at=(100.0, 100.0))
            imgui.end()
            imgui.end_frame()
        d = Driver(step=step)
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        drawn = {k: v for k, v in (d.rects if kit else rects).items() if k.startswith("t.")}
        assert ran == []                                  # drawing runs nothing
        x0, y0, x1, y1 = drawn["t.alpha"]
        d.run(d.click(((x0 + x1) / 2, (y0 + y1) / 2), frames=2), d.wait(2))
        return sorted(drawn), ran


def test_a_menu_described_once_draws_the_same_rows_on_either_renderer(tmp_path, monkeypatch):
    on = _menu_on(tmp_path / "on", monkeypatch, True)
    off = _menu_on(tmp_path / "off", monkeypatch, False)
    assert on[0] == off[0] == ["t.alpha", "t.beta"]
    # the action ran once, for the row clicked, after every row had been submitted
    assert on[1] == off[1] == [("alpha", ("t.alpha", "t.beta"))]
