"""`tools/bench_hw.py`, the on-hardware benchmark: every case's patch loads
whole, a part's jobs are the ones that did something, and a part that is
lacking or failing is said, never measured as fast."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from hyperspace import headless, library, loadable, peopletrack
from hyperspace.surface import commands
from tools import bench, bench_hw

CASES = {c.name: c for c in bench_hw.cases("Some Camera")}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    home = tmp_path_factory.mktemp("bench")
    folder = home / library.LOADABLE
    folder.mkdir()
    for name, c in CASES.items():
        (folder / f"{bench._slug(c)}.json").write_text(json.dumps(c.patch.doc(name, loadable.SAVE_SCHEMA)))
    return headless.make_app(home)


@pytest.mark.parametrize("name", CASES)
def test_a_cases_patch_loads_with_every_value_and_cable_it_was_written_with(app, name):
    c = CASES[name]
    assert app.loaded_patch.load(bench._slug(c)) == []
    assert app.loaded_patch.notes == []
    doc = c.patch.doc(name, "")
    held = {(w["from"], w["to"]) for w in app.loaded_patch.graph.free_doc()["wires"]}
    assert {(w["from"], w["to"]) for w in doc["graph"]["wires"]} <= held
    for pid, v in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(v), pid


@pytest.mark.parametrize("name", CASES)
def test_a_case_names_real_parts_and_undoes_what_it_starts(name):
    c = CASES[name]
    assert set(c.parts) <= set(bench_hw.PARTS)
    assert set(c.drive) <= set(c.parts) & set(bench_hw.DRIVERS)
    assert [(v, i) for v, i, _ in c.start] == [(v, i) for v, i, _ in c.stop]
    assert all(a == {"on": True} for *_, a in c.start) and all(a == {"on": False} for *_, a in c.stop)
    assert all(v in commands.MEDIA_VERBS or v == "set" for v, *_ in c.start)


class _Part:
    error = ""
    status = "sending"

    def work(self, got):
        if isinstance(got, Exception):
            raise got
        return got


def test_a_job_is_a_call_that_did_something():
    works, part = bench_hw.Works(), type("P", (_Part,), {})
    works.timed("dream", part, "work")
    p = part()
    assert p.work(None) is None
    assert p.work(3) == 3
    p.work(False)
    with pytest.raises(ValueError, match="no net"):
        p.work(ValueError("no net"))
    got = works.take("")
    assert len(got["rows"]["dream"]) == 2 and got["errors"] == {"dream": "ValueError: no net"}
    p.status = "error: no server"
    p.work(1)
    assert works.take("") == {"rows": {k: [] for k in bench_hw.PARTS}, "errors": {"dream": "error: no server"}}


def test_a_driven_part_is_fed_until_told_to_stop(monkeypatch):
    class Pose:
        name = device = "fake"

        def open(self): ...
        def close(self): ...
        def run(self, picture):
            return []

    monkeypatch.setattr(peopletrack, "pick_backend", Pose)
    monkeypatch.setattr(peopletrack.PeopleTracker.__init__, "__kwdefaults__",
                        {**peopletrack.PeopleTracker.__init__.__kwdefaults__, "backend": Pose})
    works = bench_hw.Works()
    works.timed("pose", Pose, "run")
    works.drive("pose")
    end = time.monotonic() + 10
    while len(works.rows["pose"]) < 3 and time.monotonic() < end:
        time.sleep(0.01)
    assert len(works.rows["pose"]) >= 3 and not works.errors
    works.drive("")
    works.take("")
    time.sleep(0.1)
    assert works.rows["pose"] == []


def test_a_driver_that_fails_is_said(monkeypatch):
    def broken(_works):
        raise RuntimeError("no Metal")
        yield
    monkeypatch.setitem(bench_hw.DRIVERS, "mlx", broken)
    works = bench_hw.Works()
    works.drive("mlx")
    works._stops[0][1].join(5)
    assert works.errors == {"mlx": "RuntimeError: no Metal"}


def test_a_case_lacking_a_part_is_skipped_with_why():
    lacks = {"dream": "no weights"}
    with pytest.raises(SystemExit, match="dream skipped: no weights"):
        bench_hw.runner(lacks, "")(SimpleNamespace(), [CASES["dream"]], (1, 1), 1.0)


def _run(ms: float, **case) -> dict:
    loop = bench.summed([(k / 60, 1000 / 60, {"pass": 2.0}) for k in range(40)], ())
    part = bench_hw.jobs_of([(k / 30, ms) for k in range(40)])
    return {"cases": {"dream": {"parts": {"dream": part}, "engine": loop, "panel": loop, "broken": "",
                                "load": {"gpu_busy": 0.5, "gpu_w": 9.0, "ane_w": None}, **case}}}


def test_the_table_marks_a_part_that_got_slower_and_nothing_else():
    said = bench_hw.table(_run(12.0), _run(8.0))
    assert "SLOWER  dream: dream work 8.00 → 12.00 ms (+50%)" in said
    assert "engine work" not in said and "panel work" not in said
    assert " 30 " in said and " 50% " in said
    assert "no change past the noise" in bench_hw.table(_run(8.0), _run(8.0))


def test_a_skipped_or_broken_case_is_said_and_compared_with_nothing():
    assert "skipped  dream: no weights" in bench_hw.table(_run(8.0, skipped="no weights"), _run(1.0))
    said = bench_hw.table(_run(8.0, broken="dream: too few jobs"), _run(1.0))
    assert "BROKEN  dream: dream: too few jobs" in said and "SLOWER" not in said
    assert "SLOWER" not in bench_hw.table(_run(8.0), _run(1.0, broken="x"))


def test_a_refused_start_costs_its_own_case_alone():
    class Pair:
        def __init__(self):
            self.engine, self.sent = SimpleNamespace(check=lambda: None), []

        def land(self, _what, verb, *ids, **_args):
            self.sent.append(ids)
            if ids == ("record.on",):
                raise SystemExit("record refused: no encoder")
    p = Pair()
    assert bench_hw._ask(p, CASES["all"], CASES["all"].start) == "record refused: no encoder"
    assert bench_hw._ask(p, CASES["syphon"], CASES["syphon"].start) == ""
    assert p.sent == [("1",), ("record.on",), ("1",)]
