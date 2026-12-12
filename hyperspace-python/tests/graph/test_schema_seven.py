"""Nothing loads that isn't in the file — the current schema.

- A current file is read as it is: nothing is added, a section-less (or
  empty) one is black and the strip says so, a refused wire is dropped and
  said.
- An effect exists only where the section names it (`FxState.hold`):
  absent from the build, the FX page and the registry otherwise.
- An old frame's `into` / `after` are the wires they stood for (`placed_wires`); a
  `/7` frame reads no placement key.
- Every declared hands entry is written; it holds no blend (`laid` is refused).
- `/4`–`/6` are lifted by the tool's one-way migration to `/7`
  (`graphmigrate.seven`) — and a current file is never migrated, so a
  migrated wire the owner cuts stays cut through a save and a reload.
"""

from __future__ import annotations

import json

import pytest

from hyperspace import framewords, graphview, loadable
from hyperspace import graph as G
from hyperspace.headless import make_app
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.surface import effects as fx_ends
from tools.migration import graphmigrate as M
from tools.migration import loadables
from tools.migration import oldsection as O

SIZE = (240, 150)
SEVEN = loadable.SAVE_SCHEMA    # the schema a load reads, read as it is
SAVED = M.SAVE_SCHEMA           # what a save writes
# the `/7` frame a section-less old loadable patch is lifted to (`wired_of(Wiring())`;
# its look-back off in the old values — none drawn): the hands and their
# guide on All outputs' own ports, which the later rungs make composites
SEVENTH = [("shape.1", "scene.geometry"), ("scene", "output.all.image"),
         ("hands.1.layer", "output.all.hands"), ("hands.1.layer", "output.all.guide"),
         ("pattern.1", "shape.1.faces"), ("hands.1", "hands.1.layer.hands")]


def _views(n: int = 2) -> list[OutputDraw]:
    return [OutputDraw(Switches(), SIZE) for _ in range(n)]


def _pairs(section: dict) -> list[tuple[str, str]]:
    return [(w["from"], w["to"]) for w in section.get("wires") or []]


def _app_with(tmp_path, name: str, doc: dict):
    """The headless app with `doc` as the user's loadable patch `name`, loaded."""
    app = make_app(tmp_path / "home")
    folder = tmp_path / "home" / loadable.GROUP
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({"name": name, **doc}))
    app.lib.load(loadable.GROUP, name)
    return app


def _build(app, n: int = 2) -> G.Graph:
    gs = app.loaded_patch.graph
    return G.build_graph(_views(n), gs.wiring, tuple(sorted(gs.fx.specs)))


# ---------------------------------------------------------------- a /7 is read as it is

@pytest.mark.parametrize("graph", [None, {}, {"frame": "wired"}])
def test_a_section_less_seven_loads_black_and_says_so(tmp_path, graph):
    """No section, an empty one or the bare marker: the empty frame — the
    outputs and nothing else, no effect held — and the strip's note says
    so. Nothing is filled in."""
    doc = {"schema": SEVEN, "values": {"shape.1.bright": 1.0},
           **({"graph": graph} if graph is not None else {})}
    app = _app_with(tmp_path, "bare", doc)
    gs = app.loaded_patch.graph
    assert loadable.NO_GRAPH_SAID in app.loaded_patch.notes
    assert gs.wiring.wires == ()
    g = _build(app)
    assert all(isinstance(n, G.Output) for n in g.nodes.values()), list(g.nodes)
    assert gs.fx.specs == {}                           # no effect exists
    assert not [p.id for p in app.reg if p.id.startswith("acid.1.")]
    saved = app.loaded_patch.document("bare")
    assert saved["schema"] == SAVED
    assert saved["graph"] == {"frame": "wired", "nodes": []}


def test_the_renderer_and_the_canvas_draw_nothing_unasked():
    """`Renderer.wiring`'s own is the empty frame (`EMPTY`); `build_graph`
    builds nothing for None; an old loadable patch's words are wired by the
    migration (`wired_wiring`); a GRAPH edit with nothing landed starts
    from the empty frame."""
    g = G.build_graph(_views(1), None)
    assert all(isinstance(n, G.Output) for n in g.nodes.values())
    assert G.Wiring() == G.EMPTY
    w = M.wired_wiring(O.OldWiring())
    assert isinstance(w, G.Wiring)
    # (the factory frame: the hands and their guide laid over the scene)
    camera = ("camera.1", "scene.camera")
    assert sorted({(x.src, x.dst) for x in w.wires} - {camera}) == sorted(
        set(_pairs(framewords.FACTORY_SECTION)) - {camera})
    assert graphview._frame_doc(None) == G.read_graph({"frame": "wired"}).to_json()
    assert graphview.frame_of(None).wires == ()


@pytest.mark.empty_frame
def test_the_apps_renderer_starts_on_the_empty_frame():
    """The renderer's own wiring is `graph.EMPTY` until a loadable patch lands one
    (the tests' conftest hands bare renderers today's frame; this one is
    the app's)."""
    moderngl = pytest.importorskip("moderngl")
    try:
        ctx = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    from hyperspace.render import Renderer

    try:
        assert Renderer(ctx).wiring is G.EMPTY
    finally:
        ctx.release()


def test_a_refused_wire_in_a_seven_is_dropped_with_a_note_not_defaulted(tmp_path):
    """A wire this build refuses (no such port) is dropped and said; the
    port it went into is not given a default, and a save writes what runs."""
    section = {"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"},
        {"from": "scene", "to": "output.all.teapot"}]}
    app = _app_with(tmp_path, "refused", {"schema": SEVEN, "values": {}, "graph": section})
    notes = [n for n in app.loaded_patch.notes if n.startswith("graph: wire")]
    assert len(notes) == 1 and "teapot" in notes[0] and notes[0].endswith("; dropped")
    gs = app.loaded_patch.graph
    assert [(w.src, w.dst) for w in gs.wiring.wires] == [("shape.1", "scene.geometry")]
    assert _pairs(app.loaded_patch.document("refused")["graph"]) == [("shape.1", "scene.geometry")]


def test_a_current_file_is_never_migrated_or_filled_in(tmp_path):
    """A current frame with no pattern wire, no cover and no hands wire
    loads with none of them (the migration's hidden edges are an old
    file's). Its look-back, which the tool retires at any version, is public
    parts — Fade → Resize → Delay ═► Trail where its picture went, no Cut (no
    occluder or cover wired), said in the look-back's own note; nothing
    else is added, and the app's load says nothing."""
    section = {"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"},
        {"from": "scene", "to": "lookback.image"},
        {"from": "lookback", "to": "output.all.image"}]}
    got = loadables.migrate({"schema": SEVEN, "values": {}, "graph": section})
    assert got.notes and all(M.is_parts_note(n) for n in got.notes)
    app = _app_with(tmp_path, "lean", got.doc)
    assert app.loaded_patch.notes == []
    got = _pairs(app.loaded_patch.document("lean")["graph"])
    assert sorted(got) == sorted([
        ("shape.1", "scene.geometry"), ("scene", "fade.1.slot.1.image"),
        ("fade.1.slot.1", "resize.1.image"), ("resize.1", "delay.1.image"),
        ("delay.1", "trail.1.slot.1.stack"), ("trail.1.slot.1", "output.all.image")])


# ---------------------------------------------------------------- effects only where named

def test_an_effect_not_in_a_seven_section_is_absent_everywhere(tmp_path):
    """Acid is wired; palette is not in the section, though the file holds
    its values: palette has no params (its values are unknown ids, said),
    no node in the build and no row on the FX page; acid has all three."""
    section = {"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"},
        {"from": "scene", "to": "acid.1.slot.1.image"},
        {"from": "acid.1.slot.1", "to": "output.all.image"}]}
    values = {"acid.1.on": True, "palette.1.on": True, "palette.1.mix": 1.0}
    app = _app_with(tmp_path, "one-fx", {"schema": SEVEN, "values": values, "graph": section})
    gs = app.loaded_patch.graph
    assert set(gs.fx.specs) == {"acid.1"} and "palette" in gs.fx.files
    assert "acid.1.on" in app.reg and "palette.1.on" not in app.reg
    assert any("unknown id" in n and "palette.1" in n for n in app.loaded_patch.notes)
    effects = {n.effect for n in _build(app).nodes.values() if isinstance(n, G.Effect)}
    assert effects == {"acid.1"}
    listed = {name for _, names in fx_ends.groups(gs.spec) for name in names}
    assert listed == {"acid.1"}
    assert not any(k.startswith("palette.1.") for k in app.loaded_patch.document("one-fx")["values"])


def test_the_migration_drops_the_values_of_effects_not_in_the_section():
    """An old loadable patch's off effect is in no run: at migration its values go
    (it no longer exists); a live one keeps its values and its wires."""
    doc = {"schema": "hyperspace.preset/2", "values": {
        "fx.on": True, "acid.1.on": True, "acid.1.bend": 0.2,
        "palette.1.on": False, "palette.1.hue_from": 10.0}}
    out, _ = M.seven(doc, {"acid": (10, 1.0), "palette": (20, 1.0)})
    assert out["schema"] == M.WIRED_SCHEMA
    assert out["values"] == {"fx.on": True, "acid.1.on": True, "acid.1.bend": 0.2}
    assert ("scene", "acid.1.image") in _pairs(out["graph"])     # (no look-back)


# ---------------------------------------------------------------- old files, one way

def test_an_old_section_less_loadable_migrates_to_todays_frame():
    """A `/2` with no section is lifted to `/7` with each hidden edge a
    wire, and by the whole ladder to the factory frame: the hands laid over
    the scene by one composite and their guide by a second, into All
    outputs' picture."""
    old = {"schema": "hyperspace.preset/2", "values": {}}
    out, notes = M.seven(old, {})
    assert out["schema"] == M.WIRED_SCHEMA and notes == []
    assert sorted(_pairs(out["graph"])) == sorted(SEVENTH)
    got = loadables.migrate(old).doc
    assert got["schema"] == SEVEN
    assert sorted(_pairs(got["graph"])) == sorted(_pairs(framewords.FACTORY_SECTION))
    spec = G.read_graph(got["graph"])
    assert spec.notes == ()
    assert spec.composites() == (G.CompositeAt(), G.CompositeAt(2))


def test_a_seven_frame_reads_no_placement():
    """`after` / `into` in a `/7` frame: refused in words. The migration
    alone reads it."""
    section = {"frame": "wired", "nodes": [{"kind": "effect", "file": "palette",
                                            "after": "scene"}],
               "wires": [{"from": "shape.1", "to": "scene.geometry"},
                         {"from": "scene", "to": "output.all.image"}]}
    with pytest.raises(G.GraphError, match="effect node: no key 'after'"):
        G.read_graph(section)
    assert O.read(section, placements=True).effects[0].where == ("after", "scene")
    assert not hasattr(G, "_place") and not hasattr(G, "_place_one")


def test_every_declared_hands_entry_is_written_and_holds_no_blend():
    """A wired frame writes every declared hands node — none is there
    undeclared, the first neither; an entry's `laid` is refused in words
    (the blend is the composite's that lays the layer)."""
    got = G.read_graph({"frame": "wired"}).to_json()
    assert got["nodes"] == []
    got = G.read_graph({"frame": "wired", "nodes": [
        {"kind": "hands", "instance": 2, "draw": "lines"}]}).to_json()
    assert got["nodes"] == [{"kind": "hands", "instance": 2, "draw": "lines"}]
    with pytest.raises(G.GraphError, match="hands node: no key 'laid'"):
        G.read_graph({"frame": "wired", "nodes": [
            {"kind": "hands", "instance": 2, "draw": "lines", "laid": "depth"}]})
