"""The console entry point names its process Hyperspace before `main` runs."""

import subprocess
import sys

import pytest

# `run` with `main` stood in for: the name is set, then this prints and waits
NAMED = """
import sys, time
import hyperspace.app as app
app.macapp.enter = lambda kind: None   # this checks the name, not the bundle
app.main = lambda: (print("up", flush=True), time.sleep(60))
app.run()
"""


@pytest.mark.slow
@pytest.mark.skipif(sys.platform == "win32", reason="ps and pgrep are the POSIX tools")
def test_the_console_entry_point_names_its_process_hyperspace():
    p = subprocess.Popen([sys.executable, "-c", NAMED], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "up"
        comm = subprocess.run(["ps", "-o", "comm=", "-p", str(p.pid)],
                              capture_output=True, text=True, check=False).stdout.strip()
        assert comm == "Hyperspace"
        found = subprocess.run(["pgrep", "-x", "Hyperspace"], capture_output=True, text=True,
                               check=False)
        assert str(p.pid) in found.stdout.split()
    finally:
        p.kill()
        p.wait()
