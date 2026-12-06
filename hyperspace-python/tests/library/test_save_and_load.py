"""A loadable patch saved and loaded again lands the same look, written in the newest schema."""
# ruff: noqa: F811 — `rig` is the midi fixture, taken as an argument

import json
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui  # noqa: F401
from support.loadable import boot as boot_loadable
from support.loadable import put
from support.meta_controller import _pointed
from support.midi import cc, push, rig, shift  # noqa: F401 — the fixture
from support.undo import boot

from hyperspace import apc40, devices, gamepad, loadable, nodemode, ui_desk, undo
from hyperspace import graph as G
from hyperspace.routing import Binding
from tools.migration import graphmigrate
from tools.migration import oldsection as O

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "desk-faders"
FADER = apc40.CC_FADER
GLYPHS = [f"S{k + 1}" for k in range(8)]
TARGETS = ("shape.1.points_alpha", "shape.1.lines_alpha", "pattern.1.mix", "pattern.1.media_alpha",
           "shape.1.bright", "shape.1.speed", "shape.1.faces_opacity", "pattern.1.media_alpha")
# (a file with no dream drawn leaves the `dream.mix` row out, so the
# fixture's S8 rides another plain knob)
SHIFT_TARGETS = (*(f"band.ctl.{i}.post" for i in range(6)), "band.ctl.dyn", "band.ctl.trim")

RESIZE_OLD = {"nodes": [{"kind": "resize", "instance": 2}],
              "wires": [{"from": "frame", "to": "fx.image"},
                        {"from": "media.a", "to": "resize.2.image"}]}

@pytest.fixture()
def loaded(tmp_path):
    return boot_loadable(tmp_path)

def _resize_section(section=RESIZE_OLD):
    return graphmigrate.wired_section(graphmigrate.renamed(section), O.read(section))

def test_a_saved_patch_loads_back_as_the_same_look_and_clean(loaded):
    rig = loaded
    lib, table = rig.lib, rig.router.table
    desk = [{"source": "cc:0:48", "target": "shape.1.bright", "op": "abs"}]
    macros = {"macro.1": {"label": "Heat", "subs": [
        {"base": "shape.1.depth4", "from": 0.0, "to": 0.6}]}}
    put(rig.home, "SRC", values={"shape.1.form": 3}, desk=desk, macros=macros, note="a note",
        routes=[{"source": "hand:7", "target": "shape.1.speed", "op": "push", "value": 0.3}])
    rig.loaded_patch.load("SRC")
    rig.reg["shape.1.scale"].set(2.0)
    sig = rig.loaded_patch.signature()
    path = rig.loaded_patch.save_as("Round Trip")
    assert path == rig.home / "loadable" / "round-trip.json"
    doc = json.loads(path.read_text())
    # every save is the newest schema
    assert doc["schema"] == "hyperspace.loadable/24" and doc["name"] == "Round Trip"
    assert doc["desk"] == desk and doc["macros"] == macros and doc["note"] == "a note"
    assert "modules" not in doc                     # the labels are retired
    # every performance base, the media family's too, and no retired id
    snap = rig.reg.snapshot(part="patch")
    # (but a fractal's settings, which are its `fractal` key's)
    snap = {k: v for k, v in snap.items() if k not in loadable.FRACTAL_PIDS}
    assert doc["values"] == snap
    from tools.migration.graphmigrate import retired
    assert not [k for k in doc["values"] if retired(k)]
    rig.reg["shape.1.scale"].set(1.0)
    rig.lib.install.load_slot(0)                            # something else in between
    rig.loaded_patch.load("Round Trip")
    assert rig.loaded_patch.signature() == sig and not lib.is_dirty("loadable")
    assert loadable.desk_json(table.desk()) == desk and table.macros_doc() == macros
    assert lib.current("camera") is None            # no module label

    # the macros are patch state: the install carries none
    reg = rig.reg
    assert "macro" not in lib.groups() and "view" in lib.groups()
    m = reg["macro.2"]
    m.set_value(0.3)
    lib.install.save_slot(0)
    assert lib.read("loadable", lib.install.bank[0])["values"]["macro.2"] == pytest.approx(0.3)
    m.set_value(0.7)
    assert lib.is_dirty("loadable")                   # the loaded patch tracks it
    lib.install.load_slot(0)
    assert m.value == pytest.approx(0.3)             # the loadable patch brought it back
    path = lib.install.save("Show")
    doc = json.loads(path.read_text())
    assert "macro.2" not in doc["tuning"] and "values" not in doc
    assert "macro" not in doc["modules"]
    m.set_value(0.1)
    assert not lib.install.is_dirty()                # not the meta controller's

# --- node mode on a pad: the stand-in the save-after-leaving check drives

AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
DT = 1 / 60
ROLE = "pad"

class StandIn(gamepad.Pad):
    """A real `Pad` whose frames are scripted."""

    def __init__(self, model=None):
        super().__init__()
        self.source = "usb"
        self.model = model
        self.frame()

    def poll(self, dt=0.0):
        pass

    def frame(self, axes=AT_REST, held=(), hat=0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(gamepad.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes)

def _pad_rig(tmp_path):
    p = _pointed(boot(tmp_path / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    p.io = StandIn(None)
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    p.devs = devices.DeviceRegistry(devices=[p.pad], ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    from hyperspace import node_desk
    node_desk.install(p.meta, p.devs)
    p.patch = p.one.loaded_patch
    return p

def _params_for(deck, n=30):
    """Modulatable params no row of `deck` touches, on no steering job, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    jobs = ("camera.", "rot.", "ui.", "totem.", "poi.", "output.", "tempo.", "desk.", "edit.")
    out = [p.id for p in deck.reg if p.modulatable and not p.alias and p.id not in used
           and not p.id.startswith(jobs)]
    out = nodemode.fillable(deck.reg, out, routed=True)
    assert len(out) >= n
    return out[:n]

def _a_node(deck) -> str:
    return min(deck.loaded_patch._pointable())

def _point(p):
    deck = p.one
    pids = _params_for(deck)
    deck.loaded_patch.node_params = lambda _n: pids
    assert deck.loaded_patch.point_node_mode(1, "gamepad", _a_node(deck)) is None
    return pids

# --- the dials' deck

def _two_decks(home, launch=None):
    """Two decks as `app.main` builds them: the launch readings on the meta controller's
    registry before any deck's is built."""
    from hyperspace import lfo
    from hyperspace.deck import Deck, MetaController
    from hyperspace.params import build_meta
    from hyperspace.routing import Bindings

    r = boot(home)
    meta_reg = build_meta(r.control, r.audio)
    meta_reg.dial_launch = launch
    first = Deck.build(library=r.lib, control=r.control, audio=r.audio,
                       table=lambda reg: Bindings([]), meta_reg=meta_reg,
                       startup=False, install=False)
    second = Deck.beside(first, lfos=lfo.LFOs(seed=1))
    meta = MetaController(first, second, mix=r.mix)
    r.lib.pointer = meta.panel_pointer
    return NS(lib=r.lib, one=first, two=second, meta=meta)

def _flip(deck, *, left: int, right: int, name: str):
    deck.reg["pad.dial.left"].set(left)
    deck.reg["pad.dial.right"].set(right)
    return deck.loaded_patch.save_as(name)

def test_a_patch_carries_its_dial_readings_resize_values_and_node_mode(tmp_path):
    # the dials: saved in `values`, put back by the load, whatever was set in between;
    # a file that names none gets the launch readings, not the last one's
    t = _two_decks(tmp_path / "dials", {"L": "blend", "R": "blend"})
    deck = t.one
    assert deck.reg.dial_modes == {"L": "blend", "R": "blend"}
    plain = deck.loaded_patch.save_as("PLAIN")
    path = _flip(deck, left=0, right=0, name="BOTH PETAL")
    values = json.loads(path.read_text())["values"]
    assert values["pad.dial.left"] == 0 and values["pad.dial.right"] == 0
    deck.reg["pad.dial.left"].set(1)
    assert deck.loaded_patch.load("BOTH PETAL") == []
    assert deck.reg.dial_modes == {"L": "petal", "R": "petal"}
    doc = json.loads(plain.read_text())
    for k in ("pad.dial.left", "pad.dial.right"):
        doc["values"].pop(k)
    (plain.parent / "bare.json").write_text(json.dumps({**doc, "name": "BARE"}))
    assert deck.loaded_patch.load("BARE") == []
    assert deck.reg.dial_modes == {"L": "blend", "R": "blend"}
    assert not deck.loaded_patch.is_dirty()    # an older file is no edit for naming none

    # a resize node's values save with the patch and load into a fresh rig
    a, b = tmp_path / "a", tmp_path / "b"
    r = boot_loadable(a)
    put(a, "CROP", graph=_resize_section(), values={"resize.2.crop_x": 0.3})
    r.lib.poll()
    assert r.loaded_patch.load("CROP") == []
    assert r.reg["resize.2.crop_x"].value == 0.3
    saved = r.loaded_patch.save_as("CROP").read_text()
    assert json.loads(saved)["schema"] == "hyperspace.loadable/24"
    assert json.loads(saved)["values"]["resize.2.crop_x"] == 0.3
    (b / "loadable").mkdir(parents=True)
    (b / "loadable" / "crop.json").write_text(saved)
    r = boot_loadable(b)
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

    # entering and leaving node mode leaves the document as it was
    p = _pad_rig(tmp_path / "pad")
    try:
        before = p.patch.document("x")
        _point(p)
        p.patch.leave_node_mode(1, "gamepad")
        assert p.patch.document("x") == before
    finally:
        undo.install(None)

# --- desk faders

def _load_fixture(rig, name="faders.json"):
    lib = rig.loaded_patch.lib
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / name, lib.home / "loadable" / name)
    lib.loaded_patch.load("FADERS")
    rig.midi.poll()
    return lib

def _faders_lit(t) -> dict[str, str]:
    lit = ui_desk.lit(t)
    return {g: lit[g].target for g in GLYPHS if g in lit}

def _at(rig, pid) -> int:
    """The CC value that puts a fader on `pid`'s value."""
    return round(rig.reg[pid].norm * 127)

def test_desk_fader_rows_land_lit_and_drive_their_params_after_pickup(rig):
    lib = _load_fixture(rig)
    t = rig.midi.table
    assert lib.current("loadable") == "FADERS"
    assert lib.loaded_patch.desk_notes == []
    assert not lib.is_dirty("loadable")
    assert _faders_lit(t) == dict(zip(GLYPHS, TARGETS))
    for k, pid in enumerate(TARGETS):
        push(rig, cc(FADER, _at(rig, pid), channel=k))           # picked up where it is
        push(rig, cc(FADER, 100, channel=k))
        assert rig.reg[pid].norm == pytest.approx(100 / 127, abs=0.02), pid
    shift(rig)
    assert _faders_lit(t) == dict(zip(GLYPHS, SHIFT_TARGETS))
    shift(rig)
    assert _faders_lit(t) == dict(zip(GLYPHS, TARGETS))

    # a fader already on the other layer's value catches on its first move
    reg = rig.reg
    band = _at(rig, "band.ctl.0.post")
    push(rig, cc(FADER, _at(rig, "shape.1.points_alpha")), cc(FADER, band))
    shift(rig)
    push(rig, cc(FADER, band + 2 if band < 120 else band - 2))
    assert reg["band.analyzer.0.post"].norm == pytest.approx(
        (band + 2 if band < 120 else band - 2) / 127, abs=0.02)

def test_a_save_writes_no_row_on_a_meta_param(tmp_path):
    r = boot_loadable(tmp_path)
    table = r.router.table
    table.bindings.append(Binding("hand:left.y", "band.analyzer.gain", "push", 0.375))
    table.bindings.append(Binding("cc:3:16", "tempo.bpm", "abs", layer="preset"))
    doc = r.loaded_patch.document("LEFT")
    assert not [x for x in doc["routes"] if x["target"] == "band.analyzer.gain"]
    assert not [x for x in doc["desk"] if x["target"] == "tempo.bpm"]
