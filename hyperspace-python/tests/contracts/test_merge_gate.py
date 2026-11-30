"""What tests.yml and the shared setup make the merge gate check."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import conftest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT.parent / ".github" / "workflows"
SETUP = ROOT.parent / ".github" / "actions" / "setup" / "action.yml"
RATCHET = "tests/contracts/test_type_ratchet.py::test_no_new_complaint_in_the_app"


def test_the_check_named_tests_is_green_only_when_every_job_succeeded():
    """A ruleset on main can require a check named `tests`: the one job that keeps that name
    must need every other job, run even when one fails, and fail unless all passed."""
    text = (WORKFLOWS / "tests.yml").read_text()
    jobs = re.findall(r"^  (\w+):$", text.split("\njobs:\n", 1)[1], re.MULTILINE)
    gate = text.split("\n  tests:\n", 1)[1]
    assert "    name: tests\n" in gate and "    if: always()\n" in gate
    assert re.search(r"needs: \[(.*)\]", gate)[1].split(", ") == [j for j in jobs if j != "tests"]
    for job in jobs:
        if job != "tests":
            assert f'test "${{{{ needs.{job}.result }}}}" = success' in gate, job


def test_every_shard_runs_and_the_ratchet_runs_once():
    text = (WORKFLOWS / "tests.yml").read_text()
    shards = int(re.search(r"^  SHARDS: (\d+)$", text, re.MULTILINE)[1])
    matrix = json.loads(re.search(r"^        shard: (\[[\d, ]+\])", text, re.MULTILINE)[1])
    assert matrix == list(range(shards))
    assert f"--deselect {RATCHET}" in text, "the shards would run pyright four more times"
    assert f"pytest -q -n0 -p no:cacheprovider {RATCHET}" in text, "nothing would run the ratchet"


_BLOCK = '''
import sys


class _Blocked:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("torch", "torchvision", "leap", "leapc_cffi"):
            raise ImportError(f"{name} is not installed on this sync")
        return None


sys.meta_path.insert(0, _Blocked())
for _name in [m for m in sys.modules if m.split(".")[0] in ("torch", "torchvision", "leap", "leapc_cffi")]:
    del sys.modules[_name]
'''


def test_the_fast_tier_collects_without_the_hands_and_dream_groups(tmp_path):
    text = (WORKFLOWS / "tests.yml").read_text()
    assert re.search(r"^  UV_NO_GROUP: hands dream$", text, re.MULTILINE)

    setup = SETUP.read_text()
    for lib in ("libportaudio2", "libgl-dev", "libgl1-mesa-dri", "libglx-mesa0", "glslang-tools"):
        assert lib in setup, lib
    ldconfig = setup.split("name: Linker cache", 1)[1].split("- uses:", 1)[0]
    assert "sudo ldconfig" in ldconfig
    assert setup.index("cache-apt-pkgs-action") < setup.index("name: Linker cache")

    # every module of the fast tier imports with torch and the Leap bindings missing:
    # only a file conftest keeps out of the fast tier may fail to collect
    (tmp_path / "blockhands.py").write_text(textwrap.dedent(_BLOCK))
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-n0", "-p", "no:cacheprovider",
         "-p", "blockhands", "--continue-on-collection-errors"],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(tmp_path)),
        capture_output=True, text=True, timeout=900, check=False)
    text = out.stdout + out.stderr
    assert re.search(r"\d+(/\d+)? tests? collected", text), text[-3000:]
    out_of_the_fast_tier = (conftest._GOLDEN_FILES | conftest._LIVE_FILES | conftest._SLOW_FILES)
    broken = set(re.findall(r"^ERROR (?:collecting )?(\S+?\.py)", text, re.MULTILINE))
    assert broken <= {f"tests/{f}" for f in out_of_the_fast_tier}, text[-3000:]
