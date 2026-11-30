"""Which tier a test is in, and how the fast tier is split over CI's shards.

tools/ci_shard.py splits the test files by CI time; .github/workflows/sweeps.yml runs
the slow tier without the live tests. These hold the pieces to each other, so none
can drift from the rest without a failing test.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import conftest
import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT.parent / ".github" / "workflows"


def _tool():
    spec = importlib.util.spec_from_file_location("ci_shard", ROOT / "tools" / "ci_shard.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ci_shard"] = mod
    spec.loader.exec_module(mod)
    return mod


tool = _tool()


class _Item:
    def __init__(self, nodeid):
        self.nodeid = nodeid


def test_the_default_run_is_the_fast_tier():
    assert conftest._FAST == "not slow and not live"
    assert f"-m '{conftest._FAST}'" in (ROOT / "pyproject.toml").read_text()


def test_sweeps_yml_runs_the_slow_tier_but_not_the_live_tests():
    text = (WORKFLOWS / "sweeps.yml").read_text()
    runs = re.findall(r"uv run pytest .*", text)
    assert len(runs) == 1 and '-m "slow and not live"' in runs[0], runs


@pytest.mark.parametrize("count", [1, 2, 3, 4, 6])
def test_every_test_file_lands_in_exactly_one_shard(count):
    files = tool.test_files()
    split = [tool.shard(i, count) for i in range(count)]
    flat = [f for s in split for f in s]
    assert sorted(flat) == files and len(flat) == len(set(flat))
    assert all(split), "an empty shard would be a runner with nothing to run"


def test_the_same_files_and_timings_give_the_same_shards():
    files, costs = tool.test_files(), tool.read_durations().get("files", {})
    assert tool.shards(files, costs, 4) == tool.shards(list(reversed(files)), dict(costs), 4)


def test_a_file_the_timings_dont_name_counts_as_their_median():
    costs = {"a.py": 1.0, "b.py": 3.0, "c.py": 9.0}
    split = tool.shards(["a.py", "b.py", "c.py", "new.py"], costs, 2)
    assert [set(s) for s in split] == [{"c.py"}, {"a.py", "b.py", "new.py"}]


def test_a_shard_index_or_count_out_of_range_is_refused():
    with pytest.raises(ValueError):
        tool.shard(4, 4)
    with pytest.raises(ValueError):
        tool.shard(0, 0)


def test_durations_turns_junit_into_file_seconds_and_slow_node_ids(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.contracts.test_tiers_and_shards" name="test_x[a]" time="2.5"/>'
        '<testcase classname="tests.contracts.test_tiers_and_shards" name="test_y" time="0.25"/>'
        '<testcase classname="tests.contracts.test_tiers_and_shards._Item" name="test_z" time="1.0"/>'
        '</testsuite></testsuites>')
    out = tool.durations([report])
    assert out["files"] == {"tests/contracts/test_tiers_and_shards.py": 3.8}
    assert out["tests"] == {"tests/contracts/test_tiers_and_shards.py::test_x[a]": 2.5,
                            "tests/contracts/test_tiers_and_shards.py::_Item::test_z": 1.0}


def test_the_slow_tests_are_handed_out_first(monkeypatch):
    timings = {"tests": {"tests/test_b.py::test_slow": 9.0, "tests/test_c.py::test_slower": 20.0}}
    monkeypatch.setattr(conftest, "_ci_durations", lambda: timings)
    items = [_Item(n) for n in ("tests/test_a.py::test_one", "tests/test_b.py::test_slow",
                                "tests/test_a.py::test_two", "tests/test_c.py::test_slower")]
    conftest.pytest_collection_modifyitems(None, items)
    assert [i.nodeid for i in items] == ["tests/test_c.py::test_slower", "tests/test_b.py::test_slow",
                                         "tests/test_a.py::test_one", "tests/test_a.py::test_two"]
