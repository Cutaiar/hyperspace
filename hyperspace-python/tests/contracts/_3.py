"""Helpers for the tools tests: running a patch set's README copy command."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from hyperspace import machinestore

ROOT = Path(__file__).resolve().parents[2]      # hyperspace-python/, where the README runs
UV_PYTHON = "uv run python"


def command(readme: Path) -> str:
    """The README's one ```bash block, with `uv run python` as this interpreter."""
    blocks = re.findall(r"```bash\n(.*?)```", readme.read_text(), re.DOTALL)
    assert len(blocks) == 1, f"{readme}: one bash block, got {len(blocks)}"
    assert blocks[0].count(UV_PYTHON) == 1, blocks[0]
    return blocks[0].replace(UV_PYTHON, shlex.quote(sys.executable))


def run(readme: Path, machine: Path, library_path: Path | str | None) -> subprocess.CompletedProcess:
    """Run the README's command with `machine` as `~/Hyperspace`, whose
    store names `library_path` (None: no library path)."""
    machine.mkdir(parents=True, exist_ok=True)
    machinestore.write(machine, machinestore.LIBRARY,
                       {"path": "" if library_path is None else str(library_path)})
    env = {**os.environ, "HYPERSPACE_HOME": str(machine)}
    return subprocess.run(["bash", "-c", command(readme)], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120, check=False)
