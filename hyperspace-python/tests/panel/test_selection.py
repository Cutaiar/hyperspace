"""GRAPH's selection: published on the panel, drivable from outside, shown in the side pane."""

from __future__ import annotations

import ast
import inspect
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed
from support.graph_edit import panel_edit
from support.pad_learn import ScriptedPad
from support.ui_pane import _st
from support.ui_shell import answered, build_rig, frame
from support.wire import settled

from hyperspace import (
    app,
    devices,
    envelope,
    graphview,
    kinect,
    ui,
    ui_client,
    ui_graph,
    ui_kinect,
    ui_lfo,
    ui_pane,
    ui_tempo,
)
from hyperspace.hands import panel as ui_hands
from hyperspace.ui import PAGE_KEYS

from ._3 import ANALYZER_NODE, list_analyzer, pane  # noqa: F401


def node_point(monkeypatch, st) -> dict:
    """Each frame: the left-most node with a selection view drawn on the canvas, between the
    rail and the pane, as (its id, a screen point inside its title) —
    read while the editor draws — and under "points" every such node's point, by id."""
    seen: dict = {}
    real = ui_graph._moved

    def moved(panel, st_, view):
        (left, top), (_w, h) = st_.get("details_rect") or ((1e9, 0.0), (0.0, 1e9))
        points = seen["points"] = {}
        for n in view.nodes:
            if n.kind == "modifier" or not ui_graph.drawn_node(st_, n):
                continue
            at = ed.canvas_to_screen(ed.get_node_position(ed.NodeId(ui_graph._id(st_, "n:" + n.id))))
            rail = float(st_.get("rail_takes") or 0.0)
            if rail < at.x < left - 32 and 0 < at.y < top + h - 20:
                points[n.id] = (at.x + 12, at.y + 8)
        plain = [(xy, nid) for nid, xy in points.items()
                 if ui_graph.page_node(view.node(nid)) is None
                 and view.node(nid).kind not in graphview.FRAME_VKINDS]
        if plain:
            xy, nid = min(plain)
            seen["node"] = (nid, xy)
        return real(panel, st_, view)
    monkeypatch.setattr(ui_graph, "_moved", moved)
    return seen


def in_view(r, nid: str = "source:key", at=(650, 80)) -> None:
    """Node `nid` at a saved position the open canvas shows, clear of the laid-out nodes:
    a node with no page of its own for `node_point` to find."""
    lib = r.panel.library
    (lib.meta_state if lib.meta_state is not None else lib.loaded_patch).layout[nid] = list(at)


def test_select_graph_node_publishes_the_selection_and_the_pane_shows_it(pane, monkeypatch):  # noqa: F811
    r, d = pane
    st = _st(r)
    in_view(r)
    seen = node_point(monkeypatch, st)
    # nothing selected: the pane is on, with the selection view, and it is empty
    assert r.panel.graph_selected is None
    assert st["details_rect"] is not None
    assert {f"pane.{k}" for k in ui_pane.TABS} | {"pane.sections"} <= set(d.rects)
    assert not [k for k in d.rects if k.startswith("page") and k[4:].isdigit()]    # no rail
    d.run(d.wait(1))
    assert st["pane_drawn"] == ["selection"] and ui_pane.showing(r.panel) == ui_pane.SELECTION

    # a click on a node, while a section is up, brings the selection view up with it; a click
    # on the bare canvas, which selects nothing, leaves the view as it is
    d.run(d.click("pane.loadable"), d.park(), d.wait(2))
    assert st["pane_drawn"] == ["loadable"] and "node" in seen
    nid, at = seen["node"]
    d.run(d.click(at), d.wait(3))
    assert r.panel.graph_selected == nid
    assert ui_pane.showing(r.panel) == "selection" and st["pane_drawn"] == ["selection"]
    d.run(d.click("pane.loadable"), d.park(), d.wait(1))
    (px, py), _size = st["details_rect"]
    under = py + ui_graph.card_h() + 24               # (the pane's top is the head's)
    d.run(d.click((px - 6, under)), d.wait(3))        # the bare canvas by the pane's edge
    assert r.panel.graph_selected is None
    assert ui_pane.showing(r.panel) == "loadable"

    # select_graph_node publishes the selection
    d.run(d.click("pane.selection"), d.park(), d.wait(1))
    view = ui_graph.view_of(r.panel)
    node = next(n for n in view.nodes if n.kind != "modifier" and n.id != nid
                and ui_graph.page_node(n) is None and ui_graph.drawn_node(st, n))
    r.panel.select_graph_node(node.id)
    d.run(d.wait(3))
    assert r.panel.graph_selected == node.id
    assert ui_graph._selection(st, st["view"])[1].id == node.id
    assert st["pane_drawn"] == ["selection"]

    # graph_selected follows the canvas with any section focused
    other = next(n.id for n in view.nodes if n.id not in (nid, node.id)
                 and n.kind != "modifier" and ui_graph.drawn_node(st, n))
    r.panel.go_page(PAGE_KEYS.index("system"))
    d.run(d.wait(2))
    st["select_node"] = other                          # the canvas's selection, no page moved
    d.run(d.wait(3))
    assert r.panel.graph_selected == other
    assert PAGE_KEYS[r.panel.page] == "system"

    # selecting by code does not move the view: the section being worked in stays
    r.panel.go_page(PAGE_KEYS.index("output"))
    d.run(d.wait(2))
    ui_graph.select_node(r.panel, "output.all")
    d.run(d.wait(2))
    assert ui_pane.showing(r.panel) == "output" and st["pane_drawn"] == ["output"]


def test_page_nodes_are_the_meta_controllers_nodes_with_a_section():
    """The Leap, a window, All outputs and the meta sections' param groups each name their
    section and have no open-on chip; every other node has no section, an analyzer's device
    node among them (its side pane is its own)."""
    V = graphview.VNode
    pages = [
        (V("device:leap", "device", "leap", ref=NS(kind="hands")), "hands"),
        (V("device:hands", "device", "hands", ref=NS(kind="hands")), "hands"),
        (V("device:leap", "device", "leap", placeholder=True,
           ports=[graphview.VPort("hand:left.y", "left.y", "out", addr="hand:left.y")]),
         "hands"),
        (V("render:output.2", "output", "output.2"), "output"),
        (V("render:output.all", "output", "All outputs"), "output"),
        (V("group:output", "group", "output"), "output"),
        (V("group:hands", "group", "hands"), "hands"),
    ]
    for n, key in pages:
        assert ui_graph.page_node(n) == key, n.id
        assert ui_graph.home_page(n) is None, n.id
        assert key in ui_pane.KEYS
    for n in (V("render:hands.1", "render", "hands"), V("render:hands.2", "render", "hands.2"),
              V("device:pad", "device", "pad"), V("device:apc40", "device", "apc40"),
              V("group:fx", "group", "fx"), V("group:tempo", "group", "tempo"),
              V("lfo.1", "lfo", "lfo 1"), V("render:channel.a", "channel", "a"),
              V("device:leap", "device", "leap", ref=NS(kind="kinect")),
              V("device:analyzer", "device", "analyzer", ref=NS(kind="analyzer")),
              V("group:band", "group", "band"), V("group:analyzer", "group", "analyzer"),
              V("device:apc40", "device", "apc40", placeholder=True,
                ports=[graphview.VPort("cc:0:16", "16", "out", addr="cc:0:16")])):
        assert ui_graph.page_node(n) is None, n.id
    assert ui_graph.home_page(V("group:fx", "group", "fx")) is None       # no FX page


def test_a_page_node_shows_its_section_in_place_of_the_selection(pane, monkeypatch):  # noqa: F811
    """A click on a page node selects it on the canvas and shows its section, with no ←
    chip; one selected by code while the selection is up shows its section too, as does
    the selection chip while one is selected. The history holds the sections, never a
    selection view of a page node, so ⌘[ walks back past them. A click on any other node
    shows the selection."""
    r, d = pane
    p, st = r.panel, _st(r)
    in_view(r)
    in_view(r, "render:output.all", at=(700, 300))       # a page node the canvas shows
    seen = node_point(monkeypatch, st)
    hist = p.history = ui.PageHistory(ui.view_of(p))

    def note(frames=1):
        for _ in range(frames):
            yield
            hist.note(ui.view_of(p))

    d.run(note(2))
    view = ui_graph.view_of(p)
    pages = {n.id: ui_graph.page_node(n) for n in view.nodes if ui_graph.page_node(n) is not None}
    assert {"render:output.all", "group:output", "group:hands"} <= set(pages)
    clicked = [pid for pid in pages if pid in seen["points"]]
    assert "render:output.all" in clicked
    nid, at = seen["node"]

    def shows(pid):
        key = pages[pid]
        assert p.graph_selected == pid, pid
        assert ui_pane.showing(p) == key and st["pane_drawn"] == [key], pid
        assert "pane.back" not in d.rects and "graph.side.open" not in d.rects
        d.run(d.click("pane.selection"), d.park(), note(2))
        assert ui_pane.showing(p) == key and p.graph_selected == pid

    for pid in clicked:
        d.run(d.click(at), note(3))                     # an ordinary node: its selection view
        assert p.graph_selected == nid and ui_pane.showing(p) == "selection"
        x, y = seen["points"][pid]
        d.run(d.click((x + 18, y)), d.park(), note(3))  # well inside its title
        shows(pid)
    for pid in (pid for pid in pages if pid not in clicked):    # off screen: by code
        p.select_graph_node(nid)
        d.run(note(4))
        d.run(d.click("pane.selection"), d.park(), note(2))
        assert p.graph_selected == nid and ui_pane.showing(p) == "selection"
        p.select_graph_node(pid)
        d.run(note(4))
        shows(pid)
    slot = PAGE_KEYS.index("graph")
    assert not [v for v in hist.visited if v[0] == slot and v[1] in pages]
    ui.go_view(p, hist.step(-1))                        # back from the last section: the node before
    d.run(note(4))
    assert ui_pane.showing(p) == "selection" and p.graph_selected == nid
    # an analyzer's device node is no page node: it shows the selection, its own pane
    list_analyzer(p)
    d.run(note(2))
    p.select_graph_node(ANALYZER_NODE)
    d.run(note(4))
    assert p.graph_selected == ANALYZER_NODE and ui_pane.showing(p) == "selection"


def test_open_on_shows_the_nodes_section_and_back_returns(pane):  # noqa: F811
    """A node's **open on …** shows its section at the pane's height, with a
    ← chip back to the node; a section the node does not lead to has none.
    An envelope's section is the sequencer's (SEQ), its strip open."""
    r, d = pane
    st = _st(r)
    envs = envelope.Envelopes()
    envelope.register(r.reg, envs, r.clock)
    r.router.use_bank(envs, r.clock)
    d.run(d.wait(1))
    node = ui_graph.view_of(r.panel).node("env.2")
    home = ui_graph.home_page(node)
    assert home is not None and home[0] == "seq"
    ui_graph.bring_on(r.panel, node)
    d.run(d.wait(3))
    assert ui_graph.drawn_node(st, node) and r.panel.graph_selected == node.id
    d.run(d.click("graph.side.open"), d.park(), d.wait(2))
    assert ui_pane.showing(r.panel) == home[0] and st["pane_drawn"] == [home[0]]
    assert "pane.back" in d.rects
    d.run(d.click("pane.back"), d.park(), d.wait(2))
    assert ui_pane.showing(r.panel) == "selection" and r.panel.graph_selected == node.id
    assert "pane.back" not in d.rects
    other = next(k for k in ui_pane.TABS if k not in ("selection", home[0]))
    d.run(d.click(f"pane.{other}"), d.park(), d.wait(1))
    assert "pane.back" not in d.rects


def test_a_hands_nodes_selection_is_its_own_block(pane, monkeypatch):  # noqa: F811
    """A selected hands node, the second as the first, shows its own block
    (`ghost_node`): its switch and, while on, its Style, Material and Draw;
    no other hands node's, none of the tracker's page (the room's Mirror), and
    no "open on" chip. With no note to read there is no "! more ▸" chip."""
    r, d = pane
    assert answered(r.panel, ui_graph.add_render(r.panel, "hands", None, (650.0, 80.0))) is None
    d.run(d.wait(2))
    r.reg["hands.2.on"].set(True)
    blocks = []
    real = ui_hands.ghost_node
    monkeypatch.setattr(ui_hands, "ghost_node",
                        lambda panel, node: (blocks.append(node), real(panel, node))[1])
    r.panel.select_graph_node("render:hands.2")
    d.run(d.wait(3))
    assert ui_pane.showing(r.panel) == "selection" and r.panel.graph_selected == "render:hands.2"
    assert blocks and set(blocks) == {"hands.2"}
    drawn = {k.split("##")[-1] for k in d.rects}
    assert {"hands.2.on", "hands.2.style", "hands.2.material", "hands.2.draw"} <= drawn
    assert not {"hands.1.on", "hands.mirror", "hands.2.more", "graph.side.open"} & drawn
    assert ui_graph.home_page(ui_graph.view_of(r.panel).node("render:hands.2")) is None


def test_an_lfo_nodes_view_is_its_whole_editor_its_scope_above_its_knobs(pane, monkeypatch):  # noqa: F811
    """A selected LFO shows the where line and the two-cycle scope of the
    LFO it stands for, then its knobs, and no "open on" chip: there is no LFO
    page to open."""
    r, d = pane
    r.router.use_lfos(r.lfos, r.clock)
    r.lfos.voice(2).sync = 4                          # 1/2: the where line names the tempo
    scoped, said = [], []
    real_scope, real_where = ui_lfo.scope, ui_lfo.where
    monkeypatch.setattr(ui_lfo, "scope", lambda lf, *a, **k: (scoped.append(lf),
                                                              real_scope(lf, *a, **k))[1])
    monkeypatch.setattr(ui_lfo, "where", lambda lf, bpm: said.append(real_where(lf, bpm))
                        or said[-1])
    d.run(d.wait(1))
    node = next(n for n in ui_graph.view_of(r.panel).nodes if n.id == "lfo.2")
    ui_graph.bring_on(r.panel, node)                  # the picker's LFO ▸ LFO 2
    d.run(d.wait(3))
    assert ui_pane.showing(r.panel) == "selection" and r.panel.graph_selected == "lfo.2"
    assert scoped and all(lf.sync == 4 and lf.depth == r.lfos.voice(2).depth for lf in scoped)
    assert said[-1].startswith("1/2 · 120 bpm · out ")
    assert "graph.side.open" not in d.rects and "lfo.2.depth" in d.rects
    assert ui_graph.home_page(next(n for n in ui_graph.view_of(r.panel).nodes
                                   if n.id == "lfo.2")) is None


def test_the_clock_is_on_the_head_whatever_the_pane_shows(pane):  # noqa: F811
    """Tempo is the meta controller's: the tap pad, the bpm steps, the meter and the
    trigger sit at GRAPH's head's right, drawn on every view the pane shows, and a
    press on the pad reaches the one clock."""
    r, d = pane
    for key in ("selection", "seq", "audio"):
        r.panel.go_page(PAGE_KEYS.index("graph" if key == "selection" else key))
        d.run(d.wait(2))
        assert ui_pane.showing(r.panel) == key
        for pid in (ui_tempo.TAP, ui_tempo.TRIGGER, ui_tempo.METER, f"{ui_tempo.BPM}.+",
                    f"{ui_tempo.BPM}.−"):
            assert pid in d.rects, (key, pid)
    assert "lfo" not in ui_pane.KEYS
    d.run(d.click(ui_tempo.TAP), d.park(), d.wait(1))
    assert len(r.clock.taps) == 1


def test_a_selected_effects_key_toggles_are_switches(pane, monkeypatch):  # noqa: F811
    from hyperspace import ui_fields
    r, d = pane
    st = _st(r)
    e = panel_edit(r.panel, step=False)
    assert e.add_node("effect", "acid") is None
    assert e.set_key("acid.1", True) is None
    d.run(d.wait(3))
    drawn: dict[str, str] = {}
    for how in ("switch", "knob_field", "radio"):
        real = getattr(ui_fields, how)

        def spy(panel, k, pid, *a, _real=real, _how=how, **kw):
            drawn[pid] = _how
            return _real(panel, k, pid, *a, **kw)
        monkeypatch.setattr(ui_fields, how, spy)
    r.panel.select_graph_node("render:acid.1")
    d.run(d.wait(4))
    assert st["pane_drawn"] == ["selection"] and r.panel.graph_selected == "render:acid.1"
    assert drawn["acid.1.slot.1.key.keep"] == drawn["acid.1.slot.1.key.invert"] == "switch"
    assert drawn["acid.1.slot.1.key.level"] == "knob_field" and drawn["acid.1.slot.1.key.measure"] == "radio"


def _fake_pick(monkeypatch, pick: dict[str, int]) -> None:
    """Every enum in `pick` (param id → index) is chosen the frame it is drawn:
    through imgui's combo, or, on the kit (`ui_fields.select`), its Select."""
    from hyperspace import ui_kit

    def chosen(label, cur, *a, **kw):
        pid = label.rpartition("##")[2]
        return (pid in pick, pick.get(pid, cur))
    monkeypatch.setattr(imgui, "combo", chosen)
    if ui_kit.ready() or ui_kit.enabled():
        I = ui_kit.mod("interact")
        real = I.select

        def select(ui, key, *a, **kw):
            out = real(ui, key, *a, **kw)
            return (str(pick[key]), out[1]) if key in pick else out
        monkeypatch.setattr(I, "select", select)


def _pad_pane(panel, pad):
    """The pad node's details, as GRAPH draws them in its side pane."""
    frame(panel, "graph")
    st = ui_graph._state(panel)
    n = graphview.VNode("device:pad", "device", "pad", ref=graphview.NodeRef(kind="gamepad", primary=True))

    def draw() -> None:
        ui_client.frame(panel)
        imgui.new_frame()
        imgui.begin("side", None)
        ui_graph._node_side(panel, st, st["view"], n)
        imgui.end()
        imgui.end_frame()
    settled(panel, draw)


def test_a_selected_pad_node_sets_its_dial_readings(tmp_path, monkeypatch):
    """The readings are enums: the pad node offers their choices, and picking one sets
    it (an enum row is a combo, never a slider, whose write an enum refuses)."""
    _fake_pick(monkeypatch, {"pad.dial.left": 1, "pad.dial.right": 0})
    with build_rig(tmp_path) as r:
        pad = ScriptedPad()
        r.panel.pad = pad
        _pad_pane(r.panel, pad)
        ui_client.frame(r.panel)                 # the picks land in the slot after the frame
        assert r.reg.dial_modes == {"L": "blend", "R": "petal"}


# a window of its own: the side pane's own window keeps a layout the Kinect's would reach
PANE_WINDOW = "kinect.pane.test"
OPEN = {k: "" for k in ("tilt", "led", "ir", "video", "restart", "reconnect", "auto_exposure",
                        "white_balance", "flicker")}


def radar_profile() -> tuple:
    """A radar profile: a person's width of readings at 2 m, a wall at 4 m, gaps."""
    p = [0] * kinect.RADAR_COLS
    for c in range(30, 42):
        p[c] = 2000
    for c in range(60, 80):
        p[c] = 4000
    p[5] = 9000                                   # past the radar's range
    return tuple(p)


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
                "focal": 575.0, "radar": radar_profile()}
        self.telemetry = kinect.Telemetry(**{**base, **tele})
        self.status = "connected"
        self.options = kinect.Options()
        self.asked: list[tuple] = []
        self.placed: list[dict] = []

    def request(self, kind, value=None):
        self.asked.append((kind, value))
        return ""

    def place(self, **kw):
        self.placed.append(kw)
        return ""


def _kinect_node(dev) -> graphview.VNode:
    return graphview.VNode(f"device:{dev.role}", "device", dev.role, ref=dev)


def _drawn(n: graphview.VNode) -> graphview.VNode:
    """Node `n` as the graph read hands the page: its `ref` the object's words."""
    return graphview.values(graphview.View(nodes=[n])).nodes[0]


@pytest.fixture()
def kinect_rig(tmp_path):
    with build_rig(tmp_path) as r:
        imgui.get_io().set_ini_filename("")           # these tests save no layout (imgui.ini)
        r.panel.desk = False
        ui_graph._state(r.panel)               # (made by a frame, below)
        frame(r.panel, "graph")
        yield r


def _node_side(rig, n) -> None:
    st = ui_graph._state(rig.panel)
    ui_client.frame(rig.panel)
    imgui.new_frame()
    imgui.begin(PANE_WINDOW)
    ui_graph._node_side(rig.panel, st, st["view"], n)       # must not raise
    imgui.end()
    imgui.end_frame()


def test_only_an_enabled_kinect_node_reaches_the_kinect_pane(kinect_rig, monkeypatch):
    """The Kinect's body is for a kinect device only: another kind's node, and a disabled
    kinect entry (an `OffDevice` that keeps its kind and has no panel), never reach it."""
    rig = kinect_rig
    calls = []
    monkeypatch.setattr(ui_kinect, "body", lambda panel, role, seen: calls.append((role, seen["status"])))
    for kind in ("gamepad", "midi", "hands", "osc", "cloud", ""):
        n = graphview.VNode(f"device:{kind or 'x'}", "device", kind or "x",
                            ref=NS(kind=kind, io=None))
        _node_side(rig, _drawn(n))
    assert calls == []
    assert ui_kinect.is_kinect_node(_kinect_node(Dev()))
    assert not ui_kinect.is_kinect_node(graphview.VNode("render:acid.1", "render", "acid", ref=Dev()))
    dev = Dev()
    rig.api.devices = rig.panel.devices = devices.DeviceRegistry(devices=[dev])
    for _ in range(3):                              # a read over the wire is answered a frame later
        _node_side(rig, _drawn(_kinect_node(dev)))
    assert calls and set(calls) == {("room", "connected")}

    calls.clear()
    reg = devices.DeviceRegistry([{"role": "room", "kind": "kinect", "enabled": False}],
                                 devices.Context())
    off = reg.get("room")
    assert off.kind == "kinect" and not hasattr(off, "telemetry")
    n = graphview.device_node(off)[0]
    assert not ui_kinect.is_kinect_node(n)
    rig.api.devices = rig.panel.devices = reg
    for _ in range(3):
        _node_side(rig, _drawn(n))
    assert calls == []


def test_app_frame_reads_the_stage_and_no_panel_object():
    """`app.frame` reads no panel: what it takes from the panel reaches it
    over the panel's client (its keys, ``app.restart``), and what it reads of
    the engine's stage is a name `app.Stage` has, which a stub alone would not
    prove."""
    tree = ast.parse(inspect.getsource(app.frame))
    reads = {(n.value.attr, n.attr) for n in ast.walk(tree)
             if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute)
             and isinstance(n.value.value, ast.Name) and n.value.value.id == "h"}
    assert not {a for o, a in reads if o == "panel"} and "panel" not in app.Host.__dataclass_fields__
    staged = {a for o, a in reads if o == "stage"}
    assert staged
    assert not staged - set(app.Stage.__dataclass_fields__)
