"""tools/app_driver.py's script for another computer: the real app on one side, and on the other
`hyperspace sources` with a home of its own and an APC40 that is a folder (`tests/support/midi_files.py`).

Pairs the two with SYSTEM's own button and the code it shows, plays a knob and a button of the desk
over there, ends the other side and starts it again, then forgets it. Run from `hyperspace-python/`:

    uv run python tools/app_driver.py tools/drive_computers.py --out <scratch>/run --every 4

Each step's words go to stderr, and a step that does not do what it should stops the run. It takes
the ports an engine is heard at (`computers.PORT`): not beside one that has a computer paired.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from hyperspace.ui import PAGE_KEYS

ROOT = Path(__file__).resolve().parents[1]
DESK = "Akai APC40"


def say(*a):
    print("computers:", *a, file=sys.stderr, flush=True)


# ---- the engine's side ----

def roles(e):
    """Each device here now, and its status."""
    return {d.role: d.status for d in e.host.devices.devices}


def heard(e, role):
    """The last thing the device `role` heard."""
    return str(next((d.last for d in e.host.devices.devices if d.role == role), ""))


# ---- the other computer ----

class Studio:
    def __init__(self, home: Path):
        self.home = home
        self.midi = home / "midi" / DESK
        self.midi.mkdir(parents=True)
        (self.midi / "in").touch()
        (self.midi / "out").touch()
        self.env = {**os.environ, "HYPERSPACE_HOME": str(home / "home"), "HYPERSPACE_ENGINE": str(home / "engine"),
                    "MIDO_BACKEND": "support.midi_files", "FAKE_MIDI": str(home / "midi"),
                    "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "tests")))}

    def start(self, *words: str) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-c", "from hyperspace.cli import run; run()", "sources", *words],
                                cwd=ROOT, env=self.env)

    def play(self, hexes: str) -> None:
        with (self.midi / "in").open("a") as f:
            f.write(hexes + "\n")


def _until(fn, what: str, s: float = 20.0):
    """Frames go by until `fn` says so; the seconds it took."""
    t0 = time.monotonic()
    while not fn():
        if time.monotonic() - t0 > s:
            raise AssertionError(f"never: {what}")
        yield
    say(f"{what} ({time.monotonic() - t0:.1f} s)")


def _engine_until(h, fn, args, want, what, s: float = 20.0):
    t0 = time.monotonic()
    while not want(got := (yield from h.engine(fn, *args))):
        if time.monotonic() - t0 > s:
            raise AssertionError(f"never: {what}; {got}")
        for _ in range(6):
            yield
    say(f"{what} ({time.monotonic() - t0:.1f} s): {got}")


def _stay(d, n=40):
    yield from d.park()
    for _ in range(n):
        yield


def script(d, panel, h):
    studio = Studio(Path(tempfile.mkdtemp(prefix="hs-studio-")))
    running = None

    def read():
        return (panel._status() or {}).get("computers") or {}
    try:
        panel.go_page(PAGE_KEYS.index("system"))
        yield from _until(lambda: "computers.pair" in d.rects, "SYSTEM offers to pair")
        yield from d.reveal("computers.pair")
        yield from _stay(d)
        yield from d.click("computers.pair")
        yield from _until(lambda: read().get("code"), "a code is shown")
        yield from _stay(d)
        pairing = studio.start("pair", "127.0.0.1", read()["code"])
        yield from _until(lambda: pairing.poll() is not None, "the other computer has typed it")
        assert pairing.returncode == 0
        yield from _until(lambda: read().get("paired"), "it is paired")
        yield from _stay(d)
        running = studio.start("run")
        yield from _until(lambda: read()["paired"][0]["sources"], "its desk is here")
        yield from _engine_until(h, "roles", (), lambda r: r.get("apc40") == "connected", "the desk is a device")
        yield from _until(lambda: len((studio.midi / "out").read_text().splitlines()) > 100, "its lights are lit over there")
        studio.play("B0 07 40")
        yield from _engine_until(h, "heard", ("apc40",), lambda s: "7" in s, "a fader of it is heard")
        yield from _stay(d, 60)
        for p in (running,):
            p.send_signal(2)
        yield from _until(lambda: running.poll() is not None, "the other side ended")
        yield from _until(lambda: not read()["paired"][0]["sources"], "and is away")
        yield from _stay(d)
        running = studio.start("run")
        yield from _until(lambda: read()["paired"][0]["sources"], "it is back by itself")
        name = read()["paired"][0]["name"]
        yield from d.click(f"computers.forget.{name}")
        yield from _until(lambda: f"computers.sure.{name}" in d.rects, "Forget asks first")
        yield from _stay(d, 20)
        yield from d.click(f"computers.sure.{name}")
        yield from _until(lambda: not read()["paired"], "it is forgotten")
        yield from _engine_until(h, "roles", (), lambda r: r.get("apc40") == "lost", "and its desk with it")
        yield from _stay(d)
    finally:
        if running is not None and running.poll() is None:
            running.send_signal(2)
            running.wait(10)
