"""What routing and its leaves may import: routing and its shared half sit below the panel,
the host and every adapter, and the modulation leaves import (almost) nothing."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest
from walls import family, module_of, reaches, shown

PKG = Path(__file__).resolve().parents[2] / "hyperspace"

ABOVE = ("ui", "app", "hands", "midi", "bridge", "learn", "dream", "hotreload", "library")
SOURCES_ABOVE = (*ABOVE, "routing", "params", "loadable", "undo", "deck", "devices")
FILES = family("routing")
SOURCES = family("routing_sources")
LAZY = {"routing": set(), "routing_sources": {"glfw", "gamepad"}}


def _members(family_name: str) -> list:
    return SOURCES if family_name == "routing_sources" else [f for f in FILES if f not in SOURCES]


def _family(path) -> str:
    return "routing_sources" if path in SOURCES else "routing"


def _own(path, head: str) -> bool:
    return head in {module_of(f)[0] for f in _members(_family(path))}


def _crosses(path, head: str) -> bool:
    wall = SOURCES_ABOVE if path in SOURCES else ABOVE
    return not _own(path, head) and head.split("_")[0] in wall


@pytest.mark.parametrize("name", sorted(LAZY))
def test_routing_imports_nothing_above_it_and_pulls_in_no_adapter(name):
    got = set()
    for path in _members(name):
        for r in reaches(path):
            if r.lazy:
                head = r.mod if r.ours is None else (r.ours[0] if r.ours else "")
                if not _own(path, head):
                    got.add(head)
                continue
            if r.ours is None:
                continue
            head = r.ours[0] if r.ours else ""
            assert not _crosses(path, head), f"{shown(path)} imports {r.mod}"
    assert got == LAZY[name], got

    for path in _members(name):
        mod = ".".join(module_of(path))
        code = (f"import sys, hyperspace.{mod}; "
                "print(' '.join(sorted(m for m in sys.modules if m.startswith('hyperspace.'))))")
        loaded = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                check=True, cwd=PKG.parent).stdout.split()
        bad = [m for m in loaded if _crosses(path, m.split(".")[1])]
        assert not bad, bad
        assert f"hyperspace.{mod}" in loaded
        if mod == "routing":
            assert "hyperspace.params" in loaded and "hyperspace.routing_sources" in loaded


# the calls that write a param (a Param's writers and the registry's commit); `step` is left
# out: a Follower's `step` (motion.py) is arithmetic, not a write
WRITES = {"modulate", "set", "set_norm", "nudge", "fire", "toggle", "apply", "restore",
          "begin_frame", "snapshot"}


@pytest.mark.parametrize("path", family("routing_sources"), ids=shown)
def test_the_shared_sources_write_no_param(path):
    tree = ast.parse(path.read_text())
    found = [(n.lineno, n.func.attr) for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr in WRITES]
    assert not found, found
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"Registry", "Param", "reg"}, names & {"Registry", "Param", "reg"}


class _Calls(ast.NodeVisitor):
    """Every `<receiver>.modulate(...)` call in a module, module level
    included, with the innermost enclosing def (or None)."""

    def __init__(self):
        self.stack: list[str] = []
        self.found: list[tuple[int, str | None, str]] = []

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "modulate":
            recv = ast.unparse(f.value)
            self.found.append((node.lineno, self.stack[-1] if self.stack else None, recv))
        self.generic_visit(node)


@pytest.mark.slow
def test_only_router_modulate_calls_param_modulate():
    """`Param.modulate` has exactly one caller in the package, `Router.modulate`
    in routing.py. Calls on a *router* (the pass itself) are the only ones excluded."""
    calls = {}
    for path in sorted(PKG.rglob("*.py")):
        v = _Calls()
        v.visit(ast.parse(path.read_text()))
        for line, fn, recv in v.found:
            if recv.split(".")[-1] == "router":
                continue                      # the pass, not a Param write
            calls.setdefault(path.relative_to(PKG).as_posix(), []).append((line, fn, recv))
    assert list(calls) == ["routing.py"], calls
    assert calls["routing.py"] == [(calls["routing.py"][0][0], "modulate", "p")], calls


@pytest.mark.parametrize("stem,allowed", [
    ("modgraph", set()), ("motion", set()), ("players", {"duty", "machinestore"}), ("duty", set()), ("pointer", set()),
    ("modifiers", {"motion", "tapers", "routespec"}), ("routespec", set()), ("learnspec", set()),
    ("undospec", set()), ("flight", set()), ("shapestore", {"geometry", "fractal"}),
])
def test_each_leaf_imports_only_its_allowed_neighbours(stem, allowed):
    got = set()
    for r in reaches(PKG / f"{stem}.py"):
        if r.ours is not None:
            got.add(r.ours[0] if r.ours else "")
    assert got == allowed, got
