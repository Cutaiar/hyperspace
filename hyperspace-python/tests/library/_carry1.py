"""The faders fixture loaded through a scratch library."""

import shutil
from pathlib import Path

from hyperspace import apc40

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "desk-faders"
FADER = apc40.CC_FADER


def load_fixture(rig, name="faders.json"):
    lib = rig.loaded_patch.lib
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / name, lib.home / "loadable" / name)
    lib.loaded_patch.load("FADERS")
    rig.midi.poll()
    return lib
