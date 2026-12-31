"""Hyperspace — real-time 4D polytope visualizer.

A Python engine. ``hyperspace-web/hyperspace.html`` is the reference
implementation it was ported from: a test oracle, never run at runtime.
"""

import time as _time

__version__ = "0.1.0"
LAUNCHED = _time.perf_counter()   # when the package was first imported: the launch, for "first frame" timing
