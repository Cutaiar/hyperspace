"""The repository's nest patches (`loadable/nest/`) open on a fresh library:
every node and value the file names lands."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from hyperspace import headless, library

PATCHES = Path(__file__).resolve().parents[2] / "loadable" / "nest"
NAMES = sorted(p.stem for p in PATCHES.glob("*.json"))


def test_the_set_is_the_five_its_readme_lists():
    readme = (PATCHES / "README.md").read_text()
    assert len(NAMES) == 5
    for name in NAMES:
        assert f"`nest/{name}`" in readme


@pytest.mark.parametrize("name", NAMES)
def test_a_nest_patch_opens_with_no_note(tmp_path, name):
    patch = PATCHES / f"{name}.json"
    doc = json.loads(patch.read_text())
    folder = tmp_path / library.LOADABLE / "nest"
    folder.mkdir(parents=True)
    shutil.copy(patch, folder / patch.name)
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load(f"nest/{name}") == []
    assert not app.lib.warning
    for pid, value in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(value), pid
