"""How `tools/panel_reach.py` finds the panel's reaches into the engine, which
the import wall (`tests/panel/test_import_walls.py`) holds to its named
exceptions: what is a site, what is static, and what breaks the wall."""

from __future__ import annotations

import ast
import importlib.util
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
    counts = reach.counts(reach.scan(pkg))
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
    counts = reach.counts(reach.scan(pkg))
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
    counts = reach.counts(reach.scan(pkg))
    assert counts["ui_a"] == {"reaches": 1, "undo": 0}
    assert counts["ui_b"] == {"reaches": 1, "undo": 0}
    assert counts["ui_c"] == {"reaches": 2, "undo": 0}
    assert counts["ui_d"] == {"reaches": 4, "undo": 0}


def test_every_pure_leaf_imports_only_the_standard_library_numpy_and_other_pure_leaves(reach):
    import sys
    for mod in (*reach.PURE, *reach.SHARED):
        here = mod.split(".")[:-1]
        may = (*reach.PURE, *reach.SHARED) if mod in reach.SHARED else reach.PURE
        tree = ast.parse((reach.PKG / (mod.replace(".", "/") + ".py")).read_text())
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.level:
                base = here[: len(here) - (n.level - 1)]
                got = [".".join([*base, *(n.module.split(".") if n.module else [a.name])])
                       for a in n.names]
                assert all(g in may for g in got), f"{mod} is classed pure but imports {got}"
            elif isinstance(n, ast.ImportFrom | ast.Import):
                names = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names]
                assert all(x == "__future__" or x.split(".")[0] in sys.stdlib_module_names
                           or x.split(".")[0] in reach.PURE_LIBS
                           for x in names), f"{mod} is classed pure but imports {names}"


@pytest.mark.parametrize("calls", [
    "from .ui_h import act\ndef a():\n    act('a')\ndef b():\n    act('b')\n",
    "from . import ui_h\ndef a():\n    ui_h.act('a')\ndef b():\n    ui_h.act('b')\n",
])
def test_a_call_into_a_panel_helper_is_counted_once_inside_the_helper(reach, tmp_path, calls):
    helper = "from . import undo\ndef act(label):\n    undo.push(label)\n"
    res = reach.scan(_pkg(tmp_path, {"ui_h.py": helper, "ui_c.py": calls}))
    assert reach.counts(res) == {"ui_h": {"reaches": 1, "undo": 1}}
    assert [s["module"] for s in reach.undo_writes(res)] == ["ui_h"]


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


def test_a_parameter_named_like_a_handle_but_annotated_plain_is_no_engine_object(reach, tmp_path):
    pkg = _pkg(tmp_path, {"ui_a.py": (
        "def own(table: list[list[int]], seq: dict[str, list[float]]):\n"
        "    row = table[0]\n"
        "    return row[0], seq.get('a')\n"
        "def bare(table: dict, seq):\n"
        "    return table.get('a'), seq.pages\n")})
    sites = [s for s in reach.scan(pkg)["sites"] if s["module"] == "ui_a" and s["class"] != "static"]
    assert {s["function"] for s in sites} == {"bare"}
    assert {s["chain"] for s in sites} == {"table.get()", "seq.pages"}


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


def test_the_wall_holds_a_reach_to_its_named_exception_and_says_every_other(reach, tmp_path, monkeypatch):
    allowed = ("from . import params\n"
               "def _named(pid):\n    return params.get(pid)\n")
    monkeypatch.setattr(reach, "EXCEPTIONS", {("ui_a", "_named"): ("a-slug", 1)})
    assert reach.wall(pkg=_pkg(tmp_path / "held", {"ui_a.py": allowed})) == [
        "ui_a:1 imports params"]
    monkeypatch.setattr(reach, "engine_imports", lambda pkg: [])
    assert reach.wall(pkg=_pkg(tmp_path / "held2", {"ui_a.py": allowed})) == []
    # a second site in the named function, a site anywhere else, an undo write
    more = ("from . import params\n"
            "def _named(pid):\n    return params.get(params.get(pid))\n"
            "def other(pid):\n    return params.get(pid)\n"
            "def by_hand():\n    from . import undo\n    undo.push('x')\n")
    said = reach.wall(pkg=_pkg(tmp_path / "more", {"ui_a.py": more}))
    assert any("writes undo" in w for w in said)
    assert any(w.startswith("ui_a._named reaches the engine at 2 sites, 1 allowed (DEBT a-slug)") for w in said)
    assert any(w.startswith("ui_a.other reaches the engine at 1 site, none allowed") for w in said)
    # an exception resolved is deleted from the list
    gone = reach.wall(pkg=_pkg(tmp_path / "gone", {"ui_a.py": "def _named(pid):\n    return pid\n"}))
    assert gone == [("ui_a._named reaches the engine at 0 of the 1 sites EXCEPTIONS allows (DEBT a-slug): "
                     "lower it, or delete it once none is left")]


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
