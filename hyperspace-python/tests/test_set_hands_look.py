"""Plan 85 (row 1051): tools/set_hands_look.py — every loadable patch's ghost
hands set to the show look (`ghost.SHOW_LOOK`), an unwired hands layer given
the standard wires, the library walked every folder down, a dry run by
default and a backup before ``--apply`` writes.

Every test runs on a tmp library; the machine home (`HYPERSPACE_HOME`, the
backup's place) is the conftest's tmp one."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _tool():
    if "set_hands_look" in sys.modules:
        return sys.modules["set_hands_look"]
    spec = importlib.util.spec_from_file_location("set_hands_look",
                                                  ROOT / "tools" / "set_hands_look.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["set_hands_look"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_an_older_whole_patch_is_named_for_the_migration_and_left(tmp_path):
    """Review of #459: a legacy `hyperspace.preset` whole patch is a loadable
    patch, but its raw graph is not what runs; the tool says to migrate first."""
    t = _tool()
    from hyperspace.fx import FxState
    lib = tmp_path / "lib"
    (lib / "presets").mkdir(parents=True)
    src = ROOT / "tests" / "fixtures" / "presets" / "hands-glass-only.json"
    path = lib / "presets" / "hands-glass-only.json"
    path.write_bytes(src.read_bytes())
    c = t.plan(path, lib, set(FxState().files), tmp_path / "scratch")
    assert not c.changed and "older schema" in c.skipped and "migrate_library" in c.skipped
    assert path.read_bytes() == src.read_bytes()


