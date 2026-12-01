"""Which modules the library may import."""

import ast
from pathlib import Path

from hyperspace import library, patches, playlist, sharedfile


def _imports(module) -> list[tuple[str, int]]:
    """Each import of `module`'s file as (dotted name, relative level)."""
    out = []
    for n in ast.walk(ast.parse(Path(module.__file__).read_text())):
        if isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if base:
                out.append((base, n.level))
            else:
                out.extend((a.name, n.level) for a in n.names)
        elif isinstance(n, ast.Import):
            out.extend((a.name, 0) for a in n.names)
    return out


def _package(module) -> set[str]:
    """The first segment of each of `module`'s imports of the package itself."""
    out = set()
    for name, level in _imports(module):
        head = name.split(".")
        if level:
            out.add(head[0])
        elif head[0] == "hyperspace":
            out.add(head[1] if len(head) > 1 else "")
    return out


def test_patches_is_a_leaf():
    """patches.py imports graph's names, routing's pure pieces and the
    modifiers' id rule — never the app, the library, a page or the renderer."""
    tree = ast.parse(Path(patches.__file__).read_text())
    banned = {"library", "loadable", "app", "render", "graphview", "undo", "control", "params",
              "midi", "apc40", "devices", "imgui"}
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".")[-1]] + [a.name for a in node.names]
        elif isinstance(node, ast.Import):
            names = [a.name.split(".")[-1] for a in node.names]
        assert not banned & set(names), names
        assert not any(n.startswith("ui") for n in names), names
    called = {n.func.attr for n in ast.walk(tree)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"set_value", "restore", "bind", "replace_owner", "add_modifier",
                         "set_macros", "set_desk", "set_routes", "set_modifiers", "land",
                         "write"}


def test_playlist_imports_only_library():
    assert _package(playlist) == {"library"}


def test_library_never_imports_config_and_sharedfile_imports_nothing_of_the_package():
    assert "config" not in _package(library)
    assert _package(sharedfile) == set()
