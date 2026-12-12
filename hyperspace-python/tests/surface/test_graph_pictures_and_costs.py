"""GRAPH's pictures, costs and words as a client reads them: a node's thumbnail, its
hue and the canvas's pictures by name, the renderer's GPU times and the effects that
do not compile as copies, and what the loaded patch wants that is not here."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from hyperspace import surface
from hyperspace.surface import pictures
from hyperspace.surface.refusal import BAD_COMMAND, ROLE


class Thumbs:
    """The renderer's GRAPH thumbnails (`PreviewTextures`), as far as a read reaches."""

    def __init__(self):
        self.wanted: list = []
        self.hues_on: list = []
        self.count, self.repainted, self.kept = 3, 1, 5

    def get(self, name):
        return NS(glo=11, size=(96, 54)) if name == "acid.1.slot.1" else None

    def size_of(self, name):
        return {"acid.1.slot.1": (1920, 1080), "scene": (640, 360)}.get(name)

    def shade(self, name):
        return 1.0 if name == "acid.1.slot.1" else 0.45

    def hue(self, name):
        return (0.25, 0.8) if name == "acid.1.slot.1" else None

    def want(self, ids):
        self.wanted.append(ids)

    def want_hues(self):
        self.hues_on.append(True)

    def stop_hues(self):
        self.hues_on.append(False)


class Preview:
    """A panel window's `Preview`: its texture, and the frames it was asked for."""

    def __init__(self, glo=0, own=False):
        self.tex = NS(glo=glo, size=(1280, 720)) if glo else None
        self.own, self.asked = own, 0

    def want(self):
        self.asked += 1


def _stats():
    return {"gpu_ms": {"acid.1.slot.1": 2.5, "acid.1.write": 0.5}, "gpu_owner": {"acid.1.write": "acid.1"},
            "gpu_note": "", "gpu_ran": frozenset({"acid.1.slot.1"}), "gpu_free": frozenset(),
            "gpu_built": frozenset({"acid.1.slot.1", "scene"})}


@pytest.fixture()
def api():
    renderer = NS(thumbs=Thumbs(), stats=_stats(), gpu_watch=False)
    s = surface.Surface(deck=NS(reg={}, table=None, renderer=renderer))
    s.preview, s.monitor = Preview(7), Preview(9)
    s.me = s.hello("panel", role=surface.PANEL)
    return s


def test_a_node_picture_is_its_thumbnail_handle_its_sizes_and_its_shade(api):
    got = api.picture(api.me, pictures.NODE, "acid.1.slot.1")
    assert got == {"glo": 11, "uv0": (0.0, 1.0), "uv1": (1.0, 0.0), "size": (96, 54),
                   "made_from": (1920, 1080), "shade": 1.0}
    # copied once, its texture let go since: its size and its shade, no handle
    assert api.picture(api.me, pictures.NODE, "scene") == {
        "glo": 0, "uv0": (0.0, 1.0), "uv1": (1.0, 0.0), "size": None,
        "made_from": (640, 360), "shade": 0.45}
    assert api.picture(api.me, pictures.NODE, "nothing.1") is None
    assert api.picture(api.me, pictures.HUE, "acid.1.slot.1") == {"hue": (0.25, 0.8)}
    assert api.picture(api.me, pictures.HUE, "scene") is None
    assert api.thumbnails(api.me) == {"copied": 3, "repainted": 1, "kept": 5}


def test_a_node_ask_names_how_each_is_found_and_a_hue_ask_switches_the_hues(api):
    th = api.deck.renderer.thumbs
    assert api.ask_pictures(api.me, pictures.NODE, {"acid.1.slot.1": "card", "scene": "scene"}) is None
    assert api.ask_pictures(api.me, pictures.NODE, ["scene"]) is None
    assert th.wanted == [{"acid.1.slot.1": "card", "scene": "scene"}, ["scene"]]
    assert api.ask_pictures(api.me, pictures.NODE, {"scene": 3}).code == BAD_COMMAND
    api.ask_pictures(api.me, pictures.HUE, ["on"])
    api.ask_pictures(api.me, pictures.HUE, [])
    assert th.hues_on == [True, False]


def test_the_canvas_pictures_are_the_panel_windows_previews(api):
    assert api.picture(api.me, pictures.CANVAS, "backdrop")["glo"] == 7
    assert api.picture(api.me, pictures.CANVAS, "on_air") == {
        "glo": 9, "uv0": (0.0, 1.0), "uv1": (1.0, 0.0), "size": (1280, 720)}
    assert api.picture(api.me, pictures.CANVAS, "output")["glo"] == 7
    # the backdrop the Canvas node's own picture: output 1 is what is on air's
    api.preview.own = True
    assert api.picture(api.me, pictures.CANVAS, "output")["glo"] == 9
    api.ask_pictures(api.me, pictures.CANVAS, ["backdrop", "output", "on_air"])
    assert (api.preview.asked, api.monitor.asked) == (1, 2)
    api.monitor.tex = None
    assert api.picture(api.me, pictures.CANVAS, "on_air") is None
    assert api.picture(api.me, pictures.CANVAS, "inset").code == BAD_COMMAND


def test_off_air_output_1_is_nothing_while_the_backdrop_is_the_canvas_nodes_own(api):
    one, two = NS(), NS()
    api.deck.meta = NS(decks=(one, two), panel=two, on_air=one)
    api.preview.own = True
    assert api.picture(api.me, pictures.CANVAS, "output") is None
    api.preview.own = False
    assert api.picture(api.me, pictures.CANVAS, "output")["glo"] == 7


def test_graphs_pictures_are_the_panels_alone(api):
    them = api.hello("telephone", role=surface.PERFORMER)
    for kind in (pictures.NODE, pictures.HUE, pictures.CANVAS):
        assert api.picture(them, kind, "backdrop").code == ROLE
        assert api.ask_pictures(them, kind, ["backdrop"]).code == ROLE
    assert api.thumbnails(them).code == ROLE
    assert api.costs(them, watch=True).code == ROLE and not api.deck.renderer.gpu_watch
    assert api.node_lines(them, "render:scene").code == ROLE
    # only a node ask maps its ids to how each is found
    assert api.ask_pictures(api.me, pictures.CANVAS, {"backdrop": "x"}).code == BAD_COMMAND


def test_the_costs_are_copies_and_a_watch_asks_the_renderer_for_what_each_made(api):
    r = api.deck.renderer
    got = api.costs(api.me)
    assert got["ms"] == {"acid.1.slot.1": 2.5, "acid.1.write": 0.5}
    assert got["owner"] == {"acid.1.write": "acid.1"} and got["note"] == ""
    assert got["made"]["gpu_ran"] == {"acid.1.slot.1"} and "scene" in got["made"]["gpu_built"]
    assert not r.gpu_watch
    got["ms"]["acid.1.slot.1"] = 99.0
    assert r.stats["gpu_ms"]["acid.1.slot.1"] == 2.5            # the renderer's own untouched
    api.costs(api.me, watch=True)
    assert r.gpu_watch
    del r.stats["gpu_ran"]
    assert api.costs(api.me)["made"] is None                    # nobody asked last frame
    bare = surface.Surface(deck=NS(reg={}, table=None))
    assert bare.costs(bare.hello("panel", role=surface.PANEL)) is None


def test_the_effects_that_do_not_compile_are_named_with_why(api):
    errors = {"acid.1": "line 3: no such uniform", "wave.1": ""}
    chain = NS(state=NS(specs={"acid.1": 0, "wave.1": 0, "glow.1": 0}),
               error=lambda name: errors.get(name, "") if name != "glow.1" else 1 / 0)
    api.deck.renderer.fx = chain
    assert api.effect_errors(api.me) == {"acid.1": "line 3: no such uniform"}
    del api.deck.renderer.fx
    assert api.effect_errors(api.me) == {}


def test_the_wanted_windows_are_those_the_patch_wires_that_nothing_shows():
    from hyperspace import graph as G
    from hyperspace import graphview

    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "output.6.image"},
                                                      {"from": "scene", "to": "output.2.image"}]})
    lp = NS(graph=NS(spec=spec), bus=None)
    slots = [NS(n=2, opened=True, missing="")]
    s = surface.Surface(deck=NS(reg={}, table=None, loaded_patch=lp, outputs=slots))
    me = s.hello("panel", role=surface.PANEL)
    assert s.wants(me) == {"chip": None, "lines": [],
                           "windows": [graphview.WINDOW_WANTED.format(n=6)]}
    assert s.wants(s.hello("telephone", role=surface.PERFORMER)).code == ROLE


@pytest.fixture()
def deck_rig(tmp_path):
    from support.undo import boot

    from hyperspace import undo

    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.me = r.api.hello("panel", role=surface.PANEL)
    yield r
    undo.install(None)


def test_the_read_says_its_landing_and_each_nodes_picture_and_lines(deck_rig):
    from hyperspace import graph as G
    from hyperspace import graphview

    r = deck_rig
    view = r.api.graph(r.me)
    assert view.landing == (1, (r.deck.loaded_patch.landing or (None,))[0])
    assert view.epoch == r.api.graph_epoch(r.me)
    assert all(n.picture == G.picture_of(getattr(n.ref, "name", None) or n.id.partition(":")[2])
               for n in view.nodes)
    assert G.picture_of("acid.1") == "acid.1.slot.1"          # an effect's: its slot 1's
    assert all(v == graphview.pin_picture(view, k) for k, v in view.pin_pictures.items())
    # a node's collapsed lines, as the engine's view holds them now; none for no node
    n = next(n for n in view.nodes if n.kind == "env")
    assert r.api.node_lines(r.me, n.id) == graphview.summary(n)
    assert r.api.node_lines(r.me, "no.such.node") is None


def test_a_surface_of_one_deck_reads_the_deck_the_panel_is_on(deck_rig):
    r = deck_rig
    r.deck.meta = type("Meta", (), {"decks": (object(), object())})()
    r.deck.meta.panel = r.deck.meta.decks[1]
    assert r.api.graph(r.me).landing[0] == 2


def test_holds_says_what_the_loadable_patch_holds_and_the_epoch_moves_with_a_landing(deck_rig):
    r = deck_rig
    view = r.api.graph(r.me)
    frame = next(n for n in view.nodes if n.id.startswith("render:") and n.kind == "render")
    assert r.api.holds(r.me, frame.id)
    assert not r.api.holds(r.me, "render:acid.99")
    assert r.api.holds(r.me, "device:apc40")          # no node of the patch's: held
    assert r.api.holds(r.me, 3).code == BAD_COMMAND
    was = r.api.graph_epoch(r.me)
    lp = r.deck.loaded_patch
    lp.graph.land(lp.graph.spec, lp.graph.spec.to_json())
    assert r.api.graph_epoch(r.me) > was
