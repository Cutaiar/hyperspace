"""Helpers the GRAPH page edit tests of this part share: the section's wires,
and the canvas rigs that draw a patch and drag a node over its cables."""

from __future__ import annotations

from types import SimpleNamespace as NS

import frame_runs
from imgui_bundle import imgui
from support.graph_edit import _section
from support.graphview import views
from support.ui_shell import frame

from hyperspace import graph as G
from hyperspace import graphview, ui_graph
from hyperspace.outputs import Switches

FRAME0 = (("shape.1", "scene.geometry"),)
RUN = (*FRAME0, ("scene", "output.all.image"))
# every node at hand on one screen: the run along y = 0, the free node below
PLACES = {"render:scene": [0, 0], "render:output.all": [700, 0], "render:shape.1": [-800, 0],
          "render:camera.1": [-800, -400]}
# the camera the lift gives a file's scene (`tools/migration/cameraids.py`)
CAMERA = ("camera.1", "scene.camera")


def wires_of(rig) -> set[tuple[str, str]]:
    """The section's wires, less the scene's camera."""
    return {(w.src, w.dst) for w in rig.loaded_patch.graph.spec.wires} - {CAMERA}


def run_of(rig) -> tuple[str, ...]:
    """The effects into All outputs (the run, in wires)."""
    return G.run_back(rig.loaded_patch.graph.spec, "output.all.image")


def two_cable_rig(rig):
    """`scene -> acid -> output.all` and a free `wobble.2`, the page
    drawn once and its stubs placed by hand: scene 0-100, acid
    300-400, output.all at 600."""
    from support.loadable import put

    put(rig.lib.home, "Two", graph=frame_runs.as_saved(_section(
        *FRAME0, ("scene", "acid.1.image"), ("acid.1", "output.all.image"),
        nodes=[{"kind": "effect", "file": "wobble", "instance": 2}])))
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/7", "name": "Two", "values": {}, "graph": _section(*FRAME0, ("scene", "acid.1.image"), ("acid.1", "output.all.image"), nodes=[{"kind": "effect", "file": "wobble", "instance": 2}])}, {"schema": "x", "name": "Two", "values": {}, "graph": frame_runs.as_saved(_section(*FRAME0, ("scene", "acid.1.image"), ("acid.1", "output.all.image"), nodes=[{"kind": "effect", "file": "wobble", "instance": 2}]))})  # TEMP-EQ
    rig.lib.load("loadable", "Two")
    gs = rig.lib.loaded_patch.graph
    rig.panel.renderer = NS(_graph=G.build_graph(views(Switches()), gs.spec.wiring(),
                                                   effects=("acid", "wobble.2")))
    frame(rig.panel, "graph")
    st = ui_graph._state(rig.panel)
    st["pin_xy"] = {}                       # only these three nodes' stubs are drawn
    for nid, x in {"render:scene": 0.0, "render:acid.1": 300.0,
                   "render:output.all": 600.0}.items():
        st["pin_xy"][graphview.stub_out(nid)] = (x + 100.0, 0.0)
        st["pin_xy"][graphview.stub_in(nid)] = (x, 0.0)
    return st, st["view"], gs


def drag_rig(rig, monkeypatch, *pairs, nodes=(), effects=("acid", "wobble.2"), on=("acid.1",),
             layout=None):
    """The page drawn on loadable patch "Drag" - the wired frame of `pairs` and
    `nodes` - with a probe on `_moved` (the editor's origin and scale on
    screen, the press and the last plan lit); every node at `layout`'s
    place (canvas units) when given. Returns (the section, the probe)."""
    from support.loadable import put

    put(rig.lib.home, "Drag", graph=frame_runs.as_saved(_section(*pairs, nodes=nodes)),
        **({"layout": layout} if layout else {}))
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/7", "name": "Drag", "values": {}, "graph": _section(*pairs, nodes=nodes), **({"layout": layout} if layout else {})}, {"schema": "x", "name": "Drag", "values": {}, "graph": frame_runs.as_saved(_section(*pairs, nodes=nodes)), **({"layout": layout} if layout else {})})  # TEMP-EQ
    rig.lib.load("loadable", "Drag")
    gs = rig.lib.loaded_patch.graph
    rig.panel.renderer = NS(_graph=G.build_graph(views(Switches()), gs.spec.wiring(),
                                                   effects=effects))
    imgui.get_io().display_size = imgui.ImVec2(1600, 1000)
    rig.panel.desk = False
    # preset only: the full canvas has a params group over the free node's place
    ui_graph._state(rig.panel)["patch_only"] = True
    probe: dict = {}
    real = ui_graph._moved

    def moved(panel, st, view):
        from imgui_bundle import imgui_node_editor as ed
        o = ed.canvas_to_screen(imgui.ImVec2(0, 0))
        u = ed.canvas_to_screen(imgui.ImVec2(100, 0))
        probe.update(o=(o.x, o.y), k=(u.x - o.x) / 100.0, zoom=ed.get_current_zoom(),
                     press=st.get("press"), lit=st.get("onto_lit"))
        if st.get("onto_lit") is not None:      # the pointer's words, as this frame's view says them
            probe["words"] = ui_graph.drag_words(view, st["onto_lit"])
        return real(panel, st, view)
    monkeypatch.setattr(ui_graph, "_moved", moved)
    for e in on:
        if rig.reg.get(f"{e}.on") is not None:
            rig.reg[f"{e}.on"].set(True)
    for _ in range(4):
        frame(rig.panel, "graph")
    return gs, probe


def to_screen(probe, p):
    return (probe["o"][0] + p[0] * probe["k"], probe["o"][1] + p[1] * probe["k"])


def node_box(rig, nid):
    from imgui_bundle import imgui_node_editor as ed
    st = ui_graph._state(rig.panel)
    ed.set_current_editor(st["editor"])
    p = ed.get_node_position(ed.NodeId(ui_graph._id(st, "n:" + nid)))
    s = ed.get_node_size(ed.NodeId(ui_graph._id(st, "n:" + nid)))
    return (p.x, p.y), (s.x, s.y)


def cable_mid(rig, dst):
    """The drawn cable into pin `dst` and its midpoint (canvas units: the
    pins drawn this frame, a collapsed end's stub)."""
    st = ui_graph._state(rig.panel)
    view = st["view"]
    c = next(c for c in view.cables if c.dst_port == dst)
    s, d = graphview.node_of(view, c.src_port), graphview.node_of(view, c.dst_port)
    a = st["pin_xy"].get(c.src_port) or st["pin_xy"][graphview.stub_out(s)]
    b = st["pin_xy"].get(c.dst_port) or st["pin_xy"][graphview.stub_in(d)]
    return c, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def centre_on(rig, probe, point):
    """Pan so canvas `point` sits in the middle of the canvas on screen."""
    st = ui_graph._state(rig.panel)
    (x0, y0), (x1, y1) = st["seen_rect"]
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    px, py = st["pan"]
    st["pan"] = (px + mid[0] - point[0], py + mid[1] - point[1])
    for _ in range(4):
        frame(rig.panel)


def _cmd(down: bool) -> None:
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_super, down)
    io.add_key_event(imgui.Key.left_super, down)


def zoom_out(rig, probe, notches: int) -> None:
    """Cmd + wheel over the canvas's middle, `notches` clicks out."""
    st = ui_graph._state(rig.panel)
    (x0, y0), (x1, y1) = st["seen_rect"]
    io = imgui.get_io()
    io.add_mouse_pos_event(*to_screen(probe, ((x0 + x1) / 2, (y0 + y1) / 2)))
    frame(rig.panel)
    for _ in range(notches):
        _cmd(True)
        frame(rig.panel)
        io.add_mouse_wheel_event(0.0, -1.0)
        frame(rig.panel)
        _cmd(False)
        frame(rig.panel)
    # the smooth zoom settles: it is timed, not counted, so the same number of
    # frames carries it further on a slower machine. Run it out to where it
    # stops moving, which every machine agrees on.
    last, still = probe["zoom"], 0
    for _ in range(600):
        frame(rig.panel)
        now = probe["zoom"]
        still = still + 1 if abs(now - last) < 1e-4 else 0
        last = now
        if still >= 8:
            break


def drag_to(rig, probe, nid, centre_to, cmd=False, steps=12):
    """A real drag: press on node `nid`'s title, move so its box's centre
    ends at canvas `centre_to` (Cmd held through it when `cmd`), let go.
    Returns (what was pressed, the last plan lit)."""
    io = imgui.get_io()
    (px, py), (sx, sy) = node_box(rig, nid)
    # the middle of the title row, which no pin's hit rect reaches across:
    # once the canvas is zoomed out its top edge is a fraction of a screen
    # pixel from the node's own, too fine a target to press on purpose
    grab = (px + sx * 0.35, py + min(sy, graphview.HEAD_H) / 2)
    dx, dy = centre_to[0] - (px + sx / 2), centre_to[1] - (py + sy / 2)
    s0 = to_screen(probe, grab)
    k = probe["k"]
    io.add_mouse_pos_event(*s0)
    frame(rig.panel)
    frame(rig.panel)
    if cmd:
        _cmd(True)
        frame(rig.panel)
    io.add_mouse_button_event(0, True)
    frame(rig.panel)
    pressed = probe.get("press")
    if pressed is None:
        from imgui_bundle import imgui_node_editor as ed
        st = ui_graph._state(rig.panel)
        hp, hn = ed.get_hovered_pin().id(), ed.get_hovered_node().id()
        raise AssertionError(
            f"the press on {nid}'s title landed on nothing the canvas drags: "
            f"box={(px, py)}+{(sx, sy)} grab={grab} zoom={probe.get('zoom')} k={k} "
            f"hovered pin={hp}/{st['names'].get(hp)} node={hn}/{st['names'].get(hn)} "
            f"hot={st.get('pin_hot')} seen={st.get('seen_rect')} "
            f"display={tuple(imgui.get_io().display_size)} pins={sorted(st['pin_xy'])}")
    for i in range(1, steps + 1):
        u = i / steps
        io.add_mouse_pos_event(s0[0] + dx * k * u, s0[1] + dy * k * u)
        frame(rig.panel)
    frame(rig.panel)
    frame(rig.panel)
    lit = probe.get("lit")
    io.add_mouse_button_event(0, False)
    frame(rig.panel)
    if cmd:
        _cmd(False)
    frame(rig.panel)
    frame(rig.panel)
    io.add_mouse_pos_event(-1.0, -1.0)
    return pressed, lit


def free_node_rig(rig, monkeypatch, entry: dict, nid: str, *more, effects=("acid", "wobble.2")):
    """`shape -> scene -> output.all` with free node `entry` (`nid`)
    placed under the run, the canvas centred on the run's last cable."""
    gs, probe = drag_rig(rig, monkeypatch, *RUN, *more, nodes=[entry], effects=effects,
                         layout={**PLACES, nid: [250, 400]})
    _, mid = cable_mid(rig, "rin:output.all/image")
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    return gs, probe
