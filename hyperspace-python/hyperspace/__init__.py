"""Hyperspace — real-time 4D polytope visualizer.

Python engine specified in docs/BLUEPRINT.md; behaviour ported from the
reference implementation in hyperspace.html, which never runs at runtime.
"""

import time as _time

__version__ = "0.1.0"
LAUNCHED = _time.perf_counter()   # when the package was first imported: the launch, for "first frame" timing
