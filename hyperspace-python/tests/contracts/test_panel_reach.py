"""The panel moves behind the control API by a count that may only fall: no
panel module reaches further into the engine, or writes undo by hand more
often, than `tools/panel_reach_baseline.json` says."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def reach():
    spec = importlib.util.spec_from_file_location("panel_reach", ROOT / "tools" / "panel_reach.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_panel_module_reaches_further_into_the_engine_than_the_baseline(reach):
    base = json.loads(reach.BASELINE.read_text())
    assert base["schema"] == reach.SCHEMA
    now = reach.ratchet_counts(reach.scan())
    up = reach.risen(base["modules"], now)
    assert not up, ("these panel modules reach further into the engine than the baseline; reach "
                    "it through the control API (`surface`) instead:\n  " + "\n  ".join(up))


def test_a_new_module_counts_from_zero_and_a_lower_count_is_no_failure(reach):
    base = {"ui": {"reaches": 10, "undo": 2}}
    assert reach.risen(base, {"ui": {"reaches": 9, "undo": 2}}) == []
    assert reach.risen(base, {"ui": {"reaches": 11, "undo": 1}}) == ["ui: reaches 10 → 11"]
    assert reach.risen(base, {"ui_new": {"reaches": 1, "undo": 0}}) == ["ui_new: reaches 0 → 1"]


def test_the_baseline_is_never_raised(reach, tmp_path, monkeypatch):
    path = tmp_path / "base.json"
    monkeypatch.setattr(reach, "scan", lambda: {"sites": [
        {"module": "ui", "class": "param", "kind": "read"},
        {"module": "ui", "class": "undo", "kind": "write"},
        {"module": "ui", "class": "static", "kind": "read"}]})
    assert reach.baseline(path) == 0
    assert json.loads(path.read_text())["modules"] == {"ui": {"reaches": 2, "undo": 1}}
    path.write_text(json.dumps({"schema": reach.SCHEMA, "modules": {"ui": {"reaches": 1, "undo": 1}}}))
    assert reach.baseline(path) == 1
    assert reach.check(path) == 1
