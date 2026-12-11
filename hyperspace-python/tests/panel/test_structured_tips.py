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


def _owner_view():
    """A view of two nodes, one cable from key's out to shape's form."""
    key = NS(id="key.1", label="key")
    shape = NS(id="shape.1", label="shape")
    out = NS(name="out", direction="out", type="value", param=None, addr=None,
             id="key.1.out", live=0.5)
    form = NS(name="form", direction="in", type="value", param="shape.1.form",
              addr=None, id="shape.1.form", live=None)
    owners = {"key.1.out": (key, out), "shape.1.form": (shape, form)}
    nodes = {"key.1": key, "shape.1": shape}
    cable = NS(id="c1", src_port="key.1.out", dst_port="shape.1.form", kind="patch",
               type="value", live=0.5, dormant=False, depth=None, label="", inside=None)
    return NS(owner=lambda pin: owners.get(pin), node=lambda nid: nodes.get(nid),
              cables=[cable]), cable


def test_a_cable_card_draws_the_route_and_rows():
    from hyperspace.ui_graph import cable_card
    view, cable = _owner_view()
    tip = cable_card(view, cable)
    assert tip.route.src == "key" and tip.route.dst == "shape"
    assert tip.eyebrow == "value · cable"
    assert any("key out" in line and "shape form" in line for line in tip.lines)
    assert tip.facts[0].label == "reading" and tip.facts[0].value == "0.50"
    assert tip.facts[0].tone == "live"


def test_a_dormant_cable_card_marks_the_reading_and_the_route():
    from hyperspace.ui_graph import cable_card
    view, cable = _owner_view()
    cable.dormant = True
    tip = cable_card(view, cable)
    assert tip.facts[0].value == "dormant" and tip.facts[0].tone == "warn"
    assert tip.route.color is not None
    plain, plain_cable = _owner_view()
    assert cable_card(plain, plain.cables[0]).route.color is None


def test_a_pin_card_carries_direction_type_reading_and_cables():
    from hyperspace.ui_graph import pin_card
    view, _ = _owner_view()
    hit = view.owner("shape.1.form")
    tip = pin_card({}, view, "shape.1.form", hit)
    assert tip.eyebrow == "input · value"
    assert tip.title.startswith("shape.1.form")
    labels = {f.label: (f.value, f.tone) for f in tip.facts}
    assert labels["reading"] == ("not live", "warn")
    assert labels["connected"] == ("1 cable", None)


def test_a_pin_card_lists_what_a_collapsed_desk_hides():
    from hyperspace.ui_graph import pin_card
    view, cable = _owner_view()
    cable.inside = "desk.1"
    st = {"unfolded": set()}
    view.cables[0].inside = "desk.1"
    tip = pin_card(st, view, "shape.1.form", view.owner("shape.1.form"))
    assert any("collapsed" in line for line in tip.lines)


def test_every_graph_card_draws_inside_the_tooltip(tip_context):
    from hyperspace.ui_graph import cable_card, pin_card
    view, cable = _owner_view()
    def body():
        ui.tooltip(cable_card(view, cable))
        ui.tooltip(pin_card({}, view, "shape.1.form", view.owner("shape.1.form")))
    _frame(body)
