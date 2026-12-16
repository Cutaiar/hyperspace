"""What GRAPH's side pane reaches through the control API: a point cloud's
device (``cloud_device``) and a switch over the channels (``switch_channels``),
graph verbs that land through the edit layer as one undo step, asked dry
first, refused in the edit layer's words and refused whole once the graph
has moved; the words the graph read carries for the pane (`NodeWords`,
`VCable.words`); a shape's wireframe as a picture by name (``wire``); and
where a shape's view is inside its fractal (`Surface.dive`)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import graph as rgraph
from hyperspace import graphmodel, graphview, surface, undo
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_COMMAND, NO_NODE, REFUSED, ROLE, STALE_EPOCH

DEVICE = "room"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *cmds, **kw):
    got = []
    r.cd.send(c, Batch(c.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _cloud(r) -> str:
    e = graphview.Edit(graph=r.loaded_patch.graph)
    assert graphview.render_add(e, "cloud") is None
    return e.added


def _channel(r) -> None:
    assert graphview.render_add(graphview.Edit(graph=r.loaded_patch.graph), "channel") is None


def _device(r, cloud: str) -> str:
    return graphview.cloud_device(graphview.Edit(graph=r.loaded_patch.graph), cloud)


# ---- cloud_device

def test_a_clouds_device_lands_as_one_step_that_undoes(rig):
    cloud = _cloud(rig)
    before = rig.loaded_patch.graph.doc
    got = _send(rig, rig.panel, Command("cloud_device", cloud, {"device": DEVICE}),
                label="point it", epoch=rig.api.epoch_of(rig.deck))
    assert got.ok, got.refusal
    assert _device(rig, cloud) == DEVICE
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: point it"
    assert _send(rig, rig.panel, Command("cloud_device", cloud, {"device": ""})).ok
    assert _device(rig, cloud) == ""
    rig.undo.undo()
    assert _device(rig, cloud) == DEVICE
    rig.undo.undo()
    assert rig.loaded_patch.graph.doc == before


def test_a_clouds_device_is_asked_dry_and_refused_in_words(rig):
    cloud = _cloud(rig)
    before = rig.loaded_patch.graph.doc
    assert _send(rig, rig.panel, Command("cloud_device", cloud, {"device": DEVICE}), dry=True).ok
    assert rig.loaded_patch.graph.doc == before
    gone = _send(rig, rig.panel, Command("cloud_device", "cloud.9", {"device": DEVICE}))
    assert not gone.ok and gone.refusal.code == NO_NODE
    assert gone.refusal.words == graphview.CLOUD_NO_SUCH.format(cloud="cloud.9")
    performer = _send(rig, rig.api.hello("telephone"), Command("cloud_device", cloud, {"device": ""}))
    assert not performer.ok and performer.refusal.code == ROLE
    assert isinstance(Command.from_json({"verb": "cloud_device", "id": cloud, "device": 3}),
                      surface.Refusal)
    stale = _send(rig, rig.panel, Command("cloud_device", cloud, {"device": DEVICE}),
                  epoch=rig.api.epoch_of(rig.deck) - 1)
    assert not stale.ok and stale.refusal.code == STALE_EPOCH
    assert rig.loaded_patch.graph.doc == before


# ---- switch_channels

def test_a_switch_over_the_channels_lands_as_one_step_and_names_the_switch(rig):
    _channel(rig)
    before = rig.loaded_patch.graph.doc
    assert _send(rig, rig.panel, Command("switch_channels", "pattern.1.media"), dry=True).ok
    assert rig.loaded_patch.graph.doc == before
    got = _send(rig, rig.panel, Command("switch_channels", "pattern.1.media"),
                label="switch it", epoch=rig.api.epoch_of(rig.deck))
    assert got.ok, got.refusal
    added = got.results[0]["added"]
    assert added in {sw.name for sw in rig.loaded_patch.graph.spec.switches}
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: switch it"
    rig.undo.undo()
    assert rig.loaded_patch.graph.doc == before


def test_a_switch_over_the_channels_is_refused_in_the_edit_layers_words(rig):
    before = rig.loaded_patch.graph.doc
    no = _send(rig, rig.panel, Command("switch_channels", "output.1.image"))
    assert not no.ok and no.refusal.code == REFUSED
    assert no.refusal.words == graphview.CHANNEL_SWITCH_REFUSAL
    stale = _send(rig, rig.panel, Command("switch_channels", "pattern.1.media"),
                  epoch=rig.api.epoch_of(rig.deck) - 1)
    assert not stale.ok and stale.refusal.code == STALE_EPOCH
    assert rig.loaded_patch.graph.doc == before


# ---- a route's × names its row

def test_unroute_takes_out_only_the_row_its_switch_names(rig):
    rig.table.set_routes([])
    awake = Binding("lfo:1", "shape.1.bright", "push", 0.5)
    asleep = Binding("lfo:1", "shape.1.bright", "push", 0.2, enabled=False)
    rig.table.add(awake)
    rig.table.add(asleep)
    got = _send(rig, rig.panel, Command("unroute", "shape.1.bright",
                                        {"source": "lfo:1", "op": "push", "enabled": False}))
    assert got.ok, got.refusal
    assert got.results[0]["removed"] == 1
    assert [b for b in rig.table.routes() if b.target == "shape.1.bright"] == [awake]


# ---- the read's words

def test_the_read_says_what_the_side_pane_says_of_a_node_and_a_cable(rig, monkeypatch):
    monkeypatch.setattr(rgraph, "cloud_roles", lambda source: (DEVICE,))
    cloud = _cloud(rig)
    assert _send(rig, rig.panel, Command("cloud_device", cloud, {"device": "gone"})).ok
    _channel(rig)
    assert _send(rig, rig.panel, Command("switch_channels", "pattern.1.media")).ok
    rig.table.add(Binding("lfo:1", "shape.1.bright", "push", 0.5))
    _frame(rig, SETTLE)
    view = rig.api.graph(rig.panel)
    words = view.node(f"render:{cloud}").words
    assert (words.device, words.devices, words.listed) == ("gone", (DEVICE, "gone", ""), (DEVICE,))
    sw = next(n for n in view.nodes if graphmodel.is_a(n.ref, "SwitchNode"))
    name = sw.ref.name
    assert sw.words.switch == f"{name}.select"
    assert sw.words.inputs == tuple(f"rin:{name}/{p}" for p in rgraph.SWITCH_PORTS)
    route = next(c for c in view.cables if c.kind == "route" and c.ref.target == "shape.1.bright")
    assert route.words.endswith("→ shape.1.bright") and route.held == ""
    shape = next(n for n in view.nodes if graphmodel.is_a(n.ref, "Shape"))
    assert shape.words.head and shape.words.canvas


# ---- the wireframe and the dive

class Renderer:
    """What the ``wire`` picture reaches of a `Renderer`."""

    def __init__(self):
        self.wire_asked = None
        self.tex = SimpleNamespace(glo=7)

    def want_wire(self, px, name):
        self.wire_asked = (px, 0.0, name)

    def wire_texture(self):
        return self.tex


def test_a_shapes_wireframe_is_a_picture_by_name_while_asked(rig):
    rig.deck.renderer = r = Renderer()
    assert rig.api.picture(rig.panel, "wire", "shape.1") is None
    assert rig.api.ask_pictures(rig.panel, "wire", ["shape.1:96"]) is None
    assert r.wire_asked == (96, 0.0, "shape.1")
    assert rig.api.picture(rig.panel, "wire", "shape.1") == {
        "glo": 7, "uv0": (0.0, 1.0), "uv1": (1.0, 0.0)}
    assert rig.api.picture(rig.panel, "wire", "shape.2") is None
    r.tex = None
    assert rig.api.picture(rig.panel, "wire", "shape.1") is None


def test_a_shapes_dive_is_read_as_values_by_the_panel_alone(rig):
    rig.deck.view.nodes["shape.1"].dive = SimpleNamespace(path=[3, 1], inside=True)
    assert rig.api.dive(rig.panel, "shape.1") == {"path": [3, 1], "inside": True}
    assert rig.api.dive(rig.panel, "shape.9") is None
    assert rig.api.dive(rig.api.hello("telephone"), "shape.1").code == ROLE
    assert rig.api.dive(rig.panel, "").code == BAD_COMMAND
    assert rig.api.deck_number(rig.panel) == 1
