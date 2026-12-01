"""Graph-page test helpers: window views, an effect stack wiring, a fake
device adapter and the node-editor probe."""

from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed

from hyperspace import devices, ui_graph
from hyperspace import graph as G
from hyperspace.outputs import View
from tools.migration.graphmigrate import wired_wiring  # noqa: F401


def views(*sw):
    return [View(s, (640, 360)) for s in sw]


def stacked(effects, wiring=None) -> G.Wiring:
    """`wiring` (None: the default) with `effects` its run — those no wire
    or placement of it takes, in the order given: what the order-built
    stack ran for a wiring that said no run, and what a load lands for an
    old loadable patch with them on (a graph fixture says its run)."""
    from dataclasses import replace

    wiring = wiring if wiring is not None else G.Wiring()
    if wiring.run is not None:
        return wiring
    taken = {e.name for e in wiring.placed}
    taken |= {n for w in wiring.wires if not G.is_aux(w) for n in (w.src, w.node)
              if G.wire_node_kind(n) == "effect"}
    return replace(wiring, run=tuple(e for e in effects if e not in taken))


class FakeDevice(devices.Base):
    def __init__(self, role, kind, schemes, ports, *, connected=True):
        super().__init__(role, io=object() if connected else None)
        self.kind = kind
        self.schemes = self.feeds = schemes
        self._ports = ports

    @property
    def sources(self):
        return self._ports if self.io is not None else ()


def _in_editor(rig, fn):
    """Run `fn` on the panel's editor context inside a frame (what a
    click on the canvas would do)."""
    st = ui_graph._state(rig.panel)
    imgui.new_frame()
    imgui.begin("probe")
    ed.set_current_editor(st["editor"])
    ed.begin("##graph", imgui.ImVec2(400, 400))
    fn()
    ed.end()
    imgui.end()
    imgui.end_frame()
