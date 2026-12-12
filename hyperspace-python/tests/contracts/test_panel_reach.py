"""The panel moves behind the control API by a count that may only fall: no
panel module reaches further into the engine, or pushes undo by hand more
often, than `tools/panel_reach_baseline.json` says."""

from __future__ import annotations

import ast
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


def test_a_panel_class_s_own_attribute_named_like_a_handle_is_no_reach(reach, tmp_path):
    pkg = _pkg(tmp_path, {"ui_a.py": (
        "class Client:\n"
        "    def __init__(self, api):\n"
        "        got = api.events(-1)\n"
        "        self.seq, self.run = got['seq'], got['run']\n"
        "    def frame(self):\n"
        "        return self.seq + 1\n"),
                          "ui_b.py": (
        "class Strip:\n"
        "    def __init__(self, reg):\n"
        "        self.reg = reg\n"
        "    def draw(self, pid):\n"
        "        return self.reg.get(pid)\n"),
                          "ui_c.py": (
        "class Strip:\n"
        "    def draw(self, pid):\n"
        "        return self.reg.get(pid)\n")})
    counts = reach.ratchet_counts(reach.scan(pkg))
    assert counts.get("ui_a", {"reaches": 0})["reaches"] == 0
    assert counts["ui_b"] == {"reaches": 1, "undo": 0}
    assert counts["ui_c"] == {"reaches": 1, "undo": 0}


def test_a_pure_leaf_is_static_to_the_panel_and_what_it_returns_is_the_panels(reach, tmp_path):
    pkg = _pkg(tmp_path, {"motion.py": "class Motion:\n    mode = 'off'\n"
                                       "def follow(m):\n    return m\n",
                          "ui_a.py": (
        "from . import motion, params\n"
        "from .motion import Motion\n"
        "def draw(m: Motion, pid):\n"
        "    f = motion.follow(m)\n"
        "    for n in motion.follow([m]):\n"
        "        n.mode\n"
        "    return m.mode, f.mode, params.get(pid)\n"),
                          "ui_b.py": "from . import motion\ndef draw():\n    motion.X = 1\n",
                          "ui_c.py": (
        "from . import motion\n"
        "def draw():\n"
        "    motion.SPRINGS.update({})\n"
        "    motion.follow.cache_clear()\n"),
                          "ui_d.py": (
        "from . import motion, params\n"
        "def draw(pid, c):\n"
        "    p = motion.OFF if c else params.get(pid)\n"
        "    p.set(1)\n"
        "    for q in motion.follow(params.get(pid)):\n"
        "        q.set(1)\n")})
    counts = reach.ratchet_counts(reach.scan(pkg))
    assert counts["ui_a"] == {"reaches": 1, "undo": 0}
    assert counts["ui_b"] == {"reaches": 1, "undo": 0}
    assert counts["ui_c"] == {"reaches": 2, "undo": 0}
    assert counts["ui_d"] == {"reaches": 4, "undo": 0}


def test_every_pure_leaf_imports_only_the_standard_library_numpy_and_other_pure_leaves(reach):
    import sys
    for mod in reach.PURE:
        here = mod.split(".")[:-1]
        tree = ast.parse((reach.PKG / (mod.replace(".", "/") + ".py")).read_text())
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.level:
                base = here[: len(here) - (n.level - 1)]
                got = [".".join([*base, *(n.module.split(".") if n.module else [a.name])])
                       for a in n.names]
                assert all(g in reach.PURE for g in got), f"{mod} is classed pure but imports {got}"
            elif isinstance(n, ast.ImportFrom | ast.Import):
                names = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names]
                assert all(x == "__future__" or x.split(".")[0] in sys.stdlib_module_names
                           or x.split(".")[0] in reach.PURE_LIBS
                           for x in names), f"{mod} is classed pure but imports {names}"


def test_a_call_into_a_panel_helper_is_counted_once_inside_the_helper(reach, tmp_path):
    helper = "from . import undo\ndef act(label):\n    undo.push(label)\n"
    calls = "from .ui_h import act\ndef a():\n    act('a')\ndef b():\n    act('b')\n"
    counts = reach.ratchet_counts(reach.scan(_pkg(tmp_path, {"ui_h.py": helper, "ui_c.py": calls})))
    assert counts == {"ui_h": {"reaches": 1, "undo": 1}}


def test_a_local_from_a_helper_that_returns_plain_values_is_no_engine_object(reach, tmp_path):
    pkg = _pkg(tmp_path, {"ui_a.py": (
        "from . import params\n"
        "def _shown(reg: params.Registry, n) -> list[int]:\n"
        "    return [n]\n"
        "def _found(reg: params.Registry, n) -> params.Param:\n"
        "    return reg\n"
        "def _held(reg: params.Registry) -> dict:\n"
        "    return {'p': reg}\n"
        "def _any(reg: params.Registry) -> 'Any':\n"
        "    return reg\n"
        "def _keyed(reg: params.Registry) -> dict[str, list[int] | None]:\n"
        "    return {}\n"
        "def draw(reg: params.Registry):\n"
        "    shown = _shown(reg, 1)\n"
        "    p = _found(reg, 1)\n"
        "    h = _held(reg)\n"
        "    a = _any(reg)\n"
        "    k = _keyed(reg)\n"
        "    return 1 in shown, p.value, h['p'].value, a.value, k['x']\n")})
    sites = [s for s in reach.scan(pkg)["sites"] if s["module"] == "ui_a" and s["class"] != "static"]
    assert sorted(s["chain"] for s in sites if s["function"] == "draw") == sorted(
        ["p.value", "h.value", "a.value"])


_LEAF = ("TABLE = {}\n"
         "def pick(*x):\n    return x[-1]\n"
         "class Map:\n    gyro = 1\n    def pick(self, v):\n        return v\n")


def _leaf_scan(reach, tmp_path, body: str) -> dict:
    pkg = _pkg(tmp_path, {"pads/__init__.py": "", "pads/models.py": _LEAF,
                          "ui_a.py": "from .pads import models\nfrom . import params\n" + body})
    return reach.scan(pkg)


@pytest.mark.parametrize("body", [
    "def b(v):\n    p = models.pick(models.TABLE, params.get('x'))\n    p.set_value(v)\n",
    "def c(v):\n    models.TABLE.clear()\n",
    "def d(v, p: 'models.Map | params.Param'):\n    p.set_value(v)\n",
], ids=["an engine object passed through a leaf", "a leaf's table changed in place",
        "a parameter annotated with a leaf's type and an engine's"])
def test_a_pure_leaf_in_a_subpackage_never_hides_a_write(reach, tmp_path, body):
    last = body.rstrip().rsplit("\n", 1)[-1].strip().split("(")[0] + "()"
    site = next(x for x in _leaf_scan(reach, tmp_path, body)["sites"] if x["chain"] == last)
    assert site["kind"] == "write" and site["class"] != "static", site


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


def test_engine_imports_lists_each_engine_module_a_panel_module_imports_but_no_allowed_one(reach, tmp_path):
    pkg = _pkg(tmp_path, {"motion.py": "OFF = 0\n", "pads/__init__.py": "", "pads/models.py": "X = 1\n",
                          "media/__init__.py": "", "media/live.py": "HOLD_S = 1.0\n",
                          "ui_b.py": "", "ui_a.py": (
        "from . import motion, params, surface, ui_b\n"
        "from .pads import models\n"
        "from .params import X, get\n"
        "from .media.live import HOLD_S\n"
        "import hyperspace.undo\n"
        "def later():\n"
        "    from .undo import push\n")})
    got = [(r["imports"], r["names"]) for r in reach.engine_imports(pkg)]
    assert got == [("params", []), ("params", ["X", "get"]), ("media.live", ["HOLD_S"]),
                   ("undo", []), ("undo", ["push"])]
