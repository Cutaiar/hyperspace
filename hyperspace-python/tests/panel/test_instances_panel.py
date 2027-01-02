"""An instancing node's panel: its copies' section, which rows show by what is
on, every control writing its own param."""

from __future__ import annotations

from contextlib import contextmanager

from imgui_bundle import imgui
from support.ui_shell import INSTANCES_BODY, build_rig, instances_frame, page_frame, with_instances
from ui_driver import Driver

from hyperspace import ui_fields, ui_graph, ui_instances
from hyperspace.app import CONTROL_SIZE
from hyperspace.field import NAMES
from hyperspace.modspec import CLOCK_TEMPO
from panel._1 import TALL, WIDE, copies_page, hold


@contextmanager
def _pane(tmp_path, monkeypatch):
    """The panel with the instancing node selected (the frame copies the shape
    through it), its panel in GRAPH's pane beside the canvas, the window tall
    enough that every row is on screen."""
    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(WIDE[0], TALL)
        d = Driver(step=lambda: instances_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        ui_graph._state(r.panel)["side_w"] = ui_graph.SIDE_W
        d.run(d.wait(4))
        yield r, d


def test_selecting_the_node_shows_its_copies_and_what_they_are_of(tmp_path, monkeypatch):
    said: list[str] = []
    real = imgui.text_disabled
    monkeypatch.setattr(imgui, "text_disabled", lambda s, *a: (said.append(s), real(s, *a))[1])
    with _pane(tmp_path, monkeypatch) as (r, d):
        assert r.panel.graph_selected == "render:instances.1"
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.layout"].set(NAMES.index("fcc"))
        r.reg["instances.1.motion"].set(1)
        d.run(d.wait(3))
        for k in ("count", "fit", "layout", "motion", "amplitude", "rate", "phase", "spacing",
                  "perspective"):
            d.rect(f"instances.1.{k}")                  # drawn (raises if not)
        assert ui_instances.of_line("shape.1") in said
        tops = [d.rect(f"instances.1.{k}")[1] for k in ("count", "layout", "spacing",
                                                         "motion", "amplitude")]
        assert tops == sorted(tops)
        for k in ("count", "spacing", "perspective", "amplitude", "phase"):
            assert ui_fields.is_knob(r.panel, f"instances.1.{k}"), k


def test_the_motion_row_draws_amplitude_and_phase_as_knobs_side_by_side(tmp_path, monkeypatch):
    with _pane(tmp_path, monkeypatch) as (r, d):
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.motion"].set(1)
        d.run(d.wait(3))
        amp, phase = "instances.1.amplitude", "instances.1.phase"
        assert ui_fields.is_knob(r.panel, amp) and ui_fields.is_knob(r.panel, phase)
        assert ui_fields.is_knob(r.panel, "instances.1.rate")
        ax0, ay0, ax1, ay1 = d.rect(amp)
        px0, py0, px1, py1 = d.rect(phase)
        assert ax1 - ax0 == ay1 - ay0 and px1 - px0 == py1 - py0   # a knob is square
        assert ay1 - ay0 > ui_fields.slider_h() / 2 and px1 - px0 == ax1 - ax0
        assert ay0 == py0 and ax1 <= px0                       # one row, amplitude first
        pane_x = imgui.get_io().display_size.x - ui_graph.SIDE_W
        assert ax0 >= pane_x and px1 <= imgui.get_io().display_size.x
        assert d.rect("instances.1.clock")[1] >= max(ay1, py1)  # the clock row under them


def test_the_clock_row_shows_while_anything_can_move(tmp_path, monkeypatch):
    with copies_page(tmp_path, monkeypatch) as (r, d):
        assert "instances.1.clock" not in d.rects              # still, not nested
        r.reg["instances.1.levels"].set(3)
        d.run(d.wait(2))
        assert "instances.1.clock" in d.rects
        assert "instances.1.rate" not in d.rects               # a dive alone has no rate
        r.reg["instances.1.motion"].set(1)
        d.run(d.wait(2))
        assert "instances.1.rate" in d.rects
        r.reg["instances.1.clock"].set(CLOCK_TEMPO)
        d.run(d.wait(2))
        assert "instances.1.division" in d.rects and "instances.1.rate" not in d.rects


def test_the_rows_past_the_count_show_only_with_more_than_one(tmp_path, monkeypatch):
    with copies_page(tmp_path, monkeypatch) as (r, d):
        assert "instances.1.perspective" in d.rects and "instances.1.layout" in d.rects
        assert "instances.1.amplitude" not in d.rects          # still: no motion rows
        r.reg["instances.1.motion"].set(2)
        d.run(d.wait(2))
        assert "instances.1.amplitude" in d.rects and "instances.1.rate" in d.rects
        r.reg["instances.1.layout"].set(NAMES.index("grid"))
        d.run(d.wait(2))
        assert "instances.1.perspective" not in d.rects and "instances.1.spacing" in d.rects
        r.reg["instances.1.count"].set(1)
        d.run(d.wait(2))
        assert "instances.1.count" in d.rects and "instances.1.fit" in d.rects
        assert "instances.1.layout" not in d.rects and "instances.1.spacing" not in d.rects


def test_the_nests_ratio_and_dive_show_only_with_more_than_one_level(tmp_path, monkeypatch):
    with _pane(tmp_path, monkeypatch) as (r, d):
        d.rect("instances.1.levels")                           # one copy can nest
        assert "instances.1.ratio" not in d.rects and "instances.1.dive" not in d.rects
        r.reg["instances.1.levels"].set(6)
        d.run(d.wait(3))
        assert r.view.nodes["instances.1"].levels == 6
        lx0, ly0, _, _ = d.rect("instances.1.levels")
        rx0, ry0, _, _ = d.rect("instances.1.ratio")
        assert ly0 == ry0 and lx0 < rx0                        # one row, levels first
        assert ui_fields.is_knob(r.panel, "instances.1.levels")
        assert ui_fields.is_knob(r.panel, "instances.1.ratio")
        assert ui_fields.is_knob(r.panel, "instances.1.dive")
        assert d.rect("instances.1.dive")[1] > ly0 and d.rect("instances.1.depth")[1] > ly0
        r.reg["instances.1.count"].set(0)
        d.run(d.wait(3))
        assert "instances.1.levels" not in d.rects             # nothing drawn: nothing to nest


def test_a_click_on_the_nodes_panel_writes_its_param(tmp_path, monkeypatch):
    with _pane(tmp_path, monkeypatch) as (r, d):
        was = bool(r.reg["instances.1.fit"].base)
        d.run(d.click("instances.1.fit"), d.park(), d.wait(1))
        assert bool(r.reg["instances.1.fit"].base) is not was
        assert r.view.nodes["instances.1"].fit is not was


def test_a_select_on_the_nodes_panel_keeps_clear_of_every_label(tmp_path, monkeypatch):
    """The layout's and the motion's selects, with every row up: each trigger ends
    before the next row's slider label begins, so a right-click on a label opens
    that label's param's menu."""
    from hyperspace.ui import Panel

    labels: dict[str, tuple] = {}
    real = Panel._ctx_label

    def ctx_label(self, a):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        labels[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return real(self, a)
    monkeypatch.setattr(Panel, "_ctx_label", ctx_label)
    with _pane(tmp_path, monkeypatch) as (r, d):
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.layout"].set(NAMES.index("fcc"))
        r.reg["instances.1.motion"].set(1)
        d.run(d.wait(3))
        labels.clear()
        d.run(d.wait(1))
        assert {"instances.1.amplitude", "instances.1.rate"} <= set(labels)
        for pid in ("instances.1.layout", "instances.1.motion"):
            x0, y0, x1, y1 = d.rect(pid)
            for other, (lx0, ly0, lx1, ly1) in labels.items():
                if other != pid:
                    apart = lx1 <= x0 or lx0 >= x1 or ly1 <= y0 or ly0 >= y1
                    assert apart, (pid, other, (x0, y0, x1, y1), (lx0, ly0, lx1, ly1))


def test_the_copies_sit_in_a_group_titled_with_the_node_and_drop_its_name(tmp_path, monkeypatch):
    words: list[str] = []
    real = ui_fields.text
    monkeypatch.setattr(ui_fields, "text", lambda dl, x, y, h, s, *a: (words.append(s),
                                                                        real(dl, x, y, h, s, *a))[1])
    with _pane(tmp_path, monkeypatch) as (r, d):
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.motion"].set(1)
        d.run(d.wait(3))
        assert "Instances 1" in words
        assert {"Amplitude", "speed", "Spacing", "Phase", "Count", "Layout"} <= set(words)
        assert not any(w.startswith("Instances 1 ") for w in words)
        assert r.reg["instances.1.amplitude"].label.startswith("Instances 1 ")


def test_the_rows_follow_the_effective_layout_while_a_source_rides_it(tmp_path, monkeypatch):
    """A lattice's base ridden down to the grid: the perspective row goes with
    what the copies are, and the base the select writes stays the lattice."""
    layout = "instances.1.layout"
    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], TALL)
        r.reg["instances.1.count"].set(12)
        r.reg[layout].set(NAMES.index("fcc"))
        ride = {layout: 0.0}

        def step():
            hold(r.reg, ride)
            page_frame(r.panel, INSTANCES_BODY)
        d = Driver(step=step)
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        assert "instances.1.perspective" in d.rects
        ride[layout] = -1.0
        d.run(d.wait(3))
        assert r.reg[layout].value == NAMES.index("grid")
        assert r.reg[layout].base == NAMES.index("fcc")
        assert "instances.1.perspective" not in d.rects and "instances.1.spacing" in d.rects


def test_a_node_missing_a_param_reads_it_as_nothing_on(tmp_path, monkeypatch):
    """`spec` over a node whose deck lacks the motion and layout: no motion
    rows and a flat layout's, rather than a failed frame."""
    with copies_page(tmp_path, monkeypatch) as (r, _d):
        assert ui_instances.value(r.panel, "instances.1.nothing") == 0.0
        drawn = ui_instances.cells(ui_instances.spec(r.panel, "instances.1"))
        assert "instances.1.perspective" in drawn
        c = r.panel.client
        real = c.describe
        monkeypatch.setattr(c, "describe", lambda pid: None if pid.endswith(
            (".motion", ".layout")) else real(pid))
        drawn = ui_instances.cells(ui_instances.spec(r.panel, "instances.1"))
        assert "instances.1.amplitude" not in drawn and "instances.1.perspective" not in drawn
        assert "instances.1.spacing" in drawn


def test_a_click_on_a_radio_cell_picks_that_choice(tmp_path, monkeypatch):
    with _pane(tmp_path, monkeypatch) as (r, d):
        r.reg["instances.1.count"].set(12)
        d.run(d.wait(3))
        d.run(d.click(f"instances.1.layout.{NAMES.index('ring')}"), d.park(), d.wait(1))
        assert r.reg["instances.1.layout"].base == NAMES.index("ring")
