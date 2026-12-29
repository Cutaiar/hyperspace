"""What the panel and the edit layer may import and call: neither modulates, only the ui modules import
ui, the leaf modules import nothing of the package, the kit's workbench is the app's
to never import, and the panel reaches the engine only through the control API, but for the
named exceptions."""

import ast
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "hyperspace"


def _modules() -> dict[str, Path]:
    return {p.relative_to(PKG).with_suffix("").as_posix().replace("/", "."): p
            for p in sorted(PKG.rglob("*.py")) if "__pycache__" not in p.parts}


def _imports(name: str, path: Path) -> set[str]:
    """Every module `name` imports, absolute, `hyperspace.` stripped, nested imports included."""
    pkg = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name.removeprefix("hyperspace.") for a in node.names
                      if a.name == "hyperspace" or a.name.startswith("hyperspace.")}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg[:len(pkg) - node.level + 1]
                mod = ".".join([*base, *([node.module] if node.module else [])])
            elif node.module == "hyperspace" or (node.module or "").startswith("hyperspace."):
                mod = (node.module or "").removeprefix("hyperspace").lstrip(".")
            else:
                continue
            if mod:
                found.add(mod)
            found |= {f"{mod}.{a.name}".lstrip(".") for a in node.names}
    return found


def _is_ui(module: str) -> bool:
    return module == "ui" or module.startswith("ui_")


PANEL_LIBRARIES = ("dkit", "imgui_gl", "fonts", "pinch")


def test_the_edit_layer_imports_no_imgui_and_no_panel_library():
    """`graphview` is the engine's edit layer: a client with no window calls it."""
    tree = ast.parse((PKG / "graphview.py").read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any("imgui" in m for m in names)
    ours = _imports("graphview", PKG / "graphview.py")
    bad = {m for m in ours if m.split(".")[0] in PANEL_LIBRARIES or _is_ui(m.split(".")[0])}
    assert not bad, f"graphview imports {sorted(bad)}"


def test_the_panel_never_modulates_and_only_ui_modules_import_ui():
    mods = _modules()
    writers_of_bases = [n for n in mods if _is_ui(n) or n in ("hands.panel", "control", "graphview")]
    assert len(writers_of_bases) > 20

    # nothing in the panel or the edit layer calls Param.modulate or writes an offset
    for name in writers_of_bases:
        for node in ast.walk(ast.parse(mods[name].read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr != "modulate", f"{name}:{node.lineno} calls modulate"
            targets = (node.targets if isinstance(node, ast.Assign)
                       else [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign))
                       else [])
            for t in targets:
                assert not (isinstance(t, ast.Attribute) and t.attr == "_mod"), \
                    f"{name}:{node.lineno} writes an offset"

    # only the panel's process (panelmain), hands/panel.py and the ui* modules import ui*:
    # the engine imports no panel module, `app` among its modules
    allowed = {"panelmain", "hands.panel"}
    for name, path in mods.items():
        if _is_ui(name) or name in allowed or name.startswith("dkit.dev"):
            continue
        bad = {m for m in _imports(name, path) if _is_ui(m.split(".")[0])}
        assert not bad, f"{name} imports {sorted(bad)}"

    # ui_diagram, ui_dial and groupwords are leaves: they import nothing of the package
    for leaf in ("ui_diagram", "ui_dial", "groupwords"):
        assert not _imports(leaf, mods[leaf]), leaf

    # dkit's workbench is never imported by the app
    for name, path in mods.items():
        if name == "dkit.dev" or name.startswith("dkit.dev."):
            continue
        bad = {m for m in _imports(name, path) if m == "dkit.dev" or m.startswith("dkit.dev.")}
        assert not bad, f"{name} imports {sorted(bad)}"


def test_the_engine_loads_no_panel_module_and_no_imgui():
    """What `app` imports, transitively, holds no panel module, no panel library and no
    imgui: the engine draws no panel."""
    code = ("import sys, hyperspace.app; "
            "print([m for m in sys.modules if m.startswith(('hyperspace.ui', 'hyperspace.dkit', "
            "'hyperspace.imgui_gl', 'hyperspace.hands.panel', 'imgui_bundle'))])")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True,
                         text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


def _reach():
    spec = importlib.util.spec_from_file_location("panel_reach", ROOT / "tools" / "panel_reach.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_panel_module_imports_an_engine_module_but_surface_its_libraries_and_the_pure_leaves():
    """The panel imports `surface`, its own libraries (`LIBS`), the leaves both
    sides share (`SHARED`) and the pure leaves (`PURE`) of the engine, nothing
    else, nested imports included."""
    reach = _reach()
    assert len(reach.panel_files()) > 20
    got = [f"{r['module']}:{r['line']} imports {r['imports']}" for r in reach.engine_imports()]
    assert got == [], "\n".join(got)


@pytest.mark.slow
def test_the_panels_reaches_into_the_engine_are_exactly_the_named_exceptions():
    """Every site where a panel module reaches into the engine is one
    `EXCEPTIONS` names, as many as it names; no panel module writes undo."""
    reach = _reach()
    breaches = reach.wall()
    assert breaches == [], "\n".join(breaches)


def test_each_named_exception_is_a_debt_entry_marked_at_its_site():
    """An exception is a shortcut: `docs/DEBT.md` has its entry, and the
    function it names carries the entry's `DEBT: <slug>` marker."""
    reach = _reach()
    debt = (ROOT / "docs" / "DEBT.md").read_text()
    for (mod, fn), (slug, n) in reach.EXCEPTIONS.items():
        assert n > 0, (mod, fn)
        assert f"### {slug}\n" in debt, slug
        tree = ast.parse((PKG / (mod.replace(".", "/") + ".py")).read_text())
        src = (PKG / (mod.replace(".", "/") + ".py")).read_text().splitlines()
        path = fn.split(".")
        body = tree.body
        node = None
        for part in path:
            node = next(x for x in body if isinstance(x, (ast.FunctionDef, ast.ClassDef)) and x.name == part)
            body = node.body
        text = "\n".join(src[node.lineno - 1:node.end_lineno])
        assert re.search(rf"DEBT: {re.escape(slug)}\b", text), f"{mod}.{fn} lacks DEBT: {slug}"
