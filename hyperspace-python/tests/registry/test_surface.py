"""The declared surface: `build_registry`'s stable ids, live getters, aliases, the bank, and
add and remove."""

from __future__ import annotations

import pytest
from support.analyzer import engine
from support.params import make
from support.totem import rig as totem_rig

from hyperspace import routing
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.bands import BANDS
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.pads import models
from hyperspace.params import Kind, Registry, build_registry
from hyperspace.view import ViewState, shape_of


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def test_ids_are_unique_and_stable_and_every_layout_row_names_one(rig):
    reg = rig[0]
    ids = reg.ids()
    assert len(ids) == len(set(ids))
    for must in ("shape.1.bright", "shape.1.form", "band.analyzer.gain", "band.preset",
                 "band.reload", "band.analyzer.0.atk", "band.analyzer.5.thr", "band.sel.pre",
                 "band.select", "band.ctl.gain", "band.ctl.0.atk",
                 "preset.load.0", "preset.save.7", "shape.1.scale", "shape.1.plane.ZW"):
        assert must in reg, must
    r = Registry()
    r.toggle("x", "x", lambda: True, lambda v: None)
    with pytest.raises(ValueError):
        r.toggle("x", "x", lambda: True, lambda v: None)

    layout_reg = totem_rig()[0]
    missing = {b.target for m in models.MODELS.values() for b in routing.layout_of(m).rows
               if b.target not in layout_reg
               # (a Deck's project adds the save and the patch fades, the app's
               # outputs the recording)
               and b.target not in ("preset.save_new", "record.on")
               and not b.target.startswith("preset.fade.")}
    assert not missing


def test_declared_params_start_at_the_undriven_look_and_write_their_objects(rig):
    reg, view, _control, audio, _ = rig
    # a file-path param: the registry declares no TEXT param of its own
    view.test_file = ""
    reg.text("view.test_file", "Test file", lambda: view.test_file,
             lambda v: setattr(view, "test_file", v), group="view")
    for name in ("XY", "XZ", "YZ", "XW", "YW", "ZW"):
        assert reg[f"shape.1.rate.{name}"].value == 1.0
        assert reg[f"shape.1.phase.{name}"].value == 0.0
    for k in range(8):
        assert reg[f"pattern.1.mod.{k}"].value == 1.0
    assert reg["shape.1.position.x"].value == 0.0 and reg["shape.1.position.y"].value == 0.0
    assert reg["view.test_file"].kind is Kind.TEXT
    reg["shape.1.position.x"].set_value(2.5)     # world units, ±12
    assert shape_of(view).pan[0] == 2.5
    reg["shape.1.rate.XY"].set_value(-2.0)   # signed: a plane can run backwards
    assert shape_of(view).rate[0] == -2.0

    # an analyzer's band params write its live chain
    chain = audio.analyzer("analyzer").chain
    chain.st[2]["e"] = 0.7
    reg["band.analyzer.2.fn"].set(9)
    assert chain.params[2].fn == 9 and chain.st[2] == {}
    reg["band.analyzer.3.atk"].set_norm(0.25)
    assert reg["band.analyzer.3.atk"].position() == 36

    # the palette's mode is a discrete choice writing the fx state
    fx = FxState()
    spec = fx.specs["palette.1"]
    mode = next(p for p in spec.params if p.key == "mode")
    assert mode.choices == ("compress", "gradient") and mode.integer and mode.default == 0
    fx_audio, _ = engine()
    fxreg = build_registry(ViewState(), Control(fx_audio), fx_audio, fx=fx)
    p = fxreg["palette.1.mode"]
    assert p.kind is Kind.ENUM and p.names == ["compress", "gradient"]
    assert p.text() == "compress"
    p.set(1)
    assert p.text() == "gradient" and fxreg.fx_state.values["palette.1"]["mode"] == 1
    # a continuous param stays a slider's
    assert fxreg["palette.1.hue_to"].kind is Kind.CONTINUOUS


def test_getters_read_the_live_object_after_a_chain_swap(rig):
    reg, _view, _control, audio, _ = rig
    new = Analyzer(Analyser())
    new.gain = 3.3
    audio.analyzer("analyzer").chain = new
    assert reg["band.analyzer.gain"].value == 3.3 and reg["band.ctl.gain"].value == 3.3
    reg["band.analyzer.0.post"].set_norm(0.0)
    assert new.params[0].post == 0.0


def test_the_macros_are_persisted_attenuators_from_0_to_1_starting_at_1(rig):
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
    chain = audio.analyzer("analyzer").chain
    control.selb = 1
    reg["band.sel.pre"].set_norm(1.0)
    assert chain.params[1].pre == reg["band.analyzer.1.pre"].value
    assert chain.params[0].pre == 1  # untouched
    reg["band.select"].set(4)
    assert control.selb == 4
    assert reg["band.sel.atk"].value == chain.params[4].atk
    reg["band.ctl.2.post"].set_norm(0.0)
    assert chain.params[2].post == 0.0
    assert reg["band.select"].names == [b.id for b in BANDS]


def _frame(reg, *mods):
    """One frame: every source calls modulate, then the registry applies."""
    for p, u in mods:
        p.modulate(u)
    reg.apply()


def test_removing_a_param_drops_it_and_hands_its_object_the_base(rig):
    reg, view, *_ = rig
    n = len(reg)
    serial = reg.serial
    meta = reg.meta_reg                 # (a shared param is the meta controller's to drop)
    assert meta.remove("band.analyzer.5.atk").id == "band.analyzer.5.atk"
    assert "band.analyzer.5.atk" not in reg and reg.get("band.analyzer.5.atk") is None
    assert reg.serial != serial
    gone = meta.remove_prefix("band.analyzer.5.")
    assert gone and all(p.id.startswith("band.analyzer.5.") for p in gone)
    assert len(reg) == n - 1 - len(gone)
    assert reg.remove("nope") is None
    assert not any(p.id.startswith("band.analyzer.5.") for p in reg.group("analyzer"))
    assert reg.group("view") and all(p.group == "view" for p in reg.group("view"))

    # removing a modulated param hands its object the base back
    b = reg["shape.1.bright"]
    b.set_value(1.0)
    _frame(reg, (b, 0.3))
    assert shape_of(view).bright != 1.0
    reg.remove("shape.1.bright")
    assert shape_of(view).bright == 1.0
    assert "shape.1.bright" not in [p.id for p in reg.group("view")]
