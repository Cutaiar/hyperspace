"""Row 394: tools/migrate_library.py — a library's loadable patches rewritten as
the newest schema (plan 44 D3: `hyperspace.preset/10`) once, through the
app's own load and save, a picture check on the golden rig deciding what
is written.

Every test runs on a scratch library under tmp_path, the machine home
(`HYPERSPACE_HOME`, the backup's place) the conftest's tmp one."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "presets"


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


def _tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def same_picture(path, *, library=None, show=None):
    """A stand-in for the golden rig: every file draws one picture."""
    return ["x"] * 8, []


def test_the_clouds_are_the_checked_list_and_an_empty_list_is_the_list(tmp_path):
    """As the app reads it (`config.listed_devices`): a role trimmed, a duplicate dropped;
    a list that reads, even empty, is the list — the config's seed is not read then."""
    tool = _tool()
    lib, home = tmp_path / "lib", tmp_path / "home"
    lib.mkdir()
    home.mkdir()
    (home / "config.toml").write_text('[[devices]]\nrole = "seed"\nkind = "cloud"\nfile = "x.npz"\n')
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": []}))
    assert tool.cloud_roles_of(lib, home) == ()
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": [
        {"role": " scan ", "kind": "cloud", "file": "x.npz"},
        {"role": "scan", "kind": "cloud", "file": "y.npz"}]}))
    assert tool.cloud_roles_of(lib, home) == ("scan",)
    (lib / "devices.json").write_text("{ not json")
    assert tool.cloud_roles_of(lib, home) == ("seed",)
