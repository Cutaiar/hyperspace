"""The import walls ARCHITECTURE names."""

import subprocess
import sys


def test_the_leaves_import_nothing_and_params_no_adapter():
    code = (
        "import sys\n"
        "import hyperspace.tapers, hyperspace.writes\n"
        "own = sorted(m for m in sys.modules if m.startswith('hyperspace.')\n"
        "             and m not in ('hyperspace.tapers', 'hyperspace.writes'))\n"
        "print('LEAVES', own)\n"
        "import hyperspace.params\n"
        "bad = [m for m in sys.modules if m in ('hyperspace.midi', 'hyperspace.bridge',\n"
        "                                       'hyperspace.dream')\n"
        "       or m.startswith(('hyperspace.midi.', 'hyperspace.bridge.', 'hyperspace.dream.'))]\n"
        "print('ADAPTERS', bad)\n"
        "import hyperspace.control, hyperspace.library, hyperspace.bands, hyperspace.render\n"
        "midi = [m for m in sys.modules\n"
        "        if m == 'hyperspace.midi' or m.startswith('hyperspace.midi.')]\n"
        "print('CORE_MIDI', midi)\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True).stdout
    assert "LEAVES []" in out
    assert "ADAPTERS []" in out
    assert "CORE_MIDI []" in out
