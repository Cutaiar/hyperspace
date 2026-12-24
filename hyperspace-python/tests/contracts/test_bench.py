"""`tools/bench.py`, the performance benchmark: every case's patch loads whole,
so no strain is lost in silence, and what it calls a change is one."""

from __future__ import annotations

import json

import pytest

from hyperspace import headless, library, loadable, ui
from hyperspace.geometry import shape_index
from tools import bench

CASES = {c.name: c for c in bench.cases(shape_index)}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    home = tmp_path_factory.mktemp("bench")
    folder = home / library.LOADABLE
    folder.mkdir()
    for name, c in CASES.items():
        (folder / f"{bench._slug(c)}.json").write_text(json.dumps(c.patch.doc(name, loadable.SAVE_SCHEMA)))
    return headless.make_app(home)


@pytest.mark.parametrize("name", CASES)
def test_a_cases_patch_loads_with_every_value_route_and_cable_it_was_written_with(app, name):
    c = CASES[name]
    assert app.loaded_patch.load(bench._slug(c)) == []
    assert app.loaded_patch.notes == []
    doc = c.patch.doc(name, "")
    held = {(w["from"], w["to"]) for w in app.loaded_patch.graph.free_doc()["wires"]}
    assert {(w["from"], w["to"]) for w in doc["graph"]["wires"]} <= held
    assert {r["target"] for r in doc["routes"]} <= {b.target for b in app.router.table.bindings}
    for pid, v in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(v), pid
    for sid, st in doc["state"].items():
        assert app.reg[f"{sid}.frac_detail"].base == st["fractal"]["detail"]
    assert all(isinstance(app.reg[pid].base, bool) for pid in c.sets)
    assert c.view in ui.PAGE_KEYS
    assert c.edit is None or c.edit in held


def _rows(ms: float, n: int = 40) -> list:
    return [(k / 60, 1000 / 60, {"pass": ms, "render": 1.0, "swap": 9.0}) for k in range(n)]


def test_a_loops_work_leaves_out_its_waits_and_names_the_part_that_took_most():
    got = bench.summed(_rows(2.0), ("swap",))
    assert (got["ms"], got["p95"], got["noise"], got["top"]) == (3.0, 3.0, 0.0, "pass")
    assert got["fps"] == pytest.approx(60)
    assert "ms" not in bench.summed(_rows(2.0, bench.ENOUGH - 1), ("swap",))


@pytest.mark.parametrize(("was", "now", "noise", "said"), [
    (10.0, 10.9, 0.0, False),       # under the share
    (10.0, 11.1, 0.0, True),
    (10.0, 8.0, 0.0, True),         # faster is a change too
    (0.2, 0.3, 0.0, False),         # a big share of nearly nothing
    (10.0, 14.0, 2.0, False),       # inside the noise
])
def test_a_change_is_past_the_share_the_floor_and_the_noise(was, now, noise, said):
    assert bench.changed(was, now, noise) is said


def _run(ms: float, broken: str = "") -> dict:
    loop = bench.summed(_rows(ms), ("swap",))
    return {"schema": bench.SCHEMA, "renderer": "gpu", "size": [1, 1], "cases_key": "k",
            "cases": {"idle": {"engine": {**loop, "gpu": 1.0, "gpu_noise": 0.0, "gpu_top": "scene"}, "panel": loop, "broken": broken}}}


def test_the_table_says_what_got_slower_and_never_reads_a_broken_case():
    assert "SLOWER  idle: engine work 3.00 → 6.00 ms (+100%)" in bench.table(_run(5.0), _run(2.0))
    assert "no change past the noise" in bench.table(_run(2.0), _run(2.0))
    said = bench.table(_run(2.0, "scene did not run"), _run(5.0))
    assert "BROKEN  idle: scene did not run" in said and "faster" not in said


def test_runs_of_another_renderer_or_other_cases_are_not_compared():
    assert bench.same_kind(_run(1.0), _run(2.0)) == ""
    assert "renderer" in bench.same_kind(_run(1.0), {**_run(1.0), "renderer": "other"})
    assert "cases_key" in bench.same_kind(_run(1.0), {**_run(1.0), "cases_key": "older"})
