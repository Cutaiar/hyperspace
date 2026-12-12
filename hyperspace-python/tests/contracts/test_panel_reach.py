"""The panel moves behind the control API by a count that may only fall: no
panel module reaches further into the engine, or pushes undo by hand more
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


@pytest.mark.slow
def test_no_panel_module_reaches_further_into_the_engine_than_the_baseline(reach):
    base = json.loads(reach.BASELINE.read_text())
    assert base["schema"] == reach.RATCHET_SCHEMA
    now = reach.ratchet_counts(reach.scan())
    up = reach.risen(base["modules"], now)
    assert not up, ("these panel modules reach further into the engine than the baseline; reach "
                    "it through the control API (`surface`) instead:\n  " + "\n  ".join(up))


def test_a_new_module_counts_from_zero_and_a_lower_count_is_no_failure(reach):
    base = {"ui": {"reaches": 10, "undo": 2}}
    assert reach.risen(base, {"ui": {"reaches": 9, "undo": 2}}) == []
    assert reach.risen(base, {"ui": {"reaches": 11, "undo": 1}}) == ["ui: reaches 10 → 11"]
    assert reach.risen(base, {"ui_new": {"reaches": 1, "undo": 0}}) == ["ui_new: reaches 0 → 1"]


def _pkg(tmp_path, files: dict[str, str]) -> Path:
    pkg = tmp_path / "hyperspace"
    for name, text in {"__init__.py": "", "params.py": "X = 1\ndef get(pid):\n    return pid\n",
                       "undo.py": "def push(label):\n    pass\n",
                       "surface.py": "def land(batch):\n    pass\n", **files}.items():
        (pkg / name).parent.mkdir(parents=True, exist_ok=True)
        (pkg / name).write_text(text)
    return pkg


def test_a_call_into_the_control_api_is_no_reach_and_an_engine_call_is(reach, tmp_path):
    pkg = _pkg(tmp_path, {"ui_a.py": (
        "from . import params, surface, undo\n"
        "def draw(pid):\n"
        "    surface.land(pid)\n"
        "    params.get(pid)\n"
        "    undo.push('x')\n"
        "    return params.X\n")})
    counts = reach.ratchet_counts(reach.scan(pkg))
    assert counts == {"ui_a": {"reaches": 2, "undo": 1}}


def test_a_call_into_a_panel_helper_is_counted_once_inside_the_helper(reach, tmp_path):
    helper = "from . import undo\ndef act(label):\n    undo.push(label)\n"
    calls = "from .ui_h import act\ndef a():\n    act('a')\ndef b():\n    act('b')\n"
    counts = reach.ratchet_counts(reach.scan(_pkg(tmp_path, {"ui_h.py": helper, "ui_c.py": calls})))
    assert counts == {"ui_h": {"reaches": 1, "undo": 1}}


_LEAF = ("TABLE = {}\n"
         "def pick(*x):\n    return x[-1]\n"
         "class Map:\n    gyro = 1\n    def pick(self, v):\n        return v\n")


def _leaf_scan(reach, tmp_path, body: str) -> dict:
    pkg = _pkg(tmp_path, {"pads/__init__.py": "", "pads/models.py": _LEAF,
                          "ui_a.py": "from .pads import models\nfrom . import params\n" + body})
    return reach.scan(pkg)


def test_a_call_into_a_pure_leaf_is_no_reach_but_an_assignment_to_what_it_gave_is(reach, tmp_path):
    counts = reach.ratchet_counts(_leaf_scan(reach, tmp_path, (
        "def draw(v):\n"
        "    models.pick(v)\n"
        "    m = models.Map()\n"
        "    m.pick(m.gyro)\n"
        "    m.gyro = v\n")))
    assert counts == {"ui_a": {"reaches": 1, "undo": 0}}


@pytest.mark.parametrize("body", [
    "def b(v):\n    p = models.pick(models.TABLE, params.get('x'))\n    p.set_value(v)\n",
    "def c(v):\n    models.TABLE.clear()\n",
    "def d(v, p: 'models.Map | params.Param'):\n    p.set_value(v)\n",
], ids=["an engine object passed through a leaf", "a leaf's table changed in place",
        "a parameter annotated with a leaf's type and an engine's"])
def test_a_leaf_never_hides_a_write(reach, tmp_path, body):
    last = body.rstrip().rsplit("\n", 1)[-1].strip().split("(")[0] + "()"
    site = next(x for x in _leaf_scan(reach, tmp_path, body)["sites"] if x["chain"] == last)
    assert site["kind"] == "write" and site["class"] != "static", site


def test_every_leaf_the_panel_may_call_imports_only_the_standard_library_and_other_leaves(reach):
    import ast
    import sys
    for mod in reach.LEAVES:
        path = reach.PKG / (mod.replace(".", "/") + ".py")
        here = mod.split(".")[:-1]
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level:
                base = here[: len(here) - (node.level - 1)]
                got = [".".join([*base, *(node.module.split(".") if node.module else []), *(
                    [] if node.module else [a.name])]) for a in node.names]
                assert all(g in reach.LEAVES for g in got), (mod, got)
            elif isinstance(node, ast.ImportFrom | ast.Import):
                names = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                assert all((n or "").split(".")[0] in sys.stdlib_module_names
                           or n == "__future__" for n in names), (mod, names)


def _write(reach, path, modules, schema=None):
    path.write_text(json.dumps({"schema": schema or reach.RATCHET_SCHEMA, "modules": modules}))


def _scanning(monkeypatch, reach, sites):
    monkeypatch.setattr(reach, "scan", lambda: {"sites": [
        {"module": m, "class": c, "kind": k, "how": "import:x"} for m, c, k in sites]})


def test_the_baseline_is_never_raised(reach, tmp_path, monkeypatch):
    path = tmp_path / "base.json"
    _scanning(monkeypatch, reach, [("ui", "param", "read"), ("ui", "undo", "write"),
                                   ("ui", "static", "read")])
    assert reach.baseline(path) == 0
    assert json.loads(path.read_text())["modules"] == {"ui": {"reaches": 2, "undo": 1}}
    _write(reach, path, {"ui": {"reaches": 1, "undo": 1}})
    assert reach.baseline(path) == 1
    assert reach.check(path) == 1


def test_a_count_that_only_changed_modules_is_recorded_by_baseline(reach, tmp_path, monkeypatch):
    path = tmp_path / "base.json"
    _write(reach, path, {"ui": {"reaches": 2, "undo": 0}})
    _scanning(monkeypatch, reach, [("ui", "param", "read"), ("ui_split", "param", "read")])
    assert reach.check(path) == 1
    assert reach.baseline(path) == 0
    assert json.loads(path.read_text())["modules"] == {"ui": {"reaches": 1, "undo": 0},
                                                      "ui_split": {"reaches": 1, "undo": 0}}
    assert reach.check(path) == 0


def test_a_baseline_measured_another_way_is_measured_again(reach, tmp_path, monkeypatch):
    path = tmp_path / "base.json"
    _write(reach, path, {"ui": {"reaches": 1}}, schema="hyperspace.panel-reach-ratchet/0")
    _scanning(monkeypatch, reach, [("ui", "param", "read"), ("ui", "param", "read")])
    assert reach.check(path) == 1
    assert reach.baseline(path) == 0
    assert reach.check(path) == 0
