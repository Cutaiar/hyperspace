"""Graph-page test helpers: window views, a fake device adapter and the
node-editor probe."""

from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed

from hyperspace import devices, ui_graph
from hyperspace.outputs import OutputDraw


def views(*sw):
    return [OutputDraw(s, (640, 360)) for s in sw]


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
