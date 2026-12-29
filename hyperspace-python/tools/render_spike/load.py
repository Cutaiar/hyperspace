"""What runs beside the frame: each load by name, started in the arm's own process."""

from __future__ import annotations

import ctypes
import multiprocessing as mp
import threading
import time

HOGS = 1                   # busy loops, as threads or as processes
WORK_S, WORK_EVERY = 0.008, 1 / 30    # a worker's Python for each camera frame
HOLD_S, HOLD_EVERY = 0.060, 0.5    # a C call that keeps the GIL, as a native import does
STALL_S, STALL_EVERY = 0.012, 0.5  # Python on the frame's own thread, as a graph rebuilt
CROWD = 8                  # busy processes: more than the machine has cores
LOADS = ("idle", "worker", "hog", "hogprocs", "hold", "stall", "crowd")


def spin() -> None:
    x = 0
    while True:
        x = (x * 31 + 7) % 1_000_003


def _worker() -> None:
    while True:
        end = time.thread_time() + WORK_S
        while time.thread_time() < end:
            sum(range(200))
        time.sleep(WORK_EVERY - WORK_S)


def _hold() -> None:
    usleep = ctypes.PyDLL(None).usleep      # PyDLL: the GIL is kept through the call
    while True:
        time.sleep(HOLD_EVERY)
        usleep(int(HOLD_S * 1e6))


class Load:
    def __init__(self, name: str):
        self.name, self.procs, self.next = name, [], time.monotonic() + STALL_EVERY
        for target in {"hog": [spin] * HOGS, "worker": [_worker], "hold": [_hold]}.get(name, ()):
            threading.Thread(target=target, daemon=True).start()
        for _ in range({"hogprocs": HOGS, "crowd": CROWD}.get(name, 0)):
            p = mp.get_context("spawn").Process(target=spin, daemon=True)
            p.start()
            self.procs.append(p)

    def frame(self) -> None:
        """The frame's own share: the stall, when it is due."""
        now = time.monotonic()
        if self.name == "stall" and now >= self.next:
            self.next = now + STALL_EVERY
            end = time.perf_counter() + STALL_S
            while time.perf_counter() < end:
                pass

    def stop(self) -> None:
        for p in self.procs:
            p.terminate()
