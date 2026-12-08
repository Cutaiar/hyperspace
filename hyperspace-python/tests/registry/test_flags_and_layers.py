"""What a param is for: flags, the patch / shared-meta / per-deck-meta layer rule."""

from __future__ import annotations

import pytest
from support.analyzer import engine
from support.params import make
from support.ui_shell import build_rig

from hyperspace import headless, params, routing, view
from hyperspace.control import Control
from hyperspace.pads import models
from hyperspace.params import (
    META_PARTS,
    PARTS,
    PATCH_GROUPS,
    PER_DECK_META,
    SHARED_META_GROUPS,
    SHARED_META_IDS,
    Kind,
    Param,
    Registry,
    build_meta,
    build_patch,
    is_meta_id,
    is_per_deck_meta_id,
    part_of,
    part_of_id,
)
from hyperspace.routing import is_meta_row, meta_refusal
from hyperspace.view import ViewState


@pytest.fixture()
def rig(tmp_path):
    reg, view, *rest = make(tmp_path)
    # a file-path param: the registry declares no TEXT param of its own,
    # so the kind is held to its contract on one declared here
    view.test_file = ""
    reg.text("view.test_file", "Test file", lambda: view.test_file,
             lambda v: setattr(view, "test_file", v), group="view")
    return (reg, view, *rest)


@pytest.fixture()
def panel(tmp_path):
    with build_rig(tmp_path) as r:
        yield r


def _frame(reg, *mods):
    """One frame: every source calls modulate, then the registry applies."""
    for p, u in mods:
        p.modulate(u)
    reg.apply()


def _two_decks():
    audio, _ = engine()
    meta_reg = build_meta(Control(audio), audio)
    return meta_reg, build_patch(ViewState(), meta_reg=meta_reg), \
        build_patch(ViewState(), meta_reg=meta_reg)


def layer_of(p) -> str | None:
    """The layer `p` is in; None: in neither, a bug."""
    part = part_of(p)
    return "meta" if part in META_PARTS else "patch" if part == "patch" else None


def layer_faults(reg) -> list[str]:
    """Every param of `reg` not in exactly one layer, in words."""
    out = []
    for p in reg:
        claims = [name for name, groups in PARTS.items() if p.group in groups]
        if p.id in SHARED_META_IDS:
            claims = ["shared_meta"]        # (asked first: `part_of_id`)
        if len(claims) != 1:
            out.append(f"{p.id}: group {p.group!r} is in {claims or 'neither layer'}")
        elif layer_of(p) is None:
            out.append(f"{p.id}: in no layer")
        elif part_of(p) != part_of_id(p.id) and p.group != "analyzer":   # DEBT: analyzer-ids-two-parts
            out.append(f"{p.id}: by the param {part_of(p)}, by the id {part_of_id(p.id)}")
    return out


def test_the_flags_say_what_a_param_is_for(rig):
    reg, _view, control, *_ = rig
    a = reg["band.sel.atk"]
    assert a.alias and not a.persist and not a.modulatable
    for pid in ("band.select", "preset.select", "shape.1.phase.XY"):
        assert not reg[pid].persist, pid
    assert not reg["preset.select"].modulatable
    assert not reg["preset.save.0"].modulatable
    assert not reg["preset.load.0"].modulatable  # a person's press, no row's
    assert not reg["shape.1.reset"].persist       # triggers never persist
    assert reg["shape.1.bright"].persist and reg["shape.1.bright"].modulatable
    assert not reg["view.test_file"].modulatable
    sel = reg["band.select"]
    sel.set(2)
    _frame(reg, (sel, 1.0))
    assert control.selb == 2 and not sel.modulated


def test_no_meta_param_is_modulatable_whatever_its_declaration_says(panel):
    """Over the whole panel's registry, by the one rule and no list of ids."""
    reg = panel.reg
    meta = [p for p in reg if part_of(p) in META_PARTS]
    assert len(meta) > 102 and not [p.id for p in meta if p.modulatable]
    # an analyzer device's: the meta controller's by its group, though its
    # spelling is an analyzer node's (a patch's) by the id
    for pid in ("band.analyzer.gain", "band.analyzer.dyn", "band.analyzer.trim",
                "band.analyzer.0.f", "band.analyzer.0.curve", "band.analyzer.layout"):
        assert part_of(reg[pid]) in META_PARTS and not reg[pid].modulatable, pid
        assert meta_refusal(pid, reg[pid]) is not None and meta_refusal(pid) is None, pid
    for pid in ("band.ctl.gain", "band.ctl.0.post", "band.sel.atk", "band.reset", "tempo.bpm", "tempo.nudge", "output.bg", "output.alpha",
                "band.preset", "band.reload", "audio.mic", "preset.load.0", "preset.next"):
        assert is_meta_id(pid) and not reg[pid].modulatable, pid
    assert reg["shape.1.bright"].modulatable and reg["shape.1.speed"].modulatable
    say = {"kind": Kind.CONTINUOUS, "modulatable": True}
    assert not Param("band.new", "New", group="analyzer", **say).modulatable
    assert Param("band.new.gain", "New", group="bands", **say).modulatable
    assert Param("view.new", "New", group="view", **say).modulatable
    # a group of the patch's with one key of the meta controller's goes by its part
    assert not Param("hands.mirror", "Mirror", group="ghost", **say).modulatable
    # the id alone says so, as it does at the doors: no group, or another's
    assert not Param("band.x", "X", group="view", **say).modulatable
    assert not Param("tempo.foo", "Foo", group="", **say).modulatable
    assert not Registry().continuous("tempo.foo", "Foo", lambda: 0.0, lambda v: None).modulatable


def _deck(which):
    meta_reg, a, b = _two_decks()
    return meta_reg, {"deck a": a, "deck b": b}[which], (a, b)


@pytest.mark.parametrize("which", ["deck a", "deck b", "panel"])
def test_every_param_of_the_app_is_in_exactly_one_layer(which, tmp_path):
    """Every param, every persisted one included, is in exactly one of patch,
    shared meta and per-deck meta; each persisted id's first segment is its
    group (`Install._is_session` splits an unattached file by it); a deck's dial
    readings are its own."""
    if which == "panel":
        with build_rig(tmp_path) as r:
            reg = r.reg
            assert not layer_faults(reg)
            assert any(p.group == "ui" for p in reg)        # the panel's own
            assert any(p.id.startswith("output.") for p in reg)
            persisted = [p for p in reg if p.persist]
            for must in ("hands", "tempo", "lfo", "output", "macro", "analyzer", "desk"):
                assert any(p.group == must for p in persisted), must
            # the desk: knob smoothing is the meta controller's and a show
            # keeps it; the layer latch beside it is still never saved
            assert part_of(reg["desk.slew"]) == "shared_meta" and reg["desk.slew"].persist
            assert not reg["desk.shift"].persist and "desk" in SHARED_META_GROUPS
            assert all(not p.persist for p in reg if p.id.startswith("shape.1.phase."))
            assert all(part_of(p) == PER_DECK_META and not p.persist for p in reg.group("preset"))
    else:
        _meta, reg, (a, b) = _deck(which)
        assert not layer_faults(reg)
        persisted = [p for p in reg if p.persist]
        assert a.dial_modes is not b.dial_modes
        assert a.dial_modes == b.dial_modes == {"L": "petal", "R": "blend"}
        assert part_of(reg["pad.dial.left"]) == "patch" and part_of(reg["pad.dial.right"]) == "patch"
    assert not set(PATCH_GROUPS) & set(SHARED_META_GROUPS)
    for p in persisted:
        assert (p.group in PATCH_GROUPS) + (p.group in SHARED_META_GROUPS) == 1, p.id
        assert part_of(p) in ("patch", "shared_meta"), p.id
        # (an effect node's params are `<node id>.<key>`, in the effects'
        # group; a hands node's in its look's, `ghost`; the shape's in the
        # sections that show them; an analyzer device's `band.<id>.<key>`,
        # in the group `analyzer`)
        assert p.id.partition(".")[0] == p.group or (
            p.group == "analyzer" and p.id.startswith("band.")) or (
            p.group == "fx" and view.effect_owner(p.id) is not None) or (
            p.group == "ghost" and view.node_owner(p.id) is not None) or (
            p.group in ("view", "rot", "transform") and view.node_owner(p.id) == view.SHAPE), p.id


def test_part_of_id_agrees_with_part_of_and_classes_unknown_ids(tmp_path):
    """The doors judge by id (a table has no registry), the panel by the param.
    Over a whole app's registry the two can never disagree."""
    app = headless.make_app(tmp_path)
    assert not [p.id for p in app.reg if part_of(p) != part_of_id(p.id)
                and p.group != "analyzer"]                  # DEBT: analyzer-ids-two-parts
    assert part_of_id("band.bass.0.atk") == "patch" and part_of_id("band.ctl.0.atk") == "shared_meta"
    assert is_meta_id("preset.a.new.verb") and is_per_deck_meta_id("poi.a.new.dial")
    assert meta_refusal("preset.a.new.verb") is not None
    assert not is_meta_id(None) and not is_meta_id("")
    # `group=None` is in no part — never handed to the meta controller for an
    # id that starts like a shared meta group's
    p = Param("tempo.thing", "x", Kind.TOGGLE, group=None)
    assert part_of(p) is None and p._part is None
    meta_reg, a, _b = _two_decks()
    a.add(p)
    assert "tempo.thing" in a and "tempo.thing" not in meta_reg


# the pad rows a table keeps: none of a model's layout rows is among them
TABLE_ROWS = [
    routing.Binding("pad:S", "shape.1.faces", "toggle"),
    routing.Binding("pad:LB", "shape.1.form", "step", -1.0),
    routing.Binding("pad:RB", "shape.1.form", "step", 1.0),
    routing.Binding("pad:VIEW", "tempo.tap", "fire"),
    routing.Binding("pad:LSTICK", "shape.1.points", "toggle"),
    routing.Binding("pad:LP", "shape.1.lines", "toggle"),
    routing.Binding("pad:MENU", "shape.1.lines", "toggle"),
]


@pytest.mark.parametrize("model", [m for m in models.MODELS.values() if m.layout],
                         ids=lambda m: m.id)
def test_a_layout_row_on_a_meta_param_is_a_persons_and_no_patch_route_reaches_it(model):
    """A pad button is a person's row, so a model's row on a meta param stands;
    the same param on a patch's route is refused; and no model's row lives in a
    table, so no load can carry one."""
    table_rows = routing.Bindings(list(TABLE_ROWS)).of("pad", "hat")
    metas = 0
    for b in routing.layout_of(model).rows:
        assert routing.is_meta_row(b) and routing.meta_row_refusal(b) is None
        assert b not in table_rows
        if params.is_meta_id(b.target):
            metas += 1
            assert routing.meta_row_refusal(routing.Binding("axis:LX", b.target, "push")) is not None
    assert metas >= 1
    # a step row on a pair is the table's, a push route on a pair the patch's
    assert is_meta_row(routing.Binding("pair:hat.N/hat.S", "shape.1.bright", "step", 1.0))
    assert not is_meta_row(routing.Binding("pair:hat.N/hat.S", "shape.1.bright", "push", 0.5))
