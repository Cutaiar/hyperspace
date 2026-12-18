"""The repository's tools: the arguments they read, the library-writing tools' care, and the
vendored leapc build."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hyperspace import library, machinestore

from . import _3 as readme_copy

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ["ci_shard", "wait_green", "type_ratchet", "retaper_routes", "migrate_library",
         "move_library", "suite_audit", "tooltip_audit", "device_probe", "group_check"]

KINETIC = readme_copy.ROOT / "loadable" / "kinetic"
README = KINETIC / "README.md"
FILES = sorted(KINETIC.glob("*.json"))

SETUP = ROOT / "vendor" / "leapc-cffi" / "setup.py"


# ---------------------------------------------------------------- the arguments


def dests(tree: ast.Module) -> set[str]:
    out = {"func"}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_subparsers":
            out |= {k.value.value for k in n.keywords if k.arg == "dest"}
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_argument":
            dest = next((k.value for k in n.keywords if k.arg == "dest"), None)
            if isinstance(dest, ast.Constant):
                out.add(dest.value)
                continue
            flags = [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            long = [f for f in flags if f.startswith("--")] or flags
            if long:                # (a flag named at run time, `f"--{key}"`, says nothing here)
                out.add(long[0].lstrip("-").replace("-", "_"))
    return out


@pytest.mark.parametrize("name", TOOLS)
def test_every_maintenance_tool_reads_only_the_flags_it_declares(name):
    tree = ast.parse((ROOT / "tools" / f"{name}.py").read_text())
    declared = dests(tree)
    if declared == {"func"}:
        return                      # (no argparse here)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}   # (a dict called args)
    read = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and id(n) not in called
            and isinstance(n.value, ast.Name) and n.value.id == "args"}
    assert not read - declared, read - declared


def _meta_routes():
    spec = importlib.util.spec_from_file_location("meta_routes", ROOT / "tools" / "meta_routes.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["meta_routes"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_migrate_library_has_no_default_path(tmp_path, capsys):
    t = _meta_routes()
    with pytest.raises(SystemExit):
        t.main([])
    assert t.main([str(tmp_path / "none")]) == 2


# ---------------------------------------------------------------- migrate_library


def _migrate_library():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library", ROOT / "tools/migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "home"))
    return _migrate_library()


def test_migrate_library_force_by_an_ambiguous_stem_forces_nothing(tool):
    """A bare stem two folders hold forces only the loadable patch whose
    path it is — `--force trip` the top-level `trip.json`, never
    `party/trip.json` — and one no loadable patch's path is (`night` in
    `party/` and `club/`) forces none, said; `--force party/trip` forces that one."""
    r1, r2 = tool.Result("trip.json"), tool.Result("party/trip.json")
    stems = {"trip": 2}
    assert tool._forced(r1, {"trip"}, stems) and not tool._forced(r2, {"trip"}, stems)
    assert tool._forced(r2, {"party/trip"}, stems) and not tool._forced(r1, {"party/trip"}, stems)
    n1, n2 = tool.Result("party/night.json"), tool.Result("club/night.json")
    assert tool.stem_counts([n1, n2]) == {"night": 2}
    assert tool.ambiguous_forces([n1, n2], {"night"}, {"night": 2}) == ["night"]
    assert not tool._forced(n1, {"night"}, {"night": 2})
    assert tool._forced(n1, {"night"}, {"night": 1})                 # the only one: by stem


def test_migrate_library_knows_when_the_app_is_open_and_says_when_it_cant_tell(tool, monkeypatch):
    import subprocess

    def fails(*_a, **_k):
        raise OSError("no ps")
    monkeypatch.setattr(subprocess, "run", fails)
    is_open, words = tool.app_running()
    assert is_open is None and "can't tell" in words

    class Out:
        stdout = "  1 /usr/bin/uv run pytest\n  2 /x/.venv/bin/hyperspace --laptop\n"
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Out)
    assert tool.app_running()[0] is True

    class Named:
        stdout = "  1 /usr/bin/uv run pytest\n  2 Hyperspace\n"
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Named)
    assert tool.app_running()[0] is True

    class Quiet:
        stdout = "  1 /usr/bin/uv run pytest\n"
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Quiet)
    assert tool.app_running()[0] is False


# ---------------------------------------------------------------- copy_patches


def _jsons(root: Path) -> list[Path]:
    """Every JSON file under `root` but the store the run's home was given."""
    return sorted(p for p in root.rglob("*.json") if p.name != machinestore.FILE)


def _library(tmp_path: Path) -> tuple[Path, Path]:
    drive, machine = tmp_path / "drive", tmp_path / "machine"
    (drive / library.LOADABLE).mkdir(parents=True)
    return drive, machine


@pytest.mark.parametrize(
    ("where", "said"),
    [
        pytest.param(None, "no library path", id="no library set"),
        pytest.param(".", "home, never a library", id="the machine home"),
        pytest.param("Shared drives/Hyperspce", "is not there", id="a folder that is not there"),
    ],
)
def test_copying_the_readme_set_refuses_a_missing_or_wrong_library(tmp_path, where, said):
    machine = tmp_path / "machine"
    given = where if where in (None, ".") else tmp_path / where
    done = readme_copy.run(README, machine, given)
    assert done.returncode != 0
    assert said in done.stderr
    if where == ".":
        assert not (machine / library.LOADABLE).exists()
    if where not in (None, "."):
        assert not given.exists() and not given.parent.exists()
    assert not _jsons(tmp_path)


def test_a_copy_never_overwrites_a_patch_the_library_has(tmp_path):
    """Copied, edited and saved in the app, copied again: the edit stays."""
    drive, machine = _library(tmp_path)
    assert readme_copy.run(README, machine, drive).returncode == 0
    landed = drive / library.LOADABLE / "kinetic"
    edited = landed / FILES[0].name
    edited.write_text(edited.read_text().replace("}", ' , "edited": true}', 1))
    mine = edited.read_bytes()
    done = readme_copy.run(README, machine, drive)
    assert done.returncode == 0, done.stderr
    assert edited.read_bytes() == mine
    assert f"KEPT THEIRS {FILES[0].name}" in done.stdout
    assert f"{len(FILES) - 1} have, 1 KEPT THEIRS" in done.stdout
    for f in FILES[1:]:
        assert (landed / f.name).read_bytes() == f.read_bytes()


def test_the_band_presets_are_copied_where_the_library_lists_band_module_presets(tmp_path):
    """``copy_patches.py band``: the analyzer's presets into ``patches/band/``,
    listed and loaded by the library as the band group's."""
    drive, machine = _library(tmp_path)
    band = readme_copy.ROOT / "patches" / "band"
    done = readme_copy.run(band / "README.md", machine, drive)
    assert done.returncode == 0, done.stderr
    landed = drive / library.group_folder("band")
    files = sorted(band.glob("*.json"))
    assert len(files) == 11
    assert [f.read_bytes() for f in files] == [(landed / f.name).read_bytes() for f in files]
    assert len(library.Library(drive, machine=machine, period=0.0).list("band")) == 11
    assert not (drive / library.LOADABLE / "band").exists()


def test_a_spawnable_set_is_copied_loose_into_the_folder_the_library_spawns_from(tmp_path):
    """``copy_patches.py mosh``: each spawnable patch into ``<library>/patches/``
    itself, one level, where the library lists the patches GRAPH spawns."""
    drive, machine = _library(tmp_path)
    mosh = readme_copy.ROOT / "spawnable" / "mosh"
    done = readme_copy.run(mosh / "README.md", machine, drive)
    assert done.returncode == 0, done.stderr
    files = sorted(mosh.glob("*.json"))
    assert files
    landed = drive / library.PATCHES
    assert [f.read_bytes() for f in files] == [(landed / f.name).read_bytes() for f in files]
    listed = library.Library(drive, machine=machine, period=0.0).list(library.PATCHES)
    assert sorted(listed) == sorted(json.loads(f.read_text())["name"] for f in files)
    assert not (landed / "mosh").exists() and not (drive / library.LOADABLE / "mosh").exists()


# ---------------------------------------------------------------- the leapc build


@pytest.fixture(scope="module")
def setup_py():
    pytest.importorskip("setuptools")  # setup.py imports it
    spec = importlib.util.spec_from_file_location("leapc_cffi_setup", SETUP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def _no_override(monkeypatch):
    monkeypatch.delenv("LEAPC_LIB_OVERRIDE", raising=False)


def _touch(directory: Path, *names: str) -> None:
    for name in names:
        (directory / name).write_bytes(b"")


@pytest.mark.parametrize(
    ("files", "override", "want"),
    [
        pytest.param(["libLeapC.6.dylib", "libLeapC.dylib"], None, "libLeapC.6.dylib",
                     id="the versioned library"),
        pytest.param(["libLeapC.5.dylib", "libLeapC.6.dylib", "libLeapC.10.dylib"], None,
                     "libLeapC.10.dylib", id="the highest version"),
        pytest.param(["libLeapC.6.dylib"], "custom/libLeapC.5.dylib", None, id="the override"),
        pytest.param(["libLeapC.6.dylib"], None, "symlink", id="a symlink staged as its real name"),
    ],
)
def test_the_leapc_build_picks_the_library_the_environment_has(setup_py, tmp_path, monkeypatch,
                                                               files, override, want):
    _touch(tmp_path, *files)
    if want == "symlink":
        # Hand Tracking 6.2: libLeapC.dylib -> libLeapC.6.dylib, whose install name
        # (@rpath/libLeapC.6.dylib) is what the compiled module asks for
        (tmp_path / "libLeapC.dylib").symlink_to("libLeapC.6.dylib")
        staged = setup_py.staged_library_name(str(tmp_path / "libLeapC.dylib"), "Darwin")
        assert staged == "libLeapC.6.dylib"
        assert setup_py.staged_library_name(str(tmp_path / "libLeapC.6.dylib"), "Darwin") == (
            "libLeapC.6.dylib"
        )
    elif override is None:
        found = setup_py.find_leapc_library(str(tmp_path), "Darwin")
        assert Path(found).name == want
    else:
        elsewhere = tmp_path / Path(override).parent
        elsewhere.mkdir()
        _touch(elsewhere, Path(override).name)
        monkeypatch.setenv("LEAPC_LIB_OVERRIDE", str(tmp_path / override))
        assert setup_py.find_leapc_library(str(tmp_path), "Darwin") == str(tmp_path / override)


def test_the_leapc_build_says_what_is_missing(setup_py, tmp_path, monkeypatch):
    _touch(tmp_path, "libLeapC.6.dylib")
    monkeypatch.setenv("LEAPC_LIB_OVERRIDE", str(tmp_path / "nope.dylib"))
    with pytest.raises(setup_py.LeapCNotFoundError, match="LEAPC_LIB_OVERRIDE"):
        setup_py.find_leapc_library(str(tmp_path), "Darwin")
    monkeypatch.delenv("LEAPC_LIB_OVERRIDE")

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(setup_py.LeapCNotFoundError) as caught:
        setup_py.find_leapc_library(str(empty), "Darwin")
    message = str(caught.value)
    assert str(empty) in message
    assert "libLeapC.<N>.dylib" in message and "libLeapC.dylib" in message
    for var in ("LEAPSDK_INSTALL_LOCATION", "LEAPC_LIB_OVERRIDE"):
        assert var in message


def test_the_leapc_cleanup_removes_stale_builds_and_keeps_the_init(setup_py, tmp_path, monkeypatch):
    # A stale in-tree build/ would keep cffi from relinking after an upgrade
    here = tmp_path / "pkg"
    resource = here / "src" / "leapc_cffi"
    stale_build = here / "build" / "lib" / "leapc_cffi"
    resource.mkdir(parents=True)
    stale_build.mkdir(parents=True)
    _touch(stale_build, "libLeapC.6.dylib", "_leapc_cffi.abi3.so")
    _touch(resource, "__init__.py", "libLeapC.6.dylib")
    monkeypatch.setattr(setup_py, "_HERE", str(here))
    monkeypatch.setattr(setup_py, "_RESOURCE_DIRECTORY", str(resource))
    setup_py._remove_staged_libraries()
    assert not (here / "build").exists()
    assert sorted(p.name for p in resource.iterdir()) == ["__init__.py"]
