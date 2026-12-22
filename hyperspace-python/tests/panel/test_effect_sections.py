"""The strip of an effect set out in sections (`ui_sections`): the Mandelbrot's, in order of what a
change does to the picture, with the ranges its terms can move in and its dive points' pictures."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.ui_pane import _spills

from hyperspace import fx, mandel, ui_graph, ui_sections
from panel._1 import strip

N = "mandel.1"
JULIA = 1 + next(i for i, p in enumerate(mandel.DIVE_POINTS) if p.name == "Julia S spiral")


def spec_of(name: str):
    st = fx.FxState()
    st.set_node_counts({})
    return next(x for n, x in st.specs.items() if n.partition(".")[0] == name)


def tops(d, *keys) -> list[float]:
    return [d.rects[f"{N}.{k}"][1] for k in keys]


def test_the_sections_run_from_safe_to_jump_with_the_engine_folded_last(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (_r, d, _st):
        d.run(d.wait(2))
        order = tops(d, "mix", "cycle", "centre_x", "zoom", "iters", "lock", "c_x", "z0_x", "slice", "power",
                     "dive_at")
        assert order == sorted(order) and len(set(order)) == len(order)
        heads = [d.rects[f"section.{N}.{t}"][1] for t in ("look", "travel", "shape", "jump", "engine")]
        assert heads == sorted(heads)
        assert heads[2] < d.rects[f"{N}.lock"][1] < heads[3] < d.rects[f"{N}.dive_next"][1] < heads[4]
        # a term is beside its drive, and Snap beside Steps
        for a, b in (("c_x", "c_drive_x"), ("z0_y", "z0_drive_y"), ("zoom", "dive")):
            assert tops(d, a) == tops(d, b), (a, b)
        assert f"{N}.size" not in d.rects
        d.run(d.click(f"section.{N}.engine"), d.park(), d.wait(2))
        assert {f"{N}.{k}" for k in ("size", "tier", "skip")} <= set(d.rects)
        d.run(d.click(f"section.{N}.look"), d.park(), d.wait(2))
        assert f"{N}.cycle" not in d.rects


@pytest.mark.parametrize("width", [240, 320])
def test_a_continuous_param_is_a_knob_an_up_drag_raises(tmp_path, monkeypatch, width):
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        ui_graph._state(r.panel)["side_w"] = float(width)
        d.run(d.wait(3))
        for key in ("cycle", "centre_x", "zoom", "iters", "c_x", "z0_drive_y", "power"):
            x0, y0, x1, y1 = d.rect(f"{N}.{key}")
            assert x1 - x0 == pytest.approx(y1 - y0), key       # a dial's square, no track
            was = r.reg[f"{N}.{key}"].base
            d.run(d.turn(f"{N}.{key}", 40.0), d.park())
            assert r.reg[f"{N}.{key}"].base > was, key


def test_every_param_of_the_node_is_in_one_section():
    spec = spec_of("mandel")
    keys = [k for s in fx.sections(spec) for row in s["rows"] for c in row for k in ui_sections._keys(c)]
    assert sorted(keys) == sorted([p.key for p in spec.params] + list(fx.extras(spec)))
    assert {s["risk"] for s in fx.sections(spec)} <= set(fx.RISKS) == set(ui_sections.RISKS)


def test_a_param_no_section_names_is_drawn_in_a_last_one(monkeypatch):
    monkeypatch.setattr(mandel, "SECTIONS", mandel.SECTIONS[1:])
    got = fx.sections(spec_of("mandel"))[-1]
    assert got["title"] == fx.MORE and got["rows"] == [["interior"], ["output"], ["cycle"]]


def test_an_effect_whose_half_sets_out_none_is_drawn_as_it_was():
    assert fx.sections(spec_of("acid")) == [] and fx.reading(spec_of("acid"), {}, 0.0)["spans"] == {}


@pytest.mark.parametrize("point, idle, read", [(1, "c", "z0"), (JULIA, "z0", "c")])
def test_a_term_the_slice_ignores_is_dimmed_and_still_takes_a_value(tmp_path, monkeypatch, point, idle, read):
    dimmed = []
    monkeypatch.setattr("hyperspace.ui_fx._dim", lambda lo, hi: dimmed.append((lo.x, lo.y, hi.x, hi.y)))
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        r.reg[f"{N}.on"].set(True)
        r.reg[f"{N}.dive_at"].set(point)
        d.run(d.wait(3))
        dimmed.clear()
        d.run(d.wait(1))

        def dim(key: str) -> bool:
            x0, y0, x1, y1 = d.rects[f"{N}.{key}"]
            return any(a <= (x0 + x1) / 2 <= c and b <= (y0 + y1) / 2 <= e for a, b, c, e in dimmed)
        for part in ("x", "drive_y"):
            assert dim(f"{idle}_{part}") and not dim(f"{read}_{part}")
        assert not dim("slice")
        d.run(d.enter(f"{N}.{idle}_x", 0.25), d.park())
        assert r.reg[f"{N}.{idle}_x"].base == pytest.approx(0.25)


def test_the_strip_shows_the_range_the_engine_found_and_the_lock_changes_it(tmp_path, monkeypatch):
    seen = {}
    real, read = ui_sections._body, ("c_x", "z0_x", "slice")
    monkeypatch.setattr(ui_sections, "_body", lambda panel, pre, spec, *a: (
        seen.update({f"{N}.{k}": spec["reading"]["spans"].get(k) for k in read}), real(panel, pre, spec, *a))[1])
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        r.reg[f"{N}.dive_at"].set(JULIA)
        r.reg[f"{N}.zoom"].set(1e8)
        r.reg[f"{N}.lock"].set(1)

        def settle() -> list:
            for _ in range(200):
                d.run(d.wait(1))
                if seen[f"{N}.c_x"] and seen[f"{N}.slice"]:
                    break
            return seen[f"{N}.c_x"]
        held = settle()
        assert held[1] > 0.01 and held[3] == "wall"
        assert seen[f"{N}.z0_x"] is None
        d.run(d.click(f"{N}.lock"), d.park(), d.wait(3))
        assert r.reg[f"{N}.lock"].base == 0
        free = settle()
        assert 0.0 < free[1] < 1e-6 and free[3] == "drift"


def test_a_distance_is_a_place_on_the_bar_by_its_decade():
    assert ui_sections.span_at(0.0, 4.0) == 0.0 and ui_sections.span_at(4.0, 4.0) == 1.0
    a, b, c = (ui_sections.span_at(x, 4.0) for x in (1e-8, 1e-6, 1e-4))
    assert 0.0 < a < b < c < 1.0 and b - a == pytest.approx(c - b)


def test_the_tiles_are_the_sets_own_points_then_the_rest_and_a_click_goes_there(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        r.reg[f"{N}.dive_at"].set(JULIA)
        d.run(d.wait(3))

        def tiles() -> set[int]:
            return {int(k.rpartition(".")[2]) for k in d.rects if k.startswith(f"tile.{N}.")}
        mine = {i for i, p in enumerate(mandel.DIVE_POINTS, 1) if p.slice == 1.0 and p.power == 2}
        assert tiles() == mine
        d.run(d.click(f"rest.{N}.dive_at"), d.park(), d.wait(2))
        assert tiles() == set(range(1, len(mandel.DIVE_POINTS) + 1))
        d.run(d.click(f"tile.{N}.dive_at.2"), d.park(), d.wait(2))
        at = mandel.DIVE_POINTS[1].at
        assert (r.reg[f"{N}.centre_x"].base, r.reg[f"{N}.centre_y"].base) == (at.real, at.imag)


def test_a_set_with_no_points_says_so(tmp_path, monkeypatch):
    base = {"power": 8, "slice": 1.0, "z0_x": 0.0, "z0_y": 0.0}
    got = mandel.picks(base)["dive_at"]
    assert got["in"] == [] and got["here"] == "Julia · Power 8" and len(got["rest"]) == len(mandel.DIVE_POINTS)
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        r.reg[f"{N}.power"].set(8)
        r.reg[f"{N}.slice"].set(1.0)
        d.run(d.wait(3))
        assert not any(k.startswith(f"tile.{N}.") for k in d.rects) and f"rest.{N}.dive_at" in d.rects


@pytest.mark.parametrize("width", [240, 320])
def test_the_strip_stays_inside_a_narrow_pane(tmp_path, monkeypatch, width):
    """Each control inside the pane's right edge, and a term over its drive where there is no
    room for both."""
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        pane = ui_graph._state(r.panel)
        pane["side_w"] = float(width)
        d.run(d.wait(4))
        d.run(d.click(f"section.{N}.engine"), d.click(f"rest.{N}.dive_at"), d.park(), d.wait(2))
        assert f"{N}.skip" in d.rects and not _spills(d, pane)
        assert (tops(d, "c_x") == tops(d, "c_drive_x")) is (width == 320)


PAIRS = ("centre", "pan", "c", "c_drive", "z0", "z0_drive")


@pytest.mark.parametrize("width", [240, 320])
def test_every_pair_is_a_square_with_a_knob_an_axis(tmp_path, monkeypatch, width):
    """Every x and y of the node: the square moves both in one step, and each has its own knob."""
    spec = spec_of("mandel")
    assert {p.key[:-2] for p in spec.params if p.key.endswith(("_x", "_y"))} == set(PAIRS)
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        ui_graph._state(r.panel)["side_w"] = float(width)
        d.run(d.wait(3))
        for pair in PAIRS:
            x0, y0, x1, y1 = d.rect(f"pad.{N}.{pair}_x")
            assert x1 - x0 == pytest.approx(y1 - y0)
            ids = [f"{N}.{pair}_{axis}" for axis in "xy"]
            assert all(d.rect(i)[1] >= y1 for i in ids)         # the knobs, under it
            d.run(d.reveal(f"pad.{ids[0]}"))
            x0, y0, x1, y1 = d.rect(f"pad.{ids[0]}")
            at = (x0 + 0.8 * (x1 - x0), y0 + 0.3 * (y1 - y0))
            d.run(d.click(at), d.park(), d.wait(1))
            for i, frac in zip(ids, (0.8, 0.7), strict=True):
                p = r.reg[i]
                assert p.base == pytest.approx(p.lo + frac * (p.hi - p.lo), abs=0.02 * (p.hi - p.lo)), i


def test_a_squares_ranges_run_along_its_edges_an_axis_each(tmp_path, monkeypatch):
    bars = []
    real = ui_sections.bar
    monkeypatch.setattr(ui_sections, "bar", lambda dl, x, y, length, span, room, upright=False: (
        bars.append((x, y, length, span, upright)), real(dl, x, y, length, span, room, upright))[1])
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        r.reg[f"{N}.dive_at"].set(JULIA)
        r.reg[f"{N}.zoom"].set(1e8)
        d.run(d.wait(40))
        bars.clear()
        d.run(d.wait(1))
        x0, y0, x1, y1 = d.rect(f"pad.{N}.c_x")
        across = next(b for b in bars if not b[4] and b[0] == pytest.approx(x0) and b[1] >= y1)
        up = next(b for b in bars if b[4] and b[1] == pytest.approx(y0) and b[0] < x0)
        assert across[2] == pytest.approx(x1 - x0) and up[2] == pytest.approx(y1 - y0)
        assert across[3] != up[3] and across[3][3] == "wall" and up[3][3] == "end"
        # a drive has no range, and is level with its term
        assert not any(b[0] == pytest.approx(d.rect(f"pad.{N}.c_drive_x")[0]) for b in bars)
        assert d.rect(f"pad.{N}.c_drive_x")[1] == pytest.approx(y0)


def test_an_off_on_choice_is_a_switch(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        d.run(d.wait(2))
        was = r.reg[f"{N}.lock"].base
        d.run(d.click(f"{N}.lock"), d.park(), d.wait(1))
        assert r.reg[f"{N}.lock"].base == 1 - was
        assert not ui_sections.is_switch(NS(_view=lambda pid: NS(kind=r.reg[f"{N}.skip"].kind, names=["on", "off"])), "")
