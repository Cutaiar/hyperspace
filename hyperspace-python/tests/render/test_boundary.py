"""The render stack reads parameters and imports no writer."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from hyperspace import handmesh as HM


def test_handmesh_is_a_leaf():
    """numpy only: no GL, no package import."""
    tree = ast.parse(Path(HM.__file__).read_text())
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            assert n.level == 0, "imports from the package"
            assert n.module in ("__future__", "dataclasses", "pathlib"), n.module
        elif isinstance(n, ast.Import):
            assert {a.name for a in n.names} <= {"json", "struct", "numpy"}


@pytest.mark.slow
def test_outputs_imports_nothing_from_app_ui_or_params():
    """ARCHITECTURE §3: the render stack only reads. outputs.py imports
    moderngl, glsl and the leaves surfaces and nodespec at most — no app, ui, params,
    routing or library."""
    pytest.importorskip("moderngl")
    from hyperspace import outputs as O

    tree = ast.parse(Path(O.__file__).read_text())
    banned = {"app", "ui", "params", "routing", "library", "loadable", "undo", "control",
              "overlay", "config"}
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".")[-1]] + [a.name for a in node.names]
        elif isinstance(node, ast.Import):
            names = [a.name.split(".")[-1] for a in node.names]
        assert not banned & set(names), names
        if isinstance(node, ast.ImportFrom) and node.level:
            assert node.module in (None, "glsl", "surfaces", "nodespec"), node.module


@pytest.mark.slow
def test_the_core_never_imports_the_dream_worker():
    """dream.py depends on the core, never the reverse — and with [dream] off
    torch is never touched."""
    import importlib

    sys.modules.pop("hyperspace.dream", None)
    for m in ("hyperspace.params", "hyperspace.control", "hyperspace.analyzer",
              "hyperspace.routing", "hyperspace.render",
              "hyperspace.config", "hyperspace.hotreload", "hyperspace.dreamhook",
              "hyperspace.fx"):
        importlib.import_module(m)
    assert "hyperspace.dream" not in sys.modules
    # no module under hyperspace/ imports torch at the top except dream.py and
    # stylenet.py and transfernet.py, which their workers' own processes alone import
    # (segment.py's torch backend imports it inside its own
    # functions, in the worker's first job — never at its module's top)
    root = Path(HM.__file__).parent
    for f in root.glob("*.py"):
        if f.name in ("dream.py", "stylenet.py", "transfernet.py"):
            continue
        if f.name == "segment.py":
            top = [a.name for n in ast.parse(f.read_text()).body
                   if isinstance(n, ast.Import | ast.ImportFrom)
                   for a in n.names] + [n.module or "" for n in ast.parse(f.read_text()).body
                                        if isinstance(n, ast.ImportFrom)]
            assert not [m for m in top if m.split(".")[0] in ("torch", "torchvision",
                                                               "Vision", "Quartz")], top
            continue
        assert "import torch" not in f.read_text(), f.name

    from hyperspace import app

    sys.modules.pop("hyperspace.dream", None)
    assert app._open_dream({"dream": {"enabled": False}}) == (None, "")
    assert app._open_dream({}) == (None, "")
    assert "hyperspace.dream" not in sys.modules


def test_the_render_stack_imports_no_registry():
    """ARCHITECTURE §3: the render stack only reads. render.py and fx.py
    import nothing from params, routing or library — the face target reads
    `values[name]["target"]` and the ViewState like every other
    value — and neither names the registry's write calls."""
    pytest.importorskip("moderngl")
    import hyperspace.fx as F
    import hyperspace.render as R

    banned = {"params", "routing", "library", "loadable", "undo", "control"}
    for mod in (R, F):
        tree = ast.parse(Path(mod.__file__).read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [(node.module or "").split(".")[-1]] + [a.name for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name.split(".")[-1] for a in node.names]
            assert not banned & set(names), (mod.__name__, names)
    # the renderer's half never touches a Param: no set, set_value, modulate or apply
    src = ast.parse(Path(R.__file__).read_text())
    called = {n.func.attr for n in ast.walk(src)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"set_value", "modulate", "apply", "snapshot"}
