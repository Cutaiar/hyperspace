"""`hyperspace.panelmain` with its window unshown: the panel the suite's engine
supervises, so a run takes no focus."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panel_harness import hide_windows

from hyperspace import panelmain

if __name__ == "__main__":
    hide_windows()
    panelmain.run()
