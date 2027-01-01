"""The modulators stay leaves: what each module may import."""

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[2] / "hyperspace"

# the leaves each module may import beside its own split files
LEAVES = {
    "modbank": set(),
    "tempo": {"modspec"},
    "linkfollow": set(),
    "rbscreen": set(),
    "rbgrid": set(),
    "rekordboxfollow": {"rbgrid", "rbscreen"},
    "sourcewatch": set(),
    "lfo": {"modbank", "modspec", "writes"},
    "adsr": set(),
    "envelope": {"adsr", "modbank", "modspec", "writes"},
    "sequencer": {"modspec", "writes"},
}


def _family(stem):
    found = [PKG / f"{stem}.py", *PKG.glob(f"{stem}_*.py"), *(PKG / stem).rglob("*.py")]
    return sorted(f for f in found if f.is_file()) or [PKG / f"{stem}.py"]


def _module_of(path):
    parts = path.relative_to(PKG).with_suffix("").parts
    return parts[:-1] if parts[-1] == "__init__" else parts


def _imports(path):
    """(module, names, level) for every import in the file, lazy ones too."""
    out = []
    for n in ast.walk(ast.parse(path.read_text())):
        if isinstance(n, ast.ImportFrom):
            out.append((n.module or "", [a.name for a in n.names], n.level))
        elif isinstance(n, ast.Import):
            out += [(a.name, [], 0) for a in n.names]
    return out


@pytest.mark.parametrize("stem", LEAVES)
def test_each_modulator_module_imports_only_its_allowed_leaves(stem):
    files = _family(stem)
    assert all(f.is_file() for f in files), stem
    allowed = {_module_of(f)[0] for f in files} | LEAVES[stem]
    for path in files:
        base = _module_of(path)
        base = base if path.name == "__init__.py" else base[:-1]
        for mod, names, level in _imports(path):
            if level:
                if level - 1 > len(base):
                    pytest.fail(f"{path.name} climbs out of the package: {'.' * level}{mod}")
                reached = [*base[: len(base) - (level - 1)], *(mod.split(".") if mod else ())]
                if reached:
                    assert reached[0] in allowed, \
                        f"{path.name} imports from the package: {'.' * level}{mod}"
                else:                                   # `from . import x` names x
                    assert set(names) <= allowed, \
                        f"{path.name} imports from the package: {'.' * level} import {names}"
            else:
                assert not mod.startswith("hyperspace"), f"{path.name} imports {mod}"
