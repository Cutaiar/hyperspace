"""The loadable patch (``hyperspace.preset/2``), the project's bank of
loadable patch names (``hyperspace.project/2``), the F-keys and the startup loadable patch.

Every rig is built the way app.main builds it — Library, registry, attach,
the Router over the home's bindings.json, `LoadedPatch`, the startup loadable patch —
on a tmp_path home, never ~/Hyperspace. The
The bank tests cover the bank of names.
"""

import copy
import json
from types import SimpleNamespace

import pytest
from conftest import (
    opened_last,
)
from lifted import lifted

from hyperspace import envelope, framewords, lfo, loadable, patches, routing, sequencer, tempo
from hyperspace import graph as G
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.library import F_KEYS, Library, LibraryError
from hyperspace.loadable import LoadedPatch
from hyperspace.params import PATCH_GROUPS, build_registry, part_of
from hyperspace.routing import Binding, Bindings, Router, bindings_path
from hyperspace.view import ViewState
from tools.migration import graphmigrate, loadables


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
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})
    lib.on_load("band", control.scene_loaded)
    control.library = lib
    clock = tempo.Clock(now=lambda: 0.0)
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    # as app.main: the envelopes and the sequencer beside the LFOs
    envelope.register(reg, envelope.Envelopes(), clock)
    sequencer.register(reg, sequencer.Sequencer(), clock)
    # the table before attach, as app.main reads it: the desk's meta controller
    # param (`desk.slew`) is the table's and exists when the show lands
    table = Bindings.load(bindings_path(home), legacy_midi=None)
    routing.register_desk(reg, table)
    lib.attach(reg)
    router = Router(reg, table)
    loaded_patch = LoadedPatch(lib, reg, router)
    lib.install.load_startup()
    return SimpleNamespace(lib=lib, reg=reg, view=view, control=control, chain=chain,
                           router=router, loaded_patch=loaded_patch, clock=clock, home=home)


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


# the last schema whose graph section was unwired
OLD_UNWIRED = "hyperspace.preset/5"


def put(home, name, **doc):
    """A user loadable patch file, the rest of the shape filled in: the
    current schema, the factory frame unless `graph` says otherwise. A
    document in an older schema (`schema=`), or one naming a retired word,
    is written as the tool lifts it (`lifted`); so is an unwired `graph`
    section, which only an older file holds (read as a `/5`'s)."""
    graph = doc.get("graph")
    if isinstance(graph, dict) and graph.get("frame") != "wired" and "schema" not in doc:
        doc = {**doc, "schema": OLD_UNWIRED}
    frame = ({"graph": copy.deepcopy(framewords.FACTORY_SECTION)}
             if doc.get("schema", loadable.SAVE_SCHEMA) == loadable.SAVE_SCHEMA else {})
    body = lifted({"schema": loadable.SAVE_SCHEMA, "name": name, **frame, "values": {},
                   "routes": [], "desk": [], "macros": {}, **doc})
    path = home / "loadable" / f"{name.lower()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))
    return path


def expected(lib, values):
    """Every patch param: the file's value, else the value its object
    was built with (`_fresh_of`, never a `default.json`)."""
    out = {}
    for g in PATCH_GROUPS:
        out.update({k: v for k, v in lib._fresh_of(g).items()
                    if part_of(lib.reg[k]) == "patch"})
    out.update(values)
    return {k: out[k] for k in lib.reg.snapshot(part="patch") if k in out}


def boot_registry():
    """A bare registry with the clock's families (no library): the ids a
    loadable patch file may name (tests/test_stroke_space.py)."""
    chain = Analyzer(Analyser())
    reg = build_registry(ViewState(), Control(chain), SimpleNamespace(chain=chain),
                         fx=FxState())
    clock = tempo.Clock(now=lambda: 0.0)
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    envelope.register(reg, envelope.Envelopes(), clock)       # seq-demo's ids
    sequencer.register(reg, sequencer.Sequencer(), clock)
    return reg


# ---------------------------------------------------------------- a load

def test_a_loadable_load_lands_every_base_and_replaces_every_route(rig):
    """Every patch param lands — the file's value, or its group
    default — and every performer row is the file's; the input rows stay."""
    lib, reg, table = rig.lib, rig.reg, rig.router.table
    reg["view.bright"].set(3.3)                         # a view base off default
    reg["fx.on"].set(not reg["fx.on"].value)            # an fx toggle (the effects
    #                                                     are the startup loadable patch's)
    reg["ghost.alpha"].set(0.2)                         # a hands value
    table.add(Binding("hand:7", "view.speed", "push", 0.3))    # a hand route
    keys = [b.to_json() for b in table.bindings
            if b.op not in routing.MOD_OPS and b.layer != "preset"]
    values = {"view.shape": 4, "fx.on": True, "lfo.1.depth": 0.25}
    routes = [{"source": "lfo:0", "target": "camera.zoom", "op": "push", "value": 0.1},
              {"source": "lane:2", "target": "view.bright", "op": "push", "value": 0.2,
               "enabled": False}]
    put(rig.home, "PARTIAL", values=values, routes=routes)
    assert rig.loaded_patch.load("PARTIAL") == []
    assert reg.snapshot(part="patch") == expected(lib, values)
    assert rig.view.shape == 4 and reg["lfo.1.depth"].value == 0.25
    assert reg["view.bright"].value == lib.defaults("view")["view.bright"]
    assert reg["ghost.alpha"].value == lib.defaults("ghost")["ghost.alpha"]
    assert [b.to_json() for b in table.routes()] == routes   # exactly the file's, disabled too
    assert [b.to_json() for b in table.bindings
            if b.op not in routing.MOD_OPS and b.layer != "preset"] == keys
    assert table.desk() == []                               # the file's `desk: []`
    assert rig.loaded_patch.current == "PARTIAL" and not lib.is_dirty("loadable")


def test_an_old_loadable_with_per_frame_echo_ids_is_lifted_in_seconds(rig):
    """An old loadable patch file that still names the per-frame
    `dream.decay` / `dream.every` is lifted as 60 Hz frames in seconds — its
    values, a hand push on the decay (the same throw of decays), a desk
    knob on it — and the migration says so, once. Its look-back is
    public parts, so the seconds land on them — the fade on the trail's
    (the same log range), the gap as the delay's rate — said by the
    look-back's own notes; the app then loads it with nothing to say."""
    from tools.migration.lookback import decay_per_frame, fade_of_decay

    graph = {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"},
                                         {"kind": "composite", "blend": "add"}],
             "wires": [{"from": "shape", "to": "scene.geometry"},
                       {"from": "pattern", "to": "shape.faces"},
                       {"from": "scene", "to": "lookback.image"},
                       {"from": "scene", "to": "composite.under"},
                       {"from": "lookback", "to": "composite.over"},
                       {"from": "composite", "to": "output.all.image"}]}
    old = {"schema": "hyperspace.loadable/12", "name": "OLDWAKE",
           "values": {"dream.on": True, "dream.decay": 0.93, "dream.every": 2},
           "routes": [{"source": "hand:right.z", "target": "dream.decay", "op": "push",
                       "value": -0.12}],
           "desk": [{"source": "cc:*:17", "target": "dream.decay", "op": "abs",
                     "feedback": "ring"}],
           "macros": {}, "graph": graph}
    got = loadables.migrate(old)
    said = [n for n in got.notes if not graphmigrate.is_parts_note(n)]
    assert len(said) == 1 and "look-back read in seconds" in said[0]
    assert any(n.startswith("lookback is public parts now") for n in got.notes)
    (rig.home / "loadable").mkdir(parents=True, exist_ok=True)
    (rig.home / "loadable" / "oldwake.json").write_text(json.dumps(got.doc))
    assert rig.loaded_patch.load("OLDWAKE") == [] and rig.loaded_patch.notes == []
    reg, table = rig.reg, rig.router.table
    assert reg["fx.trail.fade"].value == pytest.approx(fade_of_decay(0.93))
    assert reg["delay.hz"].value == pytest.approx(30.0)           # every 2 frames at 60 Hz
    (row,) = table.routes()
    assert row.target == "fx.trail.fade" and row.value < 0      # reach in: longer, as before
    # the throw spans as far as the old one (0.87 … 0.99 a frame), in
    # fade's own (log) norm about the base: reach in lasts, pull back snaps
    p = reg["fx.trail.fade"]
    ends = [decay_per_frame(p._raw_value(p.norm + row.value * (u - 0.5))) for u in (0.0, 1.0)]
    assert ends[0] > 0.975 and ends[1] < 0.9, ends
    span = abs(p._raw_norm(fade_of_decay(0.99)) - p._raw_norm(fade_of_decay(0.87)))
    assert abs(row.value) == pytest.approx(span, abs=1e-3)
    assert any(b.target == "fx.trail.fade" and b.source == "cc:*:17" for b in table.desk())


def test_meta_ids_in_a_loadable_are_noted_and_ignored(rig):
    """Step 1: a meta controller id, an unknown id, a row that is not a performer
    and a second performer on a target are each noted; the unknown ids are
    returned, and the panel's warning says so in one line."""
    put(rig.home, "NOISY",
        values={"view.shape": 6, "tempo.bpm": 150.0, "scene.select": 2, "nebula.glow": 0.3},
        routes=[{"source": "key:X", "target": "view.faces", "op": "toggle"},
                {"source": "hand:7", "target": "view.bright", "op": "push", "value": 0.2},
                {"source": "hand:8", "target": "view.bright", "op": "push", "value": 0.4}])
    assert rig.loaded_patch.load("NOISY") == ["nebula.glow"]
    notes = rig.loaded_patch.notes
    assert "tempo.bpm is the meta controller's, ignored" in notes
    assert "scene.select is the meta controller's, ignored" in notes
    assert "1 unknown id(s): nebula.glow" in notes
    assert "dropped key:X → view.faces (toggle): not a performer row" in notes
    assert any(n.startswith("dropped hand:8 → view.bright") for n in notes)
    assert rig.lib.warning.startswith("patch NOISY: ")
    assert rig.view.shape == 6 and [b.source for b in rig.router.table.routes()] == ["hand:7"]


def test_rotation_phases_survive_a_loadable_load(rig):
    rig.view.ang = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    rig.lib.install.load_slot(1)
    assert rig.view.ang == [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]    # the spin keeps flowing


def test_a_loadable_carries_the_macros(rig):
    m = rig.reg["macro.1"]
    m.set_value(0.3)
    rig.lib.install.save_slot(4)
    assert rig.lib.read("loadable", rig.lib.install.bank[4])["values"]["macro.1"] == 0.3
    m.set_value(0.8)
    rig.lib.install.load_slot(4)
    assert m.value == 0.3


# ---------------------------------------------------------------- the bank


def test_a_full_disk_does_not_stop_the_show(rig, monkeypatch):
    def full(*a, **k):
        raise LibraryError("disk full")
    monkeypatch.setattr(rig.lib, "save_as", full)
    rig.lib.install.save_slot(0)
    assert "disk full" in rig.lib.install.bank_error


# ---------------------------------------------------------------- startup


# ---------------------------------------------------------------- home


# ---------------------------------------------------------------- module labels


def test_module_labels_are_dropped_and_a_missing_id_is_the_build_value(rig):
    """An old file's
    `modules` labels name nothing any more — every performance strip lands
    clean and unnamed — and a value the file leaves out is the value its
    object was built with, never the group's default module preset (the
    library's `camera/default.json`)."""
    lib, reg = rig.lib, rig.reg
    fresh = lib._fresh_of("camera")
    other = {pid: (v + 0.5 if isinstance(v, float) else v) for pid, v in fresh.items()}
    folder = rig.home / "patches" / "camera"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "default.json").write_text(json.dumps(
        {"schema": "hyperspace.patch/2", "name": "default", "values": other}))
    lib._sync()
    assert lib.default_name("camera") == "default"
    lib.label("camera", "stale")                          # a label from before
    put(rig.home, "LABELS", schema="hyperspace.preset/9", values={"camera.zoom": 1.25},
        modules={"camera": "default", "fx": "trip"})
    rig.loaded_patch.load("LABELS")
    assert lib.current("camera") is None
    assert lib.current("fx") is None and not lib.is_dirty("camera")
    assert reg["camera.zoom"].base == pytest.approx(1.25)
    left = next(pid for pid, v in fresh.items() if pid != "camera.zoom"
                and isinstance(v, float) and pid in reg)
    assert reg[left].base == fresh[left]
    assert reg[left].base != other[left]                  # no default.json
    doc = rig.loaded_patch.document("LABELS")
    assert "modules" not in doc and doc["schema"] == "hyperspace.loadable/13"
    reg["camera.zoom"].set(1.5)
    assert lib.is_dirty("camera")                           # the dot is live against the load


def test_the_fx_presets_are_retired(rig):
    """No fx group in the
    library's list (so no fx strip), and the fx defaults are the fresh
    values even where an old library still keeps an `fx/default.json`; the
    load hook and its migration are gone (the FX page is untouched)."""
    lib = rig.lib
    assert "fx" not in lib.groups() and lib.list("fx") == []
    fresh = lib._fresh_of("fx")
    assert lib.defaults("fx") == fresh and lib.default_name("fx") is None
    old = rig.home / "fx"
    old.mkdir()
    (old / "default.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "group": "fx", "name": "default",
        "values": {"fx.mix": 0.25}}))
    lib._defaults.clear()
    assert lib.defaults("fx") == fresh and "fx" not in lib.groups()
    # (the hook, its watch and the run they landed: no name of theirs is left)
    assert not [n for n in dir(LoadedPatch) if "fx" in n]
    assert not [n for n in dir(graphmigrate) if "module" in n or n.endswith("_runs")]
    assert "fx" not in getattr(lib, "_apply_hooks", {})


# ---------------------------------------------------------------- save

def test_a_loadable_round_trips(rig):
    """Save then load gives the same signature; `desk` and `macros` are
    the table's, `modules` names the patch groups'
    labels. (The base subscriber names a param nothing else in the test
    moves: the macro is the scene-setter of record, so a param a later
    module load moved would land back on the subscriber's value.)"""
    lib, table = rig.lib, rig.router.table
    desk = [{"source": "cc:0:48", "target": "view.bright", "op": "abs"}]
    macros = {"macro.1": {"label": "Heat", "subs": [
        {"base": "view.depth4", "from": 0.0, "to": 0.6}]}}
    put(rig.home, "SRC", values={"view.shape": 3}, desk=desk, macros=macros, note="a note",
        routes=[{"source": "hand:7", "target": "view.speed", "op": "push", "value": 0.3}])
    rig.loaded_patch.load("SRC")
    rig.reg["camera.zoom"].set(2.0)
    sig = rig.loaded_patch.signature()
    path = rig.loaded_patch.save_as("Round Trip")
    assert path == rig.home / "loadable" / "round-trip.json"
    doc = json.loads(path.read_text())
    # every save is the newest schema
    assert doc["schema"] == "hyperspace.loadable/13" and doc["name"] == "Round Trip"
    assert doc["desk"] == desk and doc["macros"] == macros and doc["note"] == "a note"
    assert "modules" not in doc                     # the labels are retired
    # every performance base, the media family's too — and no retired id
    # (the wires say them; nothing writes them back)
    snap = rig.reg.snapshot(part="patch")
    # (but a fractal's settings, which are its `fractal` key's)
    snap = {k: v for k, v in snap.items() if k not in loadable.FRACTAL_PIDS}
    assert doc["values"] == snap
    from tools.migration.graphmigrate import retired
    assert not [k for k in doc["values"] if retired(k)]
    rig.reg["camera.zoom"].set(1.0)
    rig.lib.install.load_slot(0)                            # something else in between
    rig.loaded_patch.load("Round Trip")
    assert rig.loaded_patch.signature() == sig and not lib.is_dirty("loadable")
    assert loadable.desk_json(table.desk()) == desk and table.macros_doc() == macros
    assert lib.current("camera") is None            # no module label


# ---------------------------------------------------------------- the desk and the macros

# (scene launch 5: 1–4 are the invariant render toggles)
DESK = [{"source": "cc:*:16", "target": "view.speed", "op": "abs", "feedback": "ring"},
        {"source": "note:0:86", "target": "view.points", "op": "toggle", "feedback": "led"}]
MACROS = {"macro.1": {"label": "Heat", "subs": [
    {"base": "view.depth4", "from": 0.2, "to": 0.8},
    {"depth": {"source": "hand:7", "target": "view.bright"}, "from": 0.0, "to": 1.0}]}}


def test_a_loadable_load_replaces_the_desk_and_the_macros(rig):
    """The patch layer is the file's (a row
    on an invariant control dropped, its note in the load's), the layer
    drops to it, the global and invariant rows stay; the macros are the
    file's and their base subscribers land at once from the macros' bases
    — over `values` naming the same param (the macro is the scene-setter
    of record); an explicit `desk: []` leaves every loadable patch control dark."""
    lib, reg, table = rig.lib, rig.reg, rig.router.table
    meta_rows = [b.to_json() for b in table.midi() if b.layer != "preset"]
    table.set_layer("global")
    put(rig.home, "DESKED", values={"macro.1": 0.5, "view.depth4": 1.0},
        routes=[{"source": "hand:7", "target": "view.bright", "op": "position"}],
        # MASTER: invariant (the track faders are layered)
        desk=[*DESK, {"source": "cc:0:14", "target": "view.bright", "op": "abs"}],
        macros=MACROS)
    rig.loaded_patch.load("DESKED")
    assert loadable.desk_json(table.desk()) == DESK and table.layer == "preset"
    assert any("cc:0:14 → view.bright" in n and "invariant" in n for n in rig.loaded_patch.notes)
    assert rig.loaded_patch.desk_notes and "cc:0:14" in rig.loaded_patch.desk_notes[0]
    assert [b.to_json() for b in table.midi() if b.layer != "preset"] == meta_rows
    assert table.macros_doc() == MACROS
    depth4 = reg["view.depth4"]
    assert depth4.norm == pytest.approx(0.5, abs=1e-6)        # 0.2 + 0.5 · (0.8 − 0.2)
    assert not lib.is_dirty("loadable")                        # landed before the clean reference
    assert rig.router.follow_macros() == []                   # nothing left to land next frame
    put(rig.home, "DARK", desk=[], macros={})
    rig.loaded_patch.load("DARK")
    assert table.desk() == [] and table.macros_doc() == {}
    assert [b.to_json() for b in table.midi() if b.layer != "preset"] == meta_rows


def test_a_loadable_without_a_desk_gets_the_fresh_loadable_layer(rig):
    """A file with no `desk` key is a fresh loadable patch's desk: the default
    map's patch layer (`loadable.fresh_desk`)."""
    table = rig.router.table
    put(rig.home, "EMPTY", desk=[])
    rig.loaded_patch.load("EMPTY")
    assert table.desk() == []
    path = put(rig.home, "BARE")
    doc = json.loads(path.read_text())
    del doc["desk"], doc["macros"]
    path.write_text(json.dumps(doc))
    rig.loaded_patch.load("BARE")
    fresh = [b for b in routing.factory_desk() if b.layer == "preset"]
    assert [b.to_json() for b in table.desk()] == [b.to_json() for b in fresh]
    assert loadable.desk_json(table.desk()) == loadable.desk_json(loadable.fresh_desk())
    assert rig.loaded_patch.document("BARE")["desk"] == loadable.desk_json(fresh)


def test_a_loadable_edited_on_disk_is_re_applied(rig):
    path = put(rig.home, "LIVE", values={"view.shape": 2})
    rig.loaded_patch.load("LIVE")
    rig.lib.poll(now=1.0)
    doc = json.loads(path.read_text())
    doc["values"]["view.shape"] = 9
    path.write_text(json.dumps(doc))
    import os
    os.utime(path, (2e9, 2e9))
    assert rig.lib.poll(now=2.0)
    assert rig.view.shape == 9 and rig.lib.current("loadable") == "LIVE"


# ---------------------------------------------------------------- the project


# ------------------------------------------- save-as from the desk

def fill_far(pr, name: str = "WAKE") -> None:
    """Every empty slot past the F-keys pointed at `name`: a bank with no
    room there (the show is written, as any slot change writes it)."""
    for k in range(F_KEYS, len(pr.bank)):
        if pr.bank[k] is None:
            pr.put_slot(k, name)


def party(tmp_path, full: bool = True):
    """The party show on a fresh home, slot 6 (ACID) emptied, TRIP loaded.
    `full`: slots 10–24 filled too, so the F-keys' holes are the only room
    (the tests written on the bank of eight)."""
    r = boot(tmp_path, None)
    pr = r.lib.install
    assert pr.bank == ["TUMBLE", "FACES", "FIELD", "WAKE", "TRIP", "ACID", "MANDALA", "NOITA",
                       "TRACER"] + [None] * 15
    if full:
        fill_far(pr)
    pr.clear_slot(5)
    r.reg["preset.load.4"].fire()
    assert r.lib.current("loadable") == "TRIP" and pr.active == 4
    return r


# ------------------------------------------- a bank of twenty-four


# ------------------------------ a loadable patch saved before the bank's rows

def _files(home) -> dict:
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
            for p in sorted((home / "loadable").glob("*.json"))}


DEVICE_KNOBS = [f"cc:*:{0x10 + k}" for k in range(8)]           # D1–D8


# ------------------------------- a user's desk and the re-cut


def test_a_saved_route_onto_a_setting_is_dropped_with_a_note(rig):
    """A loadable patch saved while `ghost.mirror` (or `.guide`,
    `.tethers`) was modulatable may carry a hand's route onto it. Loading
    it drops that route with a note — no crash, the other routes land —
    and the file on disk is not rewritten."""
    path = put(rig.home, "MIRRORED", routes=[
        {"source": "hand:right.x", "target": "ghost.mirror", "op": "position"},
        {"source": "hand:left.roll", "target": "ghost.guide", "op": "position"},
        {"source": "lfo:0", "target": "ghost.tethers", "op": "push", "value": 0.5},
        {"source": "hand:right.y", "target": "view.inst_amp", "op": "position"}])
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    rig.loaded_patch.load("MIRRORED")
    table = rig.router.table
    for pid in ("ghost.mirror", "ghost.guide", "ghost.tethers"):
        assert not table.routes_to(pid), pid
    assert table.owner("view.inst_amp").source == "hand:right.y"
    notes = rig.loaded_patch.notes
    assert ("dropped hand:right.x → ghost.mirror: ghost.mirror is the meta controller's, "
            "tuned before the show; no patch row may drive it") in notes
    assert "dropped hand:left.roll → ghost.guide: not modulatable" in notes
    assert "dropped lfo:0 → ghost.tethers: not modulatable" in notes
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert rig.reg["ghost.mirror"].value is False


# ---- the wired frame's schema ----


def test_a_wired_loadable_saves_as_the_one_schema_it_reads(rig):
    """Every save is the one schema a load reads — the frame edited or not —
    and a schema no build wrote is refused in its words."""
    assert loadable.VERSIONS == (13,) and loadable.SAVE_SCHEMA == "hyperspace.loadable/13"
    rig.loaded_patch.load_doc({"schema": loadable.SAVE_SCHEMA, "name": "edited", "values": {},
                               "graph": copy.deepcopy(framewords.FACTORY_SECTION)})
    section = rig.loaded_patch.graph.free_doc()
    assert section["frame"] == "wired"
    edited = {**section, "wires": [w for w in section["wires"]
                                   if w["to"] != "lookback.capture"]}
    assert rig.loaded_patch.document("edited")["schema"] == "hyperspace.loadable/13"
    rig.loaded_patch.graph.land(G.read_graph(edited), edited)
    doc = rig.loaded_patch.document("edited")
    assert doc["schema"] == "hyperspace.loadable/13" and doc["graph"] == edited
    (rig.home / "loadable").mkdir(parents=True, exist_ok=True)
    (rig.home / "loadable" / "eleven.json").write_text(json.dumps(
        {"schema": "hyperspace.preset/11", "name": "ELEVEN"}))
    rig.lib.poll()
    with pytest.raises(LibraryError, match="is not a hyperspace.loadable"):
        rig.lib.read("loadable", "ELEVEN")


# ---------------------------------------------------------------- a new loadable patch


# ---- the resize's values ----

RESIZE_OLD = {"nodes": [{"kind": "resize", "instance": 2}],
              "wires": [{"from": "frame", "to": "fx.image"},
                        {"from": "media.a", "to": "resize.2.image"}]}


def _resize_section(section=RESIZE_OLD):
    return graphmigrate.wired_section(graphmigrate.renamed(section), G.read_graph(section))


def test_resize_values_save_and_load_with_the_loadable(tmp_path):
    """A loadable patch whose graph holds `resize.2` carries its values: saved and
    loaded into a fresh rig, `resize.2.crop_x` lands with no unknown-id
    note, and the file is `/6`.
    A loadable patch without the entry undeclares `resize.2.*`; one with the entry
    and no wire still declares it (the reach does not decide)."""
    a, b = tmp_path / "a", tmp_path / "b"
    r = boot(a)
    put(a, "CROP", graph=_resize_section(), values={"resize.2.crop_x": 0.3})
    r.lib.poll()
    assert r.loaded_patch.load("CROP") == []
    assert r.reg["resize.2.crop_x"].value == 0.3
    saved = r.loaded_patch.save_as("CROP").read_text()
    assert json.loads(saved)["schema"] == "hyperspace.loadable/13"
    assert json.loads(saved)["values"]["resize.2.crop_x"] == 0.3
    (b / "loadable").mkdir(parents=True)
    (b / "loadable" / "crop.json").write_text(saved)
    r = boot(b)
    assert r.loaded_patch.load("CROP") == []
    assert r.reg["resize.2.crop_x"].value == 0.3
    assert not [n for n in r.loaded_patch.notes if "unknown id" in n]
    put(b, "PLAIN", values={})
    r.lib.poll()
    r.loaded_patch.load("PLAIN")
    assert not [p for p in r.reg if p.id.startswith("resize.2.")]
    unwired = {**_resize_section(), "wires": [
        w for w in _resize_section()["wires"] if w["to"] != "resize.2.image"]}
    put(b, "UNWIRED", graph=unwired, values={"resize.2.crop_x": 0.7})
    r.lib.poll()
    r.loaded_patch.load("UNWIRED")
    assert "resize.2" not in G.reaches(r.loaded_patch.graph.spec)
    assert r.reg["resize.2.crop_x"].value == 0.7


def test_a_new_loadable_carries_no_resize_values(rig):
    put(rig.home, "CROP", graph=_resize_section(), values={"resize.2.crop_x": 0.3})
    rig.lib.poll()
    rig.loaded_patch.load("CROP")
    assert "resize.2.crop_x" in rig.reg
    rig.loaded_patch.new()
    assert not [p for p in rig.reg if loadable.is_resize_id(p.id)]
    doc = rig.loaded_patch.document(loadable.UNTITLED_PATCH)
    assert not [k for k in doc["values"] if k.startswith("resize")]
