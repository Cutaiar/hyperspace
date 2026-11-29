"""What a param is for: flags, the patch / shared-meta / per-deck-meta layer rule."""

from __future__ import annotations

import pytest
from support.undo import boot

from hyperspace import app, hands, headless, params, poi, routing, totem
from hyperspace.deck import Deck
from hyperspace.overlay import Output
from hyperspace.pads import models
from hyperspace.params import (
    META_PARTS,
    PARTS,
    PATCH_GROUPS,
    PER_DECK_META,
    SHARED_META_GROUPS,
    SHARED_META_IDS,
    SHARED_META_KEYS,
    Kind,
    Param,
    Registry,
    is_meta_id,
    is_per_deck_meta_id,
    part_of,
    part_of_id,
)
from hyperspace.routing import Binding, is_meta_row, meta_refusal
from registry._1 import frame as _frame
from registry._1 import (  # noqa: F401
    full_registry,
    layout_rig,
    modulation_rig,
    panel_rig,
    two_decks,
)


def test_the_flags_say_what_a_param_is_for(rig):
    reg, _view, control, *_ = rig
    a = reg["band.sel.atk"]
    assert a.alias and not a.persist and not a.modulatable
    for pid in ("band.select", "preset.select", "rot.phase.XY"):
        assert not reg[pid].persist, pid
    assert not reg["preset.select"].modulatable
    assert not reg["preset.save.0"].modulatable
    assert not reg["preset.load.0"].modulatable  # a person's press, no row's
    assert not reg["camera.reset"].persist       # triggers never persist
    assert reg["view.bright"].persist and reg["view.bright"].modulatable
    assert not reg["view.test_file"].modulatable
    # a source calling modulate on a param that is not modulatable changes nothing at apply
    sel = reg["band.select"]
    sel.set(2)
    _frame(reg, (sel, 1.0))
    assert control.selb == 2 and not sel.modulated


def test_no_meta_param_is_modulatable_whatever_its_declaration_says(shell_rig):
    """Over the whole panel's registry, by the one rule and no list of ids."""
    reg = shell_rig.reg
    meta = [p for p in reg if part_of(p) in META_PARTS]
    assert len(meta) > 102 and not [p.id for p in meta if p.modulatable]
    for pid in ("master.gain", "master.dyn", "master.trim", "band.0.f", "band.0.curve",
                "band.reset", "tempo.bpm", "tempo.nudge", "output.bg", "output.alpha",
                "scene.select", "scene.reset_all", "audio.mic", "preset.load.0", "preset.next"):
        assert is_meta_id(pid) and not reg[pid].modulatable, pid
    assert reg["view.bright"].modulatable and reg["view.speed"].modulatable
    # a declaration cannot say otherwise
    say = {"kind": Kind.CONTINUOUS, "modulatable": True}
    assert not Param("master.new", "New", group="master", **say).modulatable
    assert Param("view.new", "New", group="view", **say).modulatable
    # a group of the patch's with one key of the meta controller's goes by its part
    assert not Param("ghost.mirror", "Mirror", group="ghost", **say).modulatable
    # the id alone says so, as it does at the doors: no group, or another's
    assert not Param("master.x", "X", group="view", **say).modulatable
    assert not Param("tempo.foo", "Foo", group="", **say).modulatable
    assert not Registry().continuous("tempo.foo", "Foo", lambda: 0.0, lambda v: None).modulatable


def _layer_of(p) -> str | None:
    """The layer `p` is in; None: in neither, a bug."""
    part = part_of(p)
    return "meta" if part in META_PARTS else "patch" if part == "patch" else None


def _layer_faults(reg) -> list[str]:
    """Every param of `reg` not in exactly one layer, in words."""
    out = []
    for p in reg:
        claims = [name for name, groups in PARTS.items() if p.group in groups]
        if p.id in SHARED_META_IDS or p.id.rpartition(".")[2] in SHARED_META_KEYS.get(p.group, ()):
            claims = ["shared_meta"]        # (asked first: `part_of_id`)
        if len(claims) != 1:
            out.append(f"{p.id}: group {p.group!r} is in {claims or 'neither layer'}")
        elif _layer_of(p) is None:
            out.append(f"{p.id}: in no layer")
        elif part_of(p) != part_of_id(p.id):
            out.append(f"{p.id}: by the param {part_of(p)}, by the id {part_of_id(p.id)}")
    return out


@pytest.mark.parametrize("subject", ["full registry", "panel registry", "two decks"])
def test_every_param_of_the_app_is_in_exactly_one_layer(subject, tmp_path, shell_rig):
    if subject == "full registry":
        reg = full_registry(tmp_path)
        assert not _layer_faults(reg)
        assert not set(PATCH_GROUPS) & set(SHARED_META_GROUPS)
        persisted = [p for p in reg if p.persist]
        for must in ("hands", "tempo", "lfo", "output", "macro", "band", "desk"):
            assert any(p.group == must for p in persisted), must
        # the desk: knob smoothing is the meta controller's and a show
        # keeps it; the layer latch beside it is still never saved
        assert part_of(reg["desk.slew"]) == "shared_meta" and reg["desk.slew"].persist
        assert not reg["desk.shift"].persist and "desk" in SHARED_META_GROUPS
        for p in persisted:
            assert (p.group in PATCH_GROUPS) + (p.group in SHARED_META_GROUPS) == 1, p.id
            assert part_of(p) in ("patch", "shared_meta"), p.id
            assert p.id.partition(".")[0] == p.group, p.id
        assert all(not p.persist for p in reg if p.id.startswith("rot.phase."))
        assert all(part_of(p) == PER_DECK_META and not p.persist for p in reg.group("preset"))
    elif subject == "panel registry":
        # the panel's own `ui.*` and the outputs' switches
        assert not _layer_faults(shell_rig.reg)
        assert any(p.group == "ui" for p in shell_rig.reg)
        assert any(p.id.startswith("output.") for p in shell_rig.reg)
    else:
        one = boot(tmp_path / "home").deck
        two = Deck.beside(one)
        # the groups only `app.main` adds, as it adds them
        hands.register(one.reg, hands.HandSettings.from_config({}))
        if "output.monitor" not in one.reg:
            Output(None, None).register(one.reg)
        totem.register(one.reg, totem.TotemState())
        poi.register(one.reg, poi.PoiState(), {})
        app._share_experiments(one.reg, two.reg, poi_cfg={})
        for deck in (one, two):
            assert not _layer_faults(deck.reg)
        assert any(p.group == "fx" for p in one.reg)
        assert {"hands", "output", "desk", "totem", "poi", "deck", "preset"} <= {
            p.group for p in one.reg}
        for deck in (one, two):
            # a deck's dial readings are its own patch params
            for pid in ("pad.dial.left", "pad.dial.right"):
                assert part_of(deck.reg[pid]) == "patch" and deck.reg[pid].persist
                assert pid in deck.reg.snapshot(part="patch")
            assert part_of(deck.reg["pad.dial.swap"]) == "patch"
        assert one.reg["pad.dial.left"] is not two.reg["pad.dial.left"]


def test_part_of_id_agrees_with_part_of_and_classes_unknown_ids(tmp_path):
    # the doors judge by id (a table has no registry), the panel by the param
    app = headless.make_app(tmp_path)
    assert not [p.id for p in app.reg if part_of(p) != part_of_id(p.id)]
    # an id this build lacks is still classed
    assert is_meta_id("preset.a.new.verb") and is_per_deck_meta_id("poi.a.new.dial")
    assert meta_refusal("preset.a.new.verb") is not None
    assert not is_meta_id(None) and not is_meta_id("")
    # a param with no group is in no part: never handed to the meta controller
    p = Param("master.thing", "x", Kind.TOGGLE, group=None)
    assert part_of(p) is None and p._part is None
    meta_reg, a, _b = two_decks()
    a.add(p)
    assert "master.thing" in a and "master.thing" not in meta_reg


@pytest.mark.parametrize("model", [m for m in models.MODELS.values() if m.layout], ids=lambda m: m.id)
def test_a_layout_row_on_a_meta_param_is_a_persons_and_no_patch_route_reaches_it(model):
    """The two layers: a pad button is a person's row, so a model's
    row on a meta param stands; the same param on a patch's route is refused; and
    no model's row lives in a table, so no load can carry one."""
    _, _, router, _ = layout_rig(model)
    table_rows = router.table.of("pad", "hat")
    metas = 0
    for b in routing.layout_of(model).rows:
        assert routing.is_meta_row(b) and routing.meta_row_refusal(b) is None
        assert b not in table_rows
        if params.is_meta_id(b.target):
            metas += 1
            assert routing.meta_row_refusal(routing.Binding("axis:LX", b.target, "push")) is not None
    assert metas >= 1
    # a push route on a pair is the patch's, a step row the table's
    assert is_meta_row(Binding("pair:hat.N/hat.S", "view.bright", "step", 1.0))
    assert not is_meta_row(Binding("pair:hat.N/hat.S", "view.bright", "push", 0.5))
