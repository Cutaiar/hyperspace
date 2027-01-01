"""Every section stays inside the pane at every width from SIDE_MIN: rows wrap, tags shrink, text is
cut, and nothing a section draws passes the pane's right edge or lies over another control."""

from __future__ import annotations

import itertools
from contextlib import contextmanager
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.save_live import _graph
from support.ui_pane import WIDE, _focus_rig, _only, _sideways, _spills, _st, _tall_driver
from support.ui_shell import (
    _output_page,
    answered,
    build_rig,
    frame,
    page_frame,
    with_instances,
)
from support.wire import settled
from ui_driver import Driver

from hyperspace import (
    devices,
    graphview,
    kinect,
    playlist,
    ui,
    ui_client,
    ui_graph,
    ui_kinect,
    ui_kit,
    ui_loadable,
    ui_pane,
    ui_players,
    ui_playlist,
    ui_routing,
)
from hyperspace.analyzer import N_MAX
from hyperspace.app import CONTROL_SIZE
from hyperspace.library import LOADABLE, NO_PRESETS
from hyperspace.listening import Tag
from hyperspace.players import Duty
from hyperspace.playlist import Entry, Playing, Playlist
from hyperspace.ui import PAGE_KEYS
from panel._3 import ANALYZER_NODE, list_analyzer

# ---- every section, at three layouts ----

LAYOUTS = ["band", "min", "default"]
FRACTALS = ("Menger sponge", "Sierpinski 5-cell")
FRACTAL_CONTROLS = ("shape.1.frac_detail", "shape.1.frac_far", "shape.1.frac_near", "shape.1.frac_additive",
                    "shape.1.frac_top")
SECTION_CASES = [pytest.param(k, None, id=k) for k in ui_pane.KEYS if k != "selection"] + [
    pytest.param("hands", "grip open", id="hands with the grip open whole"),
    pytest.param("routing", "listening", id="routing with params that listen"),
    pytest.param("routing", "listening, no kit", id="routing with params that listen, in stock widgets"),
]
# the shape's panel on a polytope with many copies on a lattice (every copies row), and on each
# fractal (its section)
SHAPE_CASES = ["24-cell", *FRACTALS]


def _with_seq(r):
    """The sequencer and its envelopes, as app.py gives the panel them."""
    from hyperspace import envelope, sequencer
    envs, seq = envelope.Envelopes(), sequencer.Sequencer()
    envelope.register(r.reg, envs, r.panel.clock)
    sequencer.register(r.reg, seq, r.panel.clock)
    r.deck.envs, r.deck.seq = envs, seq


def _tabs() -> tuple[str, ...]:
    """The sections the switcher drew as tabs last frame; at the kit's width
    the rest are behind the ellipsis (`ui_switcher.split`)."""
    from hyperspace import ui_switcher
    return tuple(ui_switcher.SHOWN) if ui_kit.ready() else ui_pane.TABS


def _chip(key: str) -> str:
    """The id of the chip that lights for view `key`: its own where the width
    holds it, else the ellipsis."""
    return f"pane.{key}" if key in _tabs() else "pane.sections"


@pytest.mark.slow
@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("key, variant", SECTION_CASES)
def test_every_section_stays_inside_the_pane_at_every_layout(tmp_path, monkeypatch, key,
                                                             variant, layout):

    with build_rig(tmp_path) as r:
        _with_seq(r)
        if variant == "grip open":
            r.reg["grip.on"].set(True)
            r.reg["grip.inertia"].set(True)
        if variant == "listening, no kit":
            monkeypatch.setattr(ui_kit, "ready", lambda: False)
        if variant in ("listening", "listening, no kit"):
            r.router.table.set_tags([Tag("shape.1.bright", "audio:bass"), Tag("shape.1.position.x", "tempo"),
                                     Tag("a.param.this.build.lacks", "audio")])
        d = _focus_rig(r, monkeypatch, layout)
        r.panel.go_page(PAGE_KEYS.index(key))
        d.run(d.wait(4))
        st = _st(r)
        assert key in st["pane_drawn"]
        (_x, y), (_w, h) = st["details_rect"]
        head = d.rect(_chip(key))
        assert y <= head[1] and head[3] <= y + h, (head, st["details_rect"])
        spills = _spills(d, st)
        assert not spills, sorted(spills)


@pytest.mark.slow
@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("name", SHAPE_CASES)
def test_the_shapes_panel_stays_inside_the_pane_at_every_layout(tmp_path, monkeypatch, name,
                                                                 layout):
    """The shape node selected: its panel in the pane, every control inside its right edge; a
    fractal's section drawn while the shape is one and gone once it is not."""
    from hyperspace.geometry import shape_index

    with build_rig(tmp_path) as r:
        d = _focus_rig(r, monkeypatch, layout)
        r.reg["shape.1.form"].set(shape_index(name))
        r.reg["shape.1.faces"].set(True)
        r.panel.select_graph_node("render:shape.1")
        d.run(d.wait(4))
        st = _st(r)
        assert ui_pane.showing(r.panel) == "selection" and r.panel.graph_selected == "render:shape.1"
        for pid in ("shape.1.bright", "shape.1.position.x", "shape.1.rate.ZW", "shape.1.face_map"):
            d.rect(pid)                                  # drawn (raises if not)
        for pid in FRACTAL_CONTROLS if name in FRACTALS else ():
            d.rect(pid)
        spills = _spills(d, st)
        assert not spills, sorted(spills)
        if name in FRACTALS:
            r.reg["shape.1.form"].set(shape_index("24-cell"))
            d.run(d.wait(3))
            assert "shape.1.frac_detail" not in d.rects


@pytest.mark.slow
@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_instancing_nodes_panel_stays_inside_the_pane_at_every_layout(tmp_path, monkeypatch,
                                                                         layout):
    """An instancing node selected, every row up: its panel in the pane, every control inside
    its right edge."""
    from hyperspace.field import NAMES

    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        d = _focus_rig(r, monkeypatch, layout)
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.layout"].set(NAMES.index("fcc"))
        r.reg["instances.1.motion"].set(1)
        r.panel.select_graph_node("render:instances.1")
        d.run(d.wait(4))
        st = _st(r)
        assert ui_pane.showing(r.panel) == "selection"
        assert r.panel.graph_selected == "render:instances.1"
        for pid in ("instances.1.count", "instances.1.layout", "instances.1.amplitude",
                    "instances.1.phase", "instances.1.perspective"):
            d.rect(pid)                                  # drawn (raises if not)
        spills = _spills(d, st)
        assert not spills, sorted(spills)


def test_the_page_never_scrolls_and_the_canvas_keeps_its_width(tmp_path, monkeypatch):
    sizes = []
    real = ui_graph._canvas

    def spy(panel, st, view, size, through=0.0):
        sizes.append((size.x, size.y,
                      imgui.internal.get_current_window().parent_window.scrollbar_y))
        real(panel, st, view, size, through)
    monkeypatch.setattr(ui_graph, "_canvas", spy)
    with build_rig(tmp_path) as rig:
        for _ in range(4):
            frame(rig.panel, "graph")
    assert len(set(sizes)) == 1 and sizes[0][2] is False


# ---- long text ----


def _in_a_pane(width: float, draw):
    """`draw` in a window of `width`; (the right edge of what it drew, the window's right)."""
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(width, 400))
    imgui.begin("##narrow")
    edge = imgui.get_window_pos().x + width
    try:
        draw()
        return imgui.get_item_rect_max().x, edge
    finally:
        imgui.end()
        imgui.end_frame()


SINKS_NOTE = "the meta controller's — out to a sink · right-click a param: Learn sink"


def _routing_headings(tmp_path, monkeypatch, width):
    with build_rig(tmp_path):
        for title, note in (("meta controller", "its own rows — edit them in machine.json, meta.desk"),
                            ("sinks", SINKS_NOTE)):
            right, edge = _in_a_pane(width, lambda t=title, n=note: ui_routing._heading(t, n))
            assert right <= edge, (title, width)


def _four_outputs(tmp_path, monkeypatch, width):
    with build_rig(tmp_path) as rig:
        rig.panel.output.allowed = True
        for sl in rig.slots:
            sl.error = "present: RuntimeError: a long error that the page must cut to fit"
        drawn, edges = _output_page(rig, monkeypatch, body=True)
        # (the two mutes; "through" is the loadable patch's wiring)
        assert drawn.count("picture") == 4 and drawn.count("through effects") == 0
        for s, right, edge in edges:
            assert right <= edge + 1, f"{s!r} runs past the page ({right} > {edge})"


@contextmanager
def _audio_pane(tmp_path, monkeypatch, width):
    """The audio section alone in the real pane at `width`: (r, d, st)."""
    with build_rig(tmp_path) as r:
        r.reg.toggle("audio.mix", "Video sound", lambda: False, lambda on: None, group="audio",
                     persist=False)
        for pid in ("audio.stop", "audio.play", "audio.restart"):
            if pid not in r.reg:
                r.reg.trigger(pid, pid, lambda: None, group="audio")
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        d.run(d.wait(2))
        st = _st(r)
        st["side_w"] = width
        _only(r, "audio")
        yield r, d, st


def _video_sound_line(tmp_path, monkeypatch, width):
    with _audio_pane(tmp_path, monkeypatch, width) as (r, d, st):
        lines: list[tuple] = []
        drawn = imgui.text_colored

        def noted(color, text, *a):
            drawn(color, text, *a)
            if text == ui.VIDEO_SOUND_REACHES:
                lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
                lines.append((lo.x, lo.y, hi.x, hi.y))

        monkeypatch.setattr(imgui, "text_colored", noted)
        r.panel.audio.on, r.panel.audio.mode = True, "mix"
        d.run(d.wait(3))
        assert lines
        (px, _py), (pw, _ph) = st["details_rect"]
        x0, y0, x1, y1 = lines[-1]
        assert x0 >= px and x1 <= px + pw, (x0, x1, px, pw)
        assert d.rect("audio.mix")[3] <= y0, "under the toggle"
        assert y1 <= d.rect("Load track")[1], "above the next row"
        assert _spills(d, st) == []


def _silent_line(tmp_path, monkeypatch, width):
    with _audio_pane(tmp_path, monkeypatch, width) as (r, d, st):
        audio = r.panel.audio
        audio.on, audio.mode, audio._mixer = True, "mix", NS(playing=0, failed=False)
        drawn, seen = imgui.text_disabled, []

        def noted(text, *a):
            drawn(text, *a)
            if text.startswith("silent until"):
                seen.append((text, imgui.get_item_rect_max().x))

        monkeypatch.setattr(imgui, "text_disabled", noted)
        d.run(d.wait(3))
        text, right = seen[-1]
        assert "an on-air channel's sound" in text
        (px, _py), (pw, _ph) = st["details_rect"]
        assert right <= px + pw, (right, px, pw)


# the Kinect's pane, over a stand-in device

PANE_WINDOW = "kinect.pane.test"
KINECT_CONTROLS = {
    "kinect.tilt", "kinect.tilt.go", "kinect.tilt.level", "kinect.led", "kinect.ir",
    "kinect.video.off", "kinect.video.color", "kinect.video.ir", "kinect.auto_exposure",
    "kinect.white_balance", "kinect.flicker", "kinect.exposure", "kinect.restart",
    "kinect.reconnect", "kinect.near", "kinect.far", "kinect.centre", "kinect.step",
    "kinect.mirror", "kinect.radar", "kinect.body.fold", "kinect.body.on", "kinect.body", "kinect.body.rest",
    "kinect.body.iterations", "kinect.body.height", "kinect.body.reseed"}
OPEN = {k: "" for k in ("tilt", "led", "ir", "video", "restart", "reconnect", "auto_exposure",
                        "white_balance", "flicker")}


def _radar_profile() -> tuple:
    """A person's width of readings at 2 m, a wall at 4 m, gaps."""
    p = [0] * kinect.RADAR_COLS
    for c in range(30, 42):
        p[c] = 2000
    for c in range(60, 80):
        p[c] = 4000
    p[5] = 9000                                   # past the radar's range
    return tuple(p)


def _tracker():
    """A body tracker that has fitted a person (no thread runs)."""
    import numpy as np

    from hyperspace import bodytrack, skeleton

    tr = bodytrack.BodyTracker("room", start=False)
    joints = skeleton.figure(1.75, (0.0, -1.0, -0.5), mirror=True, raise_l=60).astype(np.float32)
    tr.body = skeleton.Body(joints, 0.9, np.full(skeleton.NJ, 0.9, np.float32), 0.012,
                            "tracking", 7, 1.0, {"centroids": 1.0}, 18.0, 1.75, True, 512)
    tr.want()
    return tr


class Dev:
    """What the pane reads of a KinectDevice."""

    role, kind = "room", "kinect"

    def __init__(self, **tele):
        base = {"live": True, "model": "1414", "depth_fps": 30.0, "video_fps": 29.0,
                "frames": 1234, "video_frames": 1200, "restarts": 2, "reconnects": 1,
                "share": 0.93, "nearest": 0.52, "median": 1.84, "points": 61234, "tilt": 1.0,
                "tilt_status": "stopped", "accel": (-0.38, 9.44, 0.2), "led": "green",
                "target": 0.0, "ir": 30, "exposure": 10000, "flags": {"auto_exposure": False},
                "video": "color", "log": "", "said": "", "can": {**OPEN, "exposure": ""},
                "focal": 575.0, "radar": _radar_profile()}
        self.telemetry = kinect.Telemetry(**{**base, **tele})
        self.status = "connected"
        self.options = kinect.Options()
        self.asked: list[tuple] = []
        self.placed: list[dict] = []
        self.tracker = _tracker()

    def request(self, kind, value=None):
        self.asked.append((kind, value))
        return ""

    def place(self, **kw):
        self.placed.append(kw)
        return ""


class KinectPane:
    """The Kinect pane drawn in a window of a width, a frame at a time, its
    body fit's fold opened."""

    def __init__(self, r, monkeypatch, dev, width, height=1800):
        self.r, self.dev, self.size = r, dev, (width, height)
        r.api.devices = r.panel.devices = devices.DeviceRegistry(devices=[dev])
        imgui.get_io().display_size = imgui.ImVec2(width + 40, height + 40)
        self.d = Driver(step=self.frame)
        self.d.record(monkeypatch.setattr)
        self.d.run(self.d.wait(3))
        if "kinect.body.fold" in self.d.rects:
            self.d.run(self.d.reveal("kinect.body.fold"), self.d.click("kinect.body.fold"),
                       self.d.park(), self.d.wait(2))

    def frame(self) -> None:
        r = self.r
        st = ui_graph._state(r.panel)
        node = graphview.VNode(f"device:{self.dev.role}", "device", self.dev.role,
                               ref=graphview.node_ref(self.dev))
        ui_client.frame(r.panel)            # first, as `Panel._draw` runs it
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(10, 10))
        imgui.set_next_window_size(imgui.ImVec2(*self.size))
        imgui.begin(PANE_WINDOW, None, imgui.WindowFlags_.no_move)
        ui_graph._side(r.panel, st, st["view"], ("node", node))
        imgui.end()
        imgui.end_frame()

    def spills(self) -> list[tuple[str, float]]:
        right = 10 + self.size[0]
        return [(k, round(x1 - right, 1)) for k, (x0, _y0, x1, _y1) in self.d.rects.items()
                if x0 < right and x1 > right + 1]


@contextmanager
def _kinect_rig(tmp_path):
    with build_rig(tmp_path) as r:
        imgui.get_io().set_ini_filename("")           # these tests save no layout (imgui.ini)
        r.panel.desk = False
        ui_graph._state(r.panel)
        frame(r.panel, "graph")
        yield r


def _kinect_dead_sensor(tmp_path, monkeypatch, width):
    """A motor that did not open, a long libfreenect line, nothing live."""
    with _kinect_rig(tmp_path) as rig:
        dev = Dev(live=False, motor_why="the motor would not open ("
                  + "LIBUSB_ERROR_ACCESS " * 6 + "); the camera runs without it",
                  log="x" * 300, said="tilt: " + "y" * 200,
                  model="not a 1414 (bcdDevice 99999)", can={})
        dev.status = "error: " + "another app holds the Kinect " * 4
        p = KinectPane(rig, monkeypatch, dev, width)
        assert KINECT_CONTROLS <= set(p.d.rects)
        assert not p.spills(), p.spills()


# case name -> (the test's width or None, what it runs)
LONG_TEXT = {
    "routing headings": _routing_headings,
    "four outputs": _four_outputs,
    "video sound line": _video_sound_line,
    "silent line": _silent_line,
    "dead Kinect": _kinect_dead_sensor,
}
WIDTHS = [pytest.param(ui_graph.SIDE_MIN, id="SIDE_MIN"), pytest.param(ui_graph.SIDE_W, id="SIDE_W")]


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("case", sorted(LONG_TEXT))
def test_long_text_stays_inside_the_pane(tmp_path, monkeypatch, case, width):
    LONG_TEXT[case](tmp_path, monkeypatch, width)


# ---- tags and chips ----


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _rects(panel):
    return dict(ui_loadable._state(panel)["rects"])


def _page(panel, n: int = 2):
    """The PRESETS page drawn `n` frames; the page's state."""
    page_frame(panel, "loadable")
    for _ in range(n - 1):
        page_frame(panel)
    return ui_loadable._state(panel)


def _tags_shown(tmp_path, monkeypatch):
    spans = [(float(k), k + 2.5) for k in range(0, 12, 2)]
    assert ui.tags_shown(spans, 3, 0.0) == [0, 3, 5]
    assert ui.tags_shown([(0.0, 1.0), (2.0, 3.0)], 1, 0.5) == [0, 1]
    assert ui.tags_shown([], 0) == []


def _band_tags(tmp_path, monkeypatch):
    tags: dict[str, tuple[float, float]] = {}
    real = imgui.text_colored

    def noted(color, s, *a):
        real(color, s, *a)
        tags[s] = (imgui.get_item_rect_min().x, imgui.get_item_rect_max().x)
    monkeypatch.setattr(imgui, "text_colored", noted)
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        list_analyzer(r.panel)
        d = _tall_driver(r, monkeypatch)
        d.run(d.wait(2))
        _st(r)["side_w"] = ui_graph.SIDE_MIN
        r.panel.select_graph_node(ANALYZER_NODE)            # its pane: the meters
        d.run(d.wait(3))
        assert r.panel.graph_selected == ANALYZER_NODE
        assert set(r.chain.band_names) <= set(tags)           # all six read at the narrowest
        while r.chain.n < N_MAX:
            r.panel.control.add_band()
        r.panel.control.selb = 7
        tags.clear()
        d.run(d.wait(1))
        tags.clear()
        d.step()
        shown = sorted(tags[n] for n in r.chain.band_names if n in tags)
        assert r.chain.band_names[7] in tags and 1 < len(shown) < N_MAX
        assert all(a[1] < b[0] for a, b in itertools.pairwise(shown)), shown


def _module_strips(tmp_path, monkeypatch, width):
    """Every module strip with its reset, and the loadable patches' strip, dirty: each clears
    the others and the strip's right edge, where it wraps, where it squeezes, where it has room."""
    with build_rig(tmp_path) as rig:
        panel, lib = rig.panel, rig.lib
        monkeypatch.setattr(ui_loadable, "dirty", lambda *a, **k: True)
        modules = [g for g in lib.groups() if g not in lib.kinds and g not in NO_PRESETS]
        assert "view" in modules and "pattern" in modules
        groups = [*modules, LOADABLE]
        at: dict[str, float] = {}

        def draw() -> None:
            ui_client.frame(panel)          # first, as `Panel._draw` runs it: the strips' reads come in
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.set_next_window_size(
                imgui.ImVec2(width + 2 * imgui.get_style().window_padding.x, 800))
            imgui.begin("strips", None, imgui.WindowFlags_.no_scrollbar)
            at["avail"] = imgui.get_content_region_avail().x
            at["right"] = imgui.get_cursor_screen_pos().x + at["avail"]
            for group in groups:
                ui_loadable.strip(panel, group)
            imgui.end()
            imgui.end_frame()
        settled(panel, draw)
        avail, right = at["avail"], at["right"]
        assert avail == pytest.approx(width)
        rects = _rects(panel)
        for group in groups:
            items = {k: v for k, v in rects.items() if k.startswith(f"strip.{group}.")}
            chips = (("name", "next", "save", "as", "reset") if group in modules
                     else ("name", "new", "save", "as"))
            assert {f"strip.{group}.{k}" for k in chips} <= set(items), group
            keys = sorted(items)
            for i, a in enumerate(keys):
                assert items[a][2] <= right + 1, a
                for b in keys[i + 1:]:
                    assert not _overlap(items[a], items[b]), (a, b, items[a], items[b])


LONG_GHOST_ERROR = ("ghost hands: ValueError: setting an array element with a sequence. The "
                    "requested array has an inhomogeneous shape after 1 dimensions.")


def _every_ghost_line(rig) -> None:
    """The ghost at its fullest: on, MARIONETTE (the longest style), an unmeasured mode and
    a long error."""
    for pid, v in (("hands.1.on", True), ("hands.1.style", 4)):
        rig.reg[pid].set(v)
    rig.panel.hands.cfg["mode"] = "screentop"
    rig.deck.renderer = NS(made_ghosts=lambda: {"hands.1": NS(error=LONG_GHOST_ERROR)})


def _ghost_rects(rig, monkeypatch, display, panel_w):
    """Every item hands 1's block draws as screen rects, and the room it had's right edge,
    after three frames of GRAPH with `render:hands.1` selected at `display`; with
    `panel_w`, at a window that makes CONTROLS that wide."""
    import hyperspace.hands.panel as hp

    rects: list[tuple[str, tuple]] = []
    right: list[float] = []
    live = [False]

    def item(name, real):
        def rec(label, *a, **k):
            out = real(label, *a, **k)
            if live[0]:
                lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
                key = label if isinstance(label, str) else name
                rects.append((key, (lo.x, lo.y, hi.x, hi.y)))
            return out
        return rec
    real_block = hp.ghost_node

    def block(panel, node, **kw):
        if node != "hands.1":
            return real_block(panel, node, **kw)
        right.append(imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x)
        live[0] = True
        try:
            return real_block(panel, node, **kw)
        finally:
            live[0] = False
    with monkeypatch.context() as m:
        for fn in ("checkbox", "slider_float", "slider_int", "combo", "button", "dummy",
                   "invisible_button"):
            m.setattr(ui.imgui, fn, item(fn, getattr(imgui, fn)))
        m.setattr(hp, "ghost_node", block)
        if panel_w is not None:
            display = (panel_w, display[1])
        rig.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*display)
        rig.panel.select_graph_node("render:hands.1")
        for _ in range(3):
            rects.clear()
            frame(rig.panel, "graph")
    assert right, "hands 1's block was not drawn"
    return rects, right[-1]


def _ghost_controls(tmp_path, monkeypatch, display, panel_w):
    from hyperspace import placement

    assert placement.MIN_SIZE[0] == 320
    with build_rig(tmp_path) as rig:
        _every_ghost_line(rig)
        rects, right = _ghost_rects(rig, monkeypatch, display, panel_w)
        names = [k.split("##")[-1] for k, _ in rects]
        for want in ("hands.1.on", "hands.1.style", "hands.1.material", "hands.1.draw",
                     "hands.1.more"):
            assert want in names, (want, names)
        for k, (a, ra) in enumerate(rects):
            assert ra[2] <= right + 0.5, f"{a!r} runs past the page ({ra[2]:.1f} > {right:.1f})"
            for b, rb in rects[k + 1:]:
                apart = ra[2] <= rb[0] + 0.5 or rb[2] <= ra[0] + 0.5 \
                    or ra[3] <= rb[1] + 0.5 or rb[3] <= ra[1] + 0.5
                assert apart, f"{a!r} {ra} overlaps {b!r} {rb}"


def _player_tokens(tmp_path, monkeypatch):
    duties = dict.fromkeys((1, 2, 3, 4), Duty.ON_AIR)
    bd = ui_players.lay_out(240.0, duties, {1: ["a", "b", "c"]})
    rects = [c.rect for c in bd.cards.values()]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


CHIP_CASES = [
    pytest.param(_tags_shown, (), id="tags_shown"),
    pytest.param(_band_tags, (), id="band tags"),
    *(pytest.param(_module_strips, (w,), id=f"strips at {w:g}") for w in (258.0, 340.0, 600.0)),
    pytest.param(_ghost_controls, (CONTROL_SIZE, None), id="ghost at the control window"),
    pytest.param(_ghost_controls, ((320, CONTROL_SIZE[1]), None), id="ghost at MIN_SIZE"),
    pytest.param(_ghost_controls, (CONTROL_SIZE, 440), id="ghost at 440"),
    pytest.param(_player_tokens, (), id="player tokens"),
]


@pytest.mark.parametrize("run, args", CHIP_CASES)
def test_tags_and_chips_never_touch_or_overlap(tmp_path, monkeypatch, run, args):
    run(tmp_path, monkeypatch, *args)


# ---- the Kinect and players sections ----


def _kinect_controls(tmp_path, monkeypatch, width):
    with _kinect_rig(tmp_path) as rig:
        p = KinectPane(rig, monkeypatch, Dev(), width)
        assert KINECT_CONTROLS <= set(p.d.rects), sorted(KINECT_CONTROLS - set(p.d.rects))
        assert not p.spills(), p.spills()


def _kinect_radar(tmp_path, monkeypatch, width):
    with _kinect_rig(tmp_path) as rig:
        for tele in ({}, {"live": False, "radar": None, "can": {}}, {"radar": None}):
            dev = Dev(**tele)
            p = KinectPane(rig, monkeypatch, dev, width)
            x0, y0, x1, y1 = p.d.rects["kinect.radar"]
            assert 10 <= x0 and x1 <= 10 + width + 1 and y1 - y0 <= ui_kinect.RADAR_MAX_H + 1
            assert (y1 - y0) == pytest.approx(
                min((x1 - x0) * ui_kinect.RADAR_ASPECT, ui_kinect.RADAR_MAX_H), abs=1)
            assert not p.spills(), p.spills()
            p.d.run(p.d.wait(5))
            assert dev.asked == [] and dev.placed == []


def _players_layout(tmp_path, monkeypatch, width):
    """The board's boxes at one width, across scales and seat counts: cards inside their lanes,
    cells inside their cards, lanes inside the width."""
    for s in (1.0, 1.6, 2.4):
        for n in (0, 1, 5, 9):
            roles = [f"r{k}" for k in range(n)]
            duties = {1: Duty.ON_AIR, 2: Duty.OFF_AIR, 3: Duty.ON_AIR, 4: Duty.ON_AIR}
            bd = ui_players.lay_out(width, duties, {1: roles, 2: roles}, s)
            for c in bd.cards.values():
                lane = bd.lanes[duties[c.number]]
                assert lane[0] <= c.rect[0] and c.rect[2] <= lane[2] + 0.01
                assert lane[1] <= c.rect[1] and c.rect[3] <= lane[3] + 0.01
                for _role, cell in c.cells:
                    assert c.rect[0] <= cell[0] and cell[2] <= c.rect[2] + 0.01
                    assert c.rect[1] <= cell[1] and cell[3] <= c.rect[3] + 0.01
            for b in bd.lanes.values():
                assert 0 <= b[0] and b[2] <= width + 0.01
                assert b[3] <= bd.h + 0.01


def _players_section(tmp_path, monkeypatch, side):
    roles = ("pad", "p2", "p3", "p4", "edge", "apc40", "leap", "osc1")
    from panel._4 import with_meta

    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        with_meta(r, tmp_path, monkeypatch, roles=roles)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        st = ui_graph._state(r.panel)
        st["side_w"] = side
        r.panel.go_page(PAGE_KEYS.index("players"))
        d.run(d.wait(4))
        (x, _y), (w, _h) = st["details_rect"]
        ids = [k for k in d.rects if k.startswith("players.") and k != "players.open"]
        assert len(ids) > 8
        for k in ids:
            assert d.rects[k][2] <= x + w + 1, (k, d.rects[k], x + w)


FIT_CASES = [
    *(pytest.param(run, (w,), id=f"{name} at {label}")
      for name, run in (("kinect controls", _kinect_controls), ("radar", _kinect_radar))
      for label, w in (("SIDE_MIN", ui_graph.SIDE_MIN), ("SIDE_W", ui_graph.SIDE_W))),
    *(pytest.param(_players_layout, (w,), id=f"players layout at {w:g}")
      for w in (150.0, 178.0, 240.0, 320.0, 700.0, 960.0, 1900.0)),
    pytest.param(_players_section, (ui_graph.SIDE_MIN,), id="players section at SIDE_MIN"),
    pytest.param(_players_section, (ui_graph.SIDE_W,), id="players section at SIDE_W"),
]


@pytest.mark.parametrize("run, args", FIT_CASES)
def test_the_kinect_and_players_sections_fit_side_min(tmp_path, monkeypatch, run, args):
    run(tmp_path, monkeypatch, *args)


# ---- the playlist popup ----


class _Meta:
    """Stand-in decks for `Playing`: nothing is loaded in these tests."""

    def __init__(self):
        self.on_air = self.off_air = NS(loaded_patch=NS(load=lambda name: None))
        self.mixing = False

    def crossfade(self, to=None, seconds=None):
        pass


def _forty(r, at: int | None):
    lib = r.panel.library
    p = r.panel.playing = Playing(_Meta(), lib)
    playlist.register(r.reg, p)
    playlist.save(lib, Playlist("long", [Entry(f"look {k}", 60.0) for k in range(40)]))
    assert p.select("long")
    if at is not None:
        p.on, p.at, p.fade_at, p.load_at = True, at, 1e9, 1e9
    return p


def _in_box(rect, box) -> bool:
    return box[1] - 1 <= rect[1] and rect[3] <= box[3] + 1


@pytest.mark.parametrize("at", [None, 0, 31, 39])
def test_the_playlist_popup_stays_on_screen_and_a_click_hits_its_row(tmp_path, monkeypatch, at):
    with build_rig(tmp_path) as r:
        p = _forty(r, at)
        d = _graph(r, monkeypatch, size=(1280, 900))
        d.run(d.wait(2), d.click("graph.playlist", frames=2), d.wait(3))
        st = _st(r)
        if at is not None:                                        # a playlist on air
            y1 = st["playlist_rect"][3]
            assert y1 <= 900                                          # the popup ends on screen
            box = st["playlist_entries_rect"]
            assert box[3] <= y1
            assert _in_box(d.rect(f"playlist.dwell.{at}"), box)       # the one on air, in view
            assert _in_box(d.rect("playlist.add"), (0, 0, 0, 900))    # and the add list under it
            # rows big enough for a trackpad
            assert d.rect(f"playlist.out.{at}")[3] - d.rect(f"playlist.out.{at}")[1] \
                >= ui_playlist.ROW_H - 0.5
            dwell = d.rect(f"playlist.dwell.{at}")
            assert dwell[3] - dwell[1] >= ui_playlist.ROW_H - 0.5
            if at == 0:
                assert not _in_box(d.rect("playlist.dwell.39"), box)  # forty do not all fit
                # a trackpad's scroll over the list
                d.run(d.move(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)))
                for _ in range(40):
                    imgui.get_io().add_mouse_wheel_event(0.0, -1.0)
                    d.run(d.wait(1))
                assert _in_box(d.rect("playlist.dwell.39"), box)
                assert not _in_box(d.rect("playlist.dwell.0"), box)
                # the next look goes on air: the list goes to it, once
                p.at = 1
                d.run(d.wait(3))
                assert _in_box(d.rect("playlist.dwell.1"), box)
                # and a hand's scroll after that is left alone
                for _ in range(40):
                    imgui.get_io().add_mouse_wheel_event(0.0, -1.0)
                    d.run(d.wait(1))
                assert _in_box(d.rect("playlist.dwell.39"), box)
        # a click on a row far down lands on that row
        d.run(d.click("playlist.out.35", frames=2), d.wait(1))     # scrolled to, then clicked
        assert [e.loadable for e in p.playlist.entries][35] == "look 36"
        assert len(p.playlist.entries) == 39


# ---- the narrow band ----


def test_the_narrow_band_holds_the_chips_and_one_view(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        d = Driver(step=lambda: frame(r.panel, "graph"))    # the rig's 820 px window
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        st = _st(r)
        assert st["details_rect"][1][1] == ui_graph.BELOW_H
        assert st["pane_drawn"] == ["selection"]
        shown = _tabs()
        heads = [d.rect(f"pane.{k}") for k in shown]
        if len(shown) < len(ui_pane.KEYS):
            heads.append(d.rect("pane.sections"))
        (bx, _by), (bw, _bh) = st["details_rect"]
        assert all(bx <= rc[0] and rc[2] <= bx + bw + 1 for rc in heads)
        rows = sorted({round(rc[1]) for rc in heads})
        assert 1 <= len(rows) <= 3
        assert [round(rc[1]) for rc in heads] == sorted(round(rc[1]) for rc in heads)
        d.step = lambda: frame(r.panel)
        d.run(d.click("pane.loadable"), d.park(), d.wait(2))
        assert st["pane_drawn"] == ["loadable"]
        assert st["details_rect"][1][1] > ui_graph.BELOW_H
        d.run(d.click("pane.selection"), d.park(), d.wait(2))
        assert st["pane_drawn"] == ["selection"]
        assert st["details_rect"][1][1] == ui_graph.BELOW_H


@pytest.mark.parametrize("layout", ("band", "min", "default"))
def test_no_view_of_the_pane_scrolls_sideways(tmp_path, monkeypatch, layout):
    """Every section, and the selection's view of every node on the canvas, at the pane's
    narrowest, its default and the band under the canvas: nothing it draws (words, a plot, a
    control's hit area) is wider than the pane, so no body has a sideways scroll range."""
    with build_rig(tmp_path) as r:
        d = _focus_rig(r, monkeypatch, layout)
        st = _st(r)
        wide = {}
        for key in ui_pane.KEYS:
            _only(r, key)
            d.run(d.wait(4))
            wide.update({(key, w): px for w, px in _sideways(st).items()})
        for n in ui_graph.view_of(r.panel).nodes:
            r.panel.select_graph_node(n.id)
            _only(r, ui_pane.SELECTION)
            d.run(d.wait(4))
            wide.update({(n.id, w): px for w, px in _sideways(st).items()})
        assert not wide, wide


@pytest.mark.slow
@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_interfaces_pane_stays_inside_the_pane_at_every_layout(tmp_path, monkeypatch, layout):
    """An 18-channel interface selected, with analyzers named at the limit on every channel
    and a band patch each: every control inside the pane's right edge, no body scrolls
    sideways, and the new-analyzer row is up."""
    from types import SimpleNamespace

    from hyperspace import devices as D
    from hyperspace import interface_map
    from hyperspace.audio import AudioEngine, Bus

    entries = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"}]
    for k in (1, 2, 3):
        entries.append(interface_map.analyzer_entry(
            "scarlett", f"scarlett-{k}", "n" * interface_map.NAME_MAX, range(1, 19)))
    eng = AudioEngine()
    bus = Bus(18, 48_000.0)
    eng.attach_bus("scarlett", bus)
    with build_rig(tmp_path, audio=eng) as r:
        reg = D.DeviceRegistry(entries, D.Context(audio=eng))
        reg.open_all()
        face = reg.devices[0]
        face.bus, face.io = bus, SimpleNamespace(active=True)
        r.panel.devices = reg
        d = _focus_rig(r, monkeypatch, layout)
        size = imgui.get_io().display_size
        imgui.get_io().display_size = imgui.ImVec2(size.x, 3000)   # (every row on screen)
        r.panel.select_graph_node("device:scarlett")
        _only(r, ui_pane.SELECTION)
        d.run(d.wait(4))
        st = _st(r)
        assert r.panel.graph_selected == "device:scarlett"
        last = "interface.scarlett-1" if layout == "band" else "interface.scarlett-3"
        for pid in (f"{last}.ch.18", "interface.scarlett-1.name", "interface.scarlett-1.remove"):
            d.rect(pid)
        assert not _spills(d, st), sorted(_spills(d, st))
        assert not _sideways(st), _sideways(st)
        lines = {round(d.rect(f"interface.scarlett-1.ch.{c}")[1]) for c in range(1, 19)}
        if layout == "min":
            assert len(lines) > 1, "the chips wrap at the narrowest"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_folded_hands_over_groups_pane_holds_the_hands_controls_inside_it(tmp_path, monkeypatch,
                                                                             layout):
    """The hands-over starter's folded group selected: the hands node's on, the two
    composites' over alpha (the hands' and the guide's opacity) and the guide's show and
    tethers are on its pane, none past its right edge."""
    with build_rig(tmp_path) as r:
        d = _focus_rig(r, monkeypatch, layout)
        r.lib.loaded_patch.new((0.0, 0.0))
        d.run(d.wait(2))
        assert answered(r.panel, ui_graph.add_starter(r.panel, "hands", ("scene", "output.all.image"),
                                    (0.0, 0.0))) is None
        (group,) = r.lib.loaded_patch.groups
        assert group["name"] == "hands overlay" and not group.get("open")
        r.panel.select_graph_node("render:composite.2")     # a member: its folded group
        d.run(d.wait(4))
        st = _st(r)
        assert ui_pane.showing(r.panel) == "selection"
        for pid in ("hands.1.on", "composite.1.over_alpha", "composite.2.over_alpha",
                    "hands.1.guide.show", "hands.1.guide.tethers"):
            d.rect(pid)                                  # drawn (raises if not)
        spills = _spills(d, st)
        assert not spills, sorted(spills)


def test_a_body_that_only_just_fits_does_not_flicker_its_scrollbar(tmp_path, monkeypatch):
    """A channel's picture is as wide as the pane, so a scrollbar beside it makes the body
    shorter: at every window height round the one it just fits, it settles on one or the other."""
    with build_rig(tmp_path) as r:
        d = _focus_rig(r, monkeypatch, "min")
        io, bars = imgui.get_io(), []
        real = imgui.end_child

        def end_child():
            w = imgui.internal.get_current_window()
            if "##body" in w.name:
                bars.append((w.scrollbar_y, w.scroll_max.x))
            real()
        monkeypatch.setattr(imgui, "end_child", end_child)
        r.panel.select_graph_node("render:channel.a")
        _only(r, ui_pane.SELECTION)
        wide, tall = io.display_size.x, io.display_size.y
        seen = set()
        for dh in range(-24, 41, 4):
            io.display_size = imgui.ImVec2(wide, tall + dh)
            d.run(d.wait(6))
            bars.clear()
            d.run(d.wait(4))
            assert len(set(bars)) == 1 and bars[0][1] == 0, (dh, bars)
            seen.add(bars[0][0])
        assert seen == {True, False}
