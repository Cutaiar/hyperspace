"""Cloud-node test helper: a device registry over a scratch home holding one
recorded cloud."""

import shutil
from pathlib import Path

from hyperspace import devices

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "clouds" / "knot.npz"


def registry(home: Path, file: str = "clouds/knot.npz", copy: bool = True,
             role: str = "scan") -> devices.DeviceRegistry:
    """A device registry over a scratch home whose config lists one
    recorded cloud (the fixture copied into the home, as the owner would)."""
    if copy:
        (home / "clouds").mkdir(parents=True, exist_ok=True)
        shutil.copy(FIXTURE, home / "clouds" / "knot.npz")
    reg = devices.DeviceRegistry([{"role": role, "kind": "cloud", "file": file}],
                                 devices.Context(home=home), clock=lambda: 0.0)
    reg.open_all()
    return reg
