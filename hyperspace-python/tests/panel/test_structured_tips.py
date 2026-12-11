"""The structured tooltip: a `Tip` draws every block inside the tooltip
window with fonts balanced, a plain string still draws as it did, and the
deck chip's hover says the deck's own state — on air or off, shown here or
a click away."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui

from hyperspace import ui
from hyperspace.ui_graph import deck_tip


@pytest.fixture
def tip_context():
    """A headless imgui context with the panel's faces, as the tooltips draw in it."""
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(820, 820)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    ui.apply_style()
    ui.load_fonts()
    try:
        yield
    finally:
        imgui.destroy_context(ctx)


def _frame(body):
    imgui.new_frame()
    body()
    imgui.end_frame()


def test_every_block_of_a_structured_tip_draws(tip_context):
    tip = ui.Tip(
        eyebrow="input · value",
        title="depth",
        summary="How far the route pushes the param.",
        lines=("one thing worth knowing", "another, kept apart"),
        facts=(ui.Fact("reading", "not live", "warn"),
               ui.Fact("connected", "2 cables"),
               ui.Fact("error", "refused", "bad"),
               ui.Fact("air", "on air", "live")),
        actions=(ui.Action("/", "disclose fully"),
                 ui.Action("", "drag pin to pin to cable it")))
    def body():
        ui.tooltip(tip)
    _frame(body)                      # a bad draw (unbalanced fonts, a bad call) raises here


def test_a_plain_string_still_draws_as_it_did(tip_context):
    def body():
        ui.tooltip("one % percent %% string")
    _frame(body)


def test_only_the_blocks_a_tip_carries_draw(tip_context):
    def body():
        ui.tooltip(ui.Tip(title="depth"))
    _frame(body)


def _meta(**kw):
    one, two = object(), object()
    base = {"panel": one, "on_air": one, "off_air": two,
            "deck_name": lambda deck: "deck 1" if deck is one else "deck 2"}
    base.update(kw)
    return NS(**base), one, two


def test_the_deck_tip_says_the_decks_own_air_state():
    meta, one, two = _meta()
    on = deck_tip(meta, one)
    assert on.title == "deck 1 is on air"
    assert on.facts[0].value == "on air" and on.facts[0].tone == "live"
    off = deck_tip(meta, two)
    assert off.title == "deck 2 is off air"
    assert off.facts[0].tone == "warn"


def test_the_deck_tip_invites_the_click_only_on_the_other_deck():
    meta, one, two = _meta()
    assert deck_tip(meta, one).summary.startswith("This is the deck")
    assert deck_tip(meta, two).summary.startswith("Click")


def test_the_deck_tip_keeps_the_paragraphs_facts_as_separate_lines():
    meta, one, _ = _meta()
    lines = deck_tip(meta, one).lines
    assert len(lines) == 3
    assert any("crossfader" in line for line in lines)
    assert any("players' duties" in line for line in lines)
    assert any("new makes its patch" in line for line in lines)


def test_tooltip_dispatches_a_tip_to_the_structured_card(monkeypatch):
    said = []
    monkeypatch.setattr(ui, "draw_tip", said.append)
    monkeypatch.setattr(ui.imgui, "begin_tooltip", lambda: True)
    monkeypatch.setattr(ui.imgui, "end_tooltip", lambda: None)
    tip = ui.Tip(title="depth")
    ui.tooltip(tip)
    assert said == [tip]
