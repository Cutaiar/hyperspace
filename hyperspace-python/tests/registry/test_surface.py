"""The declared surface: build_registry's stable ids, live getters, aliases, the bank, add and
remove."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from hyperspace import routing
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.bands import BANDS
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.pads import models
from hyperspace.params import Kind, Registry, build_registry
from hyperspace.view import ViewState
from registry._1 import frame as _frame
from registry._1 import layout_rig, modulation_rig  # noqa: F401 — the `rig` fixture


def test_ids_are_unique_and_stable_and_every_layout_row_names_one(rig):
    reg = rig[0]
    ids = reg.ids()
    assert len(ids) == len(set(ids))
    for must in ("view.bright", "view.shape", "master.gain", "scene.select",
                 "band.0.atk", "band.5.thr", "band.sel.pre", "band.select",
                 "preset.load.0", "preset.save.7", "camera.zoom", "view.plane.ZW"):
        assert must in reg, must
    r = Registry()
    r.toggle("x", "x", lambda: True, lambda v: None)
    with pytest.raises(ValueError):
        r.toggle("x", "x", lambda: True, lambda v: None)
    # every controller layout row targets an id the real registry declares
    reg, _, _, _ = layout_rig()
    missing = {b.target for m in models.MODELS.values() for b in routing.layout_of(m).rows
               if b.target not in reg and b.target != "preset.save_new"}   # (a Deck's project adds it)
    assert not missing


def test_declared_params_start_at_the_undriven_look_and_write_their_objects(rig):
    reg, view, *_ = rig
    for name in ("XY", "XZ", "YZ", "XW", "YW", "ZW"):
        assert reg[f"rot.rate.{name}"].value == 1.0
        assert reg[f"rot.phase.{name}"].value == 0.0
    for k in range(8):
        assert reg[f"pattern.mod.{k}"].value == 1.0
    assert reg["camera.pan.x"].value == 0.0 and reg["camera.pan.y"].value == 0.0
    assert reg["view.test_file"].kind is Kind.TEXT
    reg["camera.pan.x"].set_value(2.5)     # world units, ±12
    assert view.pan[0] == 2.5
    reg["rot.rate.XY"].set_value(-2.0)   # signed: a plane can run backwards
    assert view.rate[0] == -2.0
    # scene and band params write the live control and chain
    reg, _view, control, audio, _ = rig
    reg["scene.select"].set(4)
    assert control.scene == 4
    assert audio.chain.params[3].trim == -10  # Bass Engine's MID trim
    audio.chain.st[2]["e"] = 0.7
    reg["band.2.fn"].set(9)
    assert audio.chain.params[2].fn == 9 and audio.chain.st[2] == {}
    reg["band.3.atk"].set_norm(0.25)
    assert reg["band.3.atk"].position() == 36
    # the palette's mode is an enum writing the fx state
    spec = FxState().specs["palette"]
    mode = next(p for p in spec.params if p.key == "mode")
    assert mode.choices == ("compress", "gradient") and mode.integer and mode.default == 0
    chain = Analyzer(Analyser())
    reg = build_registry(ViewState(), Control(chain), SimpleNamespace(chain=chain), fx=FxState())
    p = reg["fx.palette.mode"]
    assert p.kind is Kind.ENUM and p.names == ["compress", "gradient"]
    assert p.text() == "compress"
    p.set(1)
    assert p.text() == "gradient" and reg.fx_state.values["palette"]["mode"] == 1
    # a continuous param stays a slider's
    assert reg["fx.palette.hue_to"].kind is Kind.CONTINUOUS


def test_getters_read_the_live_object_after_a_chain_swap(rig):
    """Getters resolve audio.chain live — a source attach replaces it."""
    reg, _view, control, audio, _ = rig
    new = Analyzer(Analyser())
    new.gain = 3.3
    audio.chain = new
    control.chain = new
    assert reg["master.gain"].value == 3.3
    reg["band.0.post"].set_norm(0.0)
    assert new.params[0].post == 0.0


def test_the_macros_are_persisted_attenuators_from_0_to_1_starting_at_1(rig):
    """macro.1–8: continuous 0–1, saved and drivable,
    read as a percentage, base 1 (the "× 1" a route runs at unscaled). They
    hold no object, so a snapshot is all there is to them: restoring one
    brings every knob back."""
    reg = rig[0]
    ms = reg.group("macro")
    assert [p.id for p in ms] == [f"macro.{k}" for k in range(1, 9)]
    for k, p in enumerate(ms, 1):
        assert (p.label, p.kind, p.lo, p.hi) == (f"Macro {k}", Kind.CONTINUOUS, 0.0, 1.0)
        assert p.persist and p.modulatable and not p.alias and p.taper is None
        assert p.value == 1.0 and p.text() == "100 %"
        assert "scale" in p.tip
    m = reg["macro.2"]
    m.set_value(0.42)
    assert m.text() == "42 %" and reg["macro.1"].value == 1.0   # its own slot
    snap = reg.snapshot("macro")
    assert snap == {f"macro.{k}": (0.42 if k == 2 else 1.0) for k in range(1, 9)}
    m.set_value(0.0)
    reg["macro.7"].set_norm(0.5)
    assert reg.restore(snap) == []
    assert m.value == pytest.approx(0.42) and reg["macro.7"].value == 1.0
    # the slot bounds itself: a restore writes raw, and nothing else would clamp
    assert reg.restore({"macro.3": 5.0, "macro.4": -2.0}) == []
    assert reg["macro.3"].value == 1.0 and reg["macro.4"].value == 0.0
    # performance state: in the whole snapshot and its patch part
    assert set(reg.snapshot("macro")) == {p.id for p in ms}
    assert set(reg.snapshot("macro")) <= set(reg.snapshot(part="patch"))


def test_an_alias_resolves_to_the_param_it_stands_for_now(rig):
    reg, _view, control, audio, _ = rig
    control.selb = 1
    reg["band.sel.pre"].set_norm(1.0)
    assert audio.chain.params[1].pre == reg["band.1.pre"].value
    assert audio.chain.params[0].pre == 1  # untouched
    reg["band.select"].set(4)
    assert control.selb == 4
    assert reg["band.sel.atk"].value == audio.chain.params[4].atk
    assert reg["band.select"].names == [b.id for b in BANDS]


def test_removing_a_param_drops_it_and_hands_its_object_the_base(rig):
    reg, view, *_ = rig
    n = len(reg)
    meta = reg.meta_reg                 # (a shared param is the meta controller's to drop)
    assert meta.remove("band.5.atk").id == "band.5.atk"
    assert "band.5.atk" not in reg and reg.get("band.5.atk") is None
    gone = meta.remove_prefix("band.5.")
    assert gone and all(p.id.startswith("band.5.") for p in gone)
    assert len(reg) == n - 1 - len(gone)
    assert reg.remove("nope") is None
    # the serial moves with every add and remove; group() stays true after them
    serial = reg.serial
    reg.toggle("x.t", "x", lambda: True, lambda v: None, group="view")
    assert reg.serial > serial and reg["x.t"] in reg.group("view")
    serial = reg.serial
    reg.remove("x.t")
    assert reg.serial > serial and "x.t" not in [p.id for p in reg.group("view")]
    assert [p.id for p in reg.group("band")] == [p.id for p in reg if p.group == "band"]
    # removing a modulated param writes its base back to the object
    reg, view, *_ = rig
    b = reg["view.bright"]
    b.set_value(1.0)
    _frame(reg, (b, 0.3))
    assert view.bright != 1.0
    reg.remove("view.bright")
    assert view.bright == 1.0
