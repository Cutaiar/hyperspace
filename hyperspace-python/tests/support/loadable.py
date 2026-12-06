"""Loadable-patch rigs: the app's construction order over a tmp home, the
bare registry, and a user patch file written as the tool lifts it."""

import copy
import json
from types import SimpleNamespace

from conftest import opened_last
from lifted import lifted

from hyperspace import envelope, framewords, lfo, loadable, routing, sequencer, tempo
from hyperspace import graph as G
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router, bindings_path
from hyperspace.view import ViewState


def boot(home, show: str | None = None):
    """The app's construction order (app.main), headless, over `home`, which
    opens `show` last when one is named."""
    if show:
        opened_last(home, show)
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    view = ViewState()
    lib = Library(home, period=0.0)
    reg = build_registry(view, control, audio, lib.install, fx=FxState())
    lib.on_layout("band", control.apply_layout, control.layout_values)
    lib.extra("band", lambda: {"layout": chain.layout()})
    control.library = lib
    clock = tempo.Clock(now=lambda: 0.0)
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    # as app.main: the envelopes and the sequencer beside the LFOs
    envelope.register(reg, envelope.Envelopes(), clock)
    sequencer.register(reg, sequencer.Sequencer(), clock)
    # the table before attach, as app.main reads it: the desk's meta controller
    # param (`desk.slew`) is the table's and exists when the show lands
    table = Bindings.load(bindings_path(home))
    routing.register_desk(reg, table)
    lib.attach(reg)
    router = Router(reg, table)
    loaded_patch = LoadedPatch(lib, reg, router)
    lib.install.load_startup()
    return SimpleNamespace(lib=lib, reg=reg, view=view, control=control, chain=chain,
                           router=router, loaded_patch=loaded_patch, clock=clock, home=home)


def put(home, name, **doc):
    """A user loadable patch file in the current schema, the rest of the
    shape filled in: the factory frame unless `graph` says otherwise
    (`graph=None`: no graph section)."""
    assert doc.get("schema", loadable.SAVE_SCHEMA) == loadable.SAVE_SCHEMA, doc.get("schema")
    body = {"schema": loadable.SAVE_SCHEMA, "name": name,
            "graph": copy.deepcopy(framewords.FACTORY_SECTION), "values": {},
            "routes": [], "desk": [], "macros": {}, **doc}
    if body["graph"] is None:
        del body["graph"]
    from lifted import lifted  # TEMP-EQ
    import _eq  # TEMP-EQ
    _eq.put_same(lifted, body)  # TEMP-EQ
    path = home / "loadable" / f"{name.lower()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))
    return path


def boot_registry():
    """A bare registry with the clock's families (no library): the ids a
    loadable patch file may name (tests/render/test_scene_pass.py)."""
    chain = Analyzer(Analyser())
    reg = build_registry(ViewState(), Control(chain), SimpleNamespace(chain=chain),
                         fx=FxState())
    clock = tempo.Clock(now=lambda: 0.0)
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    envelope.register(reg, envelope.Envelopes(), clock)       # seq-demo's ids
    sequencer.register(reg, sequencer.Sequencer(), clock)
    return reg


def have_channels(rig, letters: str) -> None:
    """The loaded patch's graph given a channel entry for each of `letters`
    it lacks, landed (no undo step): the deck then holds those channels and
    their `media.<c>.*` params."""
    gs = rig.loaded_patch.graph
    spec = gs.spec if gs.spec is not None else G.read_graph({G.FRAME_KEY: G.WIRED_FRAME})
    spec = G.with_channels(spec, letters)
    gs.land(spec, spec.to_json())


def have_instances(rig) -> None:
    """The loaded patch's graph with an instancing node, `instances.1`,
    between the shape and the scene (as the tool and the canvas put one),
    landed (no undo step): the deck then holds its `instances.1.*` params."""
    import frame_runs

    gs = rig.loaded_patch.graph
    doc = (gs.spec if gs.spec is not None else G.read_graph({G.FRAME_KEY: G.WIRED_FRAME})).to_json()
    spec = G.read_graph(frame_runs.instanced(doc))
    from tools.migration import instanceids  # TEMP-EQ
    import _eq  # TEMP-EQ
    _n, _w, _ = instanceids.insert(doc.get("nodes") or [], doc.get("wires") or [], "shape.1")  # TEMP-EQ
    assert spec.to_json() == G.read_graph({**doc, "nodes": _n, "wires": _w}).to_json()  # TEMP-EQ
    gs.land(spec, spec.to_json())


def have_pattern(rig) -> None:
    """The loaded patch's graph given the faces pattern node's entry
    (`pattern.1`) if it lacks one, landed (no undo step): the deck then holds
    its `pattern.1.*` params."""
    gs = rig.loaded_patch.graph
    doc = (gs.spec if gs.spec is not None else G.read_graph({G.FRAME_KEY: G.WIRED_FRAME})).to_json()
    if not any(e.get("kind") == "pattern" for e in doc.get("nodes", [])):
        doc = {**doc, "nodes": [*doc.get("nodes", []), {"kind": "pattern"}]}
    spec = G.read_graph(doc)
    gs.land(spec, spec.to_json())
