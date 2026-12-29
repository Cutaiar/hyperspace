"""The import walls ARCHITECTURE names."""

import subprocess
import sys
from pathlib import Path

import hyperspace

# the package under test, not whichever one the interpreter has installed
ROOT = str(Path(hyperspace.__file__).resolve().parents[1])


def _run(code: str) -> str:
    code = f"import sys\nsys.path.insert(0, {ROOT!r})\n" + code
    return subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, check=True).stdout


def test_the_leaves_import_nothing_and_params_no_adapter():
    out = _run(
        "import sys\n"
        "before = set(sys.modules)\n"
        "import hyperspace.tapers, hyperspace.writes\n"
        "new = {m for m in set(sys.modules) - before if m.startswith('hyperspace.')}\n"
        "print(sorted(new - {'hyperspace.tapers', 'hyperspace.writes'}))\n")
    assert out.strip() == "[]"
    out = _run(
        "import sys\n"
        "import hyperspace.params\n"
        "print([m for m in ('hyperspace.midi', 'hyperspace.bridge', 'hyperspace.dream')"
        " if m in sys.modules])\n"
        "import hyperspace.control, hyperspace.library, hyperspace.bands, hyperspace.render\n"
        "print('hyperspace.midi' in sys.modules)\n")
    assert out.split() == ["[]", "False"]
