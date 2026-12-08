# ruff: noqa: F811 — `shell_rig` is taken from support.ui_shell as the fixture argument
"""An analyzer node's band params and the desk's aliases of the one it
controls: band presets opened and reloaded, band resets, and band edits
through the registry."""

import json
import warnings
from pathlib import Path

import numpy as np
import pytest
from support import band_presets
from support.analyzer import hold
from support.meta_controller import _pointed
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.undo import boot

from hyperspace import analyzer as A
from hyperspace.analyzer import CURVES
from hyperspace.bands import BANDS, default_band_params, default_params
from hyperspace.library import slug
from hyperspace.params import ANALYZER_NODE_GROUP
from hyperspace.routing import Binding, Bindings, act


def put_band(home: Path, name: str, doc: dict) -> Path:
    """A band preset of the user's in `home`, as the strip would save it."""
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    path = home / "patches" / "band" / f"{slug(name)}.json"
    path.write_text(json.dumps(doc))
    return path


def rig(home: Path):
    """Two decks over one meta controller, the band presets' library on
    `home`; deck 1, on air, holds analyzer node ``analyzer``, the one the desk
    controls. (deck 1's registry, the control, the node's `Listener`, the
    library)."""
    x = _pointed(boot(home))
    (lst,) = hold(x.one)
    assert x.r.control.lst is lst
    return x.one.reg, x.r.control, lst, x.r.lib


def strip_of(chain):
    return [(p.fn, p.pre, p.post, p.atk, p.dec, p.thr, p.exp, p.trn, p.trim)
            for p in chain.params]


@pytest.fixture()
def two(tmp_path):
    """Deck 1 on air holding node ``analyzer``, deck 2 holding none."""
    x = _pointed(boot(tmp_path / "home"))
    (x.lst,) = hold(x.one)
    x.a, x.b = x.one, x.two
    x.decks = {"a": x.a, "b": x.b}
    x.meta_reg = x.one.reg.meta_reg
    return x


def _shared_drops(caught) -> list[str]:
    """`Registry.remove`'s warnings among `caught`. Recorded, not raised as errors:
    a landing's own `except` could swallow an error and pass the test."""
    return [str(w.message) for w in caught if "is shared: a deck's registry" in str(w.message)]


def test_the_desk_opens_a_band_preset_by_its_place_in_the_list(tmp_path):
    home = tmp_path / "home"
    reg, control, lst, lib = rig(home)
    assert reg["band.preset"].names == [] and reg["band.preset"].value == -1
    reg["band.preset"].set(0)                         # nothing listed: nothing loads
    assert control.on_preset() is None
    band_presets.seed(home)
    names = list(band_presets.NAMES)
    assert reg["band.preset"].names == names == lib.list("band")
    k = names.index("Kick & Sizzle")
    p = reg["band.analyzer.1.atk"]
    reg["band.preset"].set(k)
    want = band_presets.doc("Kick & Sizzle")["values"]["band.1.atk"]
    p = reg["band.analyzer.1.atk"]
    assert control.on_preset() == "Kick & Sizzle" and reg["band.preset"].value == k
    assert p.base == want and not control.moved("analyzer", lst.owner), (
        "a preset load lands on the base")
    assert lst.chain.band_names == [b.id for b in BANDS], "the layout carries the names"
    reg["band.preset"].set(len(names))                # past the list's end: nothing
    assert control.on_preset() == "Kick & Sizzle"
    control.add_band()                                # a band added: the same pad reloads
    reg["band.preset"].set(k)
    assert lst.chain.n == 6 and control.on_preset() == "Kick & Sizzle"
    p = reg["band.analyzer.1.atk"]
    # a band's reset puts back the current preset's strip
    p.set_value(0.4)
    control.reset_band(1)
    assert p.base == want and not control.moved("analyzer", lst.owner)
    control.load_preset("Balanced", "analyzer", lst.owner)   # the node pane's road moves the desk's too
    assert reg["band.preset"].value == names.index("Balanced")


def test_reload_loads_the_current_band_preset_again_whole(tmp_path):
    home = tmp_path / "home"
    reg, control, lst, _lib = rig(home)
    added = control.add_band()
    reg["band.reload"].fire()                         # none current: nothing
    assert lst.chain.n == 7 and control.on_preset() is None
    control.reset_band(added)                         # none current: the default strip
    assert lst.chain.params[added] == default_band_params()
    lst.chain.params[1].atk = 0.4
    control.reset_band(1)                             # …and a stock band its own
    assert lst.chain.params[1] == default_params()[1]
    band_presets.seed(home, "Glacial Drift")
    control.load_preset("Glacial Drift")
    post = lst.chain.params[2].post
    control.add_band()
    lst.chain.params[2].post = 3.3
    reg["band.reload"].fire()
    assert lst.chain.n == 6, "a reload is a whole load, layout included"
    assert lst.chain.params[2].post == post and not control.moved("analyzer", lst.owner)
    # no library: the desk lists nothing and reloads nothing
    reg, control, lst, _lib = rig(tmp_path / "bare")
    control.library = None
    assert reg["band.preset"].names == []
    reg["band.reload"].fire()
    assert lst.chain.n == 6
    lst.chain.params[1].atk = 0.4
    control.reset_band(1)
    assert lst.chain.params[1] == default_params()[1]


@pytest.mark.parametrize("deck", ["a", "b"])
def test_adding_removing_or_moving_a_band_rebuilds_its_params_on_both_decks(
        two, deck, tmp_path):
    reg, control, lst, _lib = rig(tmp_path / "one")
    ids = lambda: [p.id for p in reg if p.id.startswith("band.")]
    assert "band.analyzer.5.f" in reg and "band.analyzer.6.f" not in reg
    assert reg["band.select"].names == [b.id for b in BANDS]
    assert reg["band.analyzer.0.f"].value == pytest.approx(np.sqrt(20 * 60))
    assert reg["band.analyzer.0.f"].log and reg["band.analyzer.0.q"].log
    assert reg["band.analyzer.0.curve"].names == [c.tag for c in CURVES]
    assert not reg["band.add"].modulatable and not reg["band.remove"].modulatable

    reg["band.add"].fire()
    assert lst.chain.n == 7 and control.selb == 5   # the new band, in frequency order
    assert "band.analyzer.6.f" in reg and "band.analyzer.6.reset" in reg
    assert len(reg["band.select"].names) == 7
    assert reg["band.ctl.6.fn"].label.startswith("air ")   # air moved up one
    assert reg["band.sel.f"].value == lst.chain.spec[5].f

    reg["band.sel.curve"].set(2)
    reg["band.sel.q"].set_value(2.0)
    assert lst.chain.spec[5].curve == 2 and lst.chain.spec[5].q == 2.0
    reg["band.sel.f"].set_norm(0.0)                   # the bottom of the log range
    assert lst.chain.spec[5].f == pytest.approx(A.F_LO)

    reg["band.remove"].fire()
    assert lst.chain.n == 6 and "band.analyzer.6.f" not in reg and control.selb == 5
    assert sorted(ids()) == sorted(pid for pid in ids())
    for _ in range(6):
        reg["band.remove"].fire()
    assert lst.chain.n == 1 and control.selb == 0   # the last band stays
    assert "band.analyzer.0.atk" in reg and "band.analyzer.1.atk" not in reg

    # moving a band keeps the open strip on it
    reg, control, lst, _lib = rig(tmp_path / "two")
    control.selb = 0
    control.move_band(0, 5)
    assert control.selb == 5 and lst.chain.band_names[5] == "sub"
    assert reg["band.ctl.5.fn"].label.startswith("sub ")

    # a band removed by the app's verb, from either deck, leaves the node's
    # deck's registry and the desk's aliases leave both decks' registries,
    # with no shared warning: the verb drops through the meta registry
    reg, chain, meta = two.decks[deck].reg, two.lst.chain, two.meta_reg
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        reg["band.add"].fire()
        last = chain.n - 1
        own = [p.id for p in two.one.reg if p.id.startswith(f"band.analyzer.{last}.")]
        aliases = [p.id for p in meta if p.id.startswith(f"band.ctl.{last}.")]
        assert own and aliases
        assert all(pid in two.a.reg and pid in two.b.reg for pid in aliases)
        assert not [pid for pid in own if pid in two.b.reg or pid in meta]
        two.r.control.selb = last
        reg["band.remove"].fire()
    assert _shared_drops(caught) == []
    assert chain.n == last
    for pid in own:
        assert pid not in two.one.reg
    for pid in aliases:
        assert pid not in meta and pid not in two.a.reg and pid not in two.b.reg
    for pid in (p.id for p in meta if p.id.startswith("band.")):
        assert two.a.reg[pid] is meta[pid] is two.b.reg[pid]


def test_landing_a_layout_rebuilds_the_params_and_restore_lands_the_values(tmp_path):
    reg, _control, lst, _lib = rig(tmp_path / "home")
    lay = {"bands": [{"f": 80, "q": 1}, {"f": 800, "q": 1, "curve": "BUTTER"}]}
    reg["band.analyzer.layout"].set(json.dumps(lay))
    assert lst.chain.n == 2 and "band.analyzer.2.f" not in reg and "band.ctl.2.f" not in reg
    missing = reg.restore({"band.analyzer.1.atk": 0.02, "band.analyzer.1.q": 3.0,
                           "band.analyzer.9.atk": 0.5})
    assert missing == ["band.analyzer.9.atk"]
    assert lst.chain.params[1].atk == 0.02 and lst.chain.spec[1].q == 3.0
    assert lst.chain.layout()["bands"][1]["curve"] == "butter"
    snap = reg.snapshot(ANALYZER_NODE_GROUP)
    assert "band.analyzer.1.q" in snap and "band.analyzer.layout" in snap
    assert "band.sel.q" not in snap and "band.ctl.1.q" not in snap and "band.select" not in snap


def test_an_edited_band_preset_reloads_with_its_layout(tmp_path):
    home = tmp_path / "home"
    reg, control, lst, _lib = rig(home)
    doc = band_presets.doc("Balanced")
    doc["name"] = "Warm"
    doc["values"]["band.1.atk"] = 0.777
    path = put_band(home, "Warm", doc)
    control.add_band()
    control.add_band()
    assert lst.chain.n == 8
    assert control.load_preset("Warm")               # layout included
    assert lst.chain.n == 6 and lst.chain.params[1].atk == 0.777
    doc["values"]["band.1.atk"] = 0.555
    path.write_text(json.dumps(doc))
    control.add_band()
    reg["band.reload"].fire()
    assert lst.chain.n == 6 and lst.chain.params[1].atk == 0.555
    assert control.on_preset() == "Warm"


@pytest.mark.parametrize("row", [
    Binding("pad:S", "output.passthrough", "toggle"),
    Binding("pad:S", "band.ctl.0.curve", "step", 1.0),
    Binding("key:b", "band.ctl.0.fn", "step", 1.0),
    Binding("pad:S", "tempo.bpm", "step", 1.0),
])
def test_a_key_or_pad_button_moves_a_band_meta_param(shell_rig, row):
    p = shell_rig.reg[row.target]
    was = p.value
    assert Bindings().add(row) is row
    act(shell_rig.reg, row)
    assert p.value != was, row.target
