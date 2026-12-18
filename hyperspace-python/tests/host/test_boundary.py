"""What importing and launching the app opens: the gated adapters, the cold modules' imports and the config's device readings."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.analyzer import engine
from support.app_boundary import _boom

from hyperspace import app, config, devices, displays, placement
from hyperspace import gamepad as gp
from hyperspace.control import Control
from hyperspace.params import build_registry
from hyperspace.render import ViewState

IMPORT_SCRIPT = """
import sys
import hyperspace.app
gated = ("leap", "torch", "pythonosc",
         "av", "pillow_heif", "syphon", "cyndilib", "AVFoundation",
         "Vision", "Vision._Vision", "CoreML", "torchvision", "hyperspace.hands.device",
         "zmq", "hyperspace.surface.wire.server", "hyperspace.surface.wire.client",
         "websockets", "hyperspace.browser", "hyperspace.browser.bridge")
# a gated module of ours, and any split of it: midi.py, midi_x.py, midi/x.py. Not
# hands: importing app imports that package on purpose, and only its device is gated
ours = ("midi", "bridge", "dream", "osc", "segment")

found = [m for m in gated if m in sys.modules]
for m in sys.modules:
    name = m.removeprefix("hyperspace.")
    if m.startswith("hyperspace.") and name.split(".")[0].split("_")[0] in ours:
        found.append(m)
print(sorted(found), "hyperspace.hands" in sys.modules)
"""


@pytest.mark.slow
def test_importing_app_leaves_every_gated_adapter_unimported():
    """`hyperspace.devices` is the only importer of the optional adapters
    and imports each one lazily, inside its device's `open` —
    so importing `app` pulls in none of them, nor torch, nor the Ultraleap
    SDK, nor the OSC library (`osc.py` and `pythonosc` are gated the
    same way). The hands *package* is the one exception,
    on purpose: its settings register and its page draws whether or not
    the tracker is on (`_hand_settings`, `ui.py`), and `hands/core.py`
    imports `leap` only inside `LeapSource`. Nor the segment
    worker (`segment.py`, imported by the renderer on a segment's first
    need), Apple Vision through pyobjc, or torchvision — each imported
    inside the worker's first job. Nor the control API's server and
    client (`surface.wire`), read when the registry reads its kinds, nor
    ZeroMQ, imported when a `control` entry opens. Nor the browser bridge or
    `websockets`, which run in a process of their own. In a subprocess, because this
    test session has long since imported them all itself."""
    out = subprocess.run([sys.executable, "-c", IMPORT_SCRIPT], capture_output=True, text=True,
                         check=False, cwd=str(Path(__file__).parents[2]), timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[] True"


def _registry():
    audio, _ = engine()
    return build_registry(ViewState(), Control(audio), audio)


def _entries(**enabled: bool) -> list[dict]:
    """Today's four devices as checked entries, each gate as given."""
    roles = {"midi": "apc40", "gamepad": "pad", "hands": "leap", "bridge": "bridge"}
    return [{"role": roles[k], "kind": k, "enabled": on} for k, on in enabled.items()]


def test_a_shut_gate_opens_nothing(monkeypatch):
    """A `[[devices]]` entry with `enabled = false` is listed as `off`:
    its device is never opened, so its adapter module is never imported."""
    for cls in (devices.MidiDevice, devices.PadDevice, devices.HandsDevice,
                devices.BridgeDevice):
        monkeypatch.setattr(cls, "open", _boom)
    reg = devices.DeviceRegistry(_entries(midi=False, gamepad=False, hands=False, bridge=False),
                                 devices.Context(reg=_registry()))
    reg.open_all()
    assert [d.status for d in reg] == ["off"] * 4
    assert [d.role for d in reg] == ["apc40", "pad", "leap", "bridge"]
    for kind in ("midi", "gamepad", "hands", "bridge"):
        assert reg.adapter(kind) is None
    # the config gives the same list from the old tables, every gate shut
    cfg = {"devices": _entries(midi=False, gamepad=False, hands=False, bridge=False)}
    assert all(not e["enabled"] for e in config.devices(cfg))
    # a hands entry with no hands setup is an error, not a crash
    r2 = devices.DeviceRegistry(_entries(hands=True), devices.Context(hand_settings=None))
    monkeypatch.undo()
    r2.open_all()
    assert r2.get("leap").status.startswith("error: RuntimeError: no hands setup")
    # the dream worker is not a device: its gate is app's, as before
    assert app._open_dream({"dream": {"enabled": False}}) == (None, "")
    assert app._open_dream({}) == (None, "")            # off by default


def test_a_broken_adapter_is_a_note_not_a_crash(monkeypatch, capsys):
    """A device whose adapter fails to build is `error: …` on its line, no
    adapter, and says why once on stderr and in the config notes — the
    show goes on without it (and the registry tries again on the Ports
    schedule, tests/devices/test_one_device_fails_alone.py)."""
    import hyperspace.bridge
    import hyperspace.hands
    import hyperspace.midi

    reg = _registry()
    monkeypatch.setattr(hyperspace.midi, "MidiIO", _boom)
    monkeypatch.setattr(hyperspace.bridge, "Bridge", _boom)
    monkeypatch.setattr(hyperspace.hands, "HandsIO", _boom)
    monkeypatch.setitem(sys.modules, "hyperspace.dream", SimpleNamespace(DreamWorker=_boom))
    notes: list[str] = []
    rig = devices.DeviceRegistry(_entries(midi=True, bridge=True, hands=True),
                                 devices.Context(reg=reg, hand_settings=SimpleNamespace(),
                                                 notes=notes))
    rig.open_all()
    assert [d.status for d in rig] == ["error: RuntimeError: boom"] * 3
    assert all(rig.adapter(k) is None for k in ("midi", "bridge", "hands"))
    assert notes == ["midi: boom", "bridge: boom", "hands: boom"]
    assert app._open_dream({"dream": {"enabled": True}}) == (
        None, "dream worker off: RuntimeError: boom")
    # torch missing (no `dream` extra): dream.py's own `import torch`
    # fails, and the reason names the fix
    import hyperspace
    monkeypatch.delitem(sys.modules, "hyperspace.dream")
    monkeypatch.delattr(hyperspace, "dream", raising=False)
    monkeypatch.setitem(sys.modules, "torch", None)
    off, why = app._open_dream({"dream": {"enabled": True}})
    assert off is None
    assert why == ("dream worker off: torch is not installed — run `uv sync`, "
                   "then launch with `uv run hyperspace`")
    err = capsys.readouterr().err
    for line in ("midi: boom", "bridge: boom", "hands: boom", "dream: boom"):
        assert line in err


def test_placement_imports_nothing_from_the_package_but_the_machine_store():
    """No GL, no imgui, nothing from hyperspace but the store its places are kept in, a
    leaf of the standard library alone: glfw is passed in (the rule
    tests/modulators/test_boundary.py holds for the clock and the LFOs)."""
    tree = ast.parse(Path(placement.__file__).read_text())
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            if n.level:
                assert (n.module, [a.name for a in n.names]) == (None, ["machinestore"]), (
                    f"placement.py imports from the package: {'.' * n.level}{n.module}")
                continue
            mods = [n.module or ""]
        elif isinstance(n, ast.Import):
            mods = [a.name for a in n.names]
        else:
            continue
        for mod in mods:
            root = mod.split(".")[0]
            assert root not in {"hyperspace", "glfw", "moderngl", "imgui_bundle"}, mod


def test_displays_is_imported_by_no_loadable_or_library_module():
    """Two layers: the patch's modules don't import it, nor does the library."""
    pkg = Path(displays.__file__).parent
    for name in ("library", "loadable", "patches", "graph", "render"):
        src = (pkg / f"{name}.py").read_text()
        assert "import displays" not in src and "from .displays" not in src, name


def test_the_dial_readings_come_from_the_first_enabled_gamepad():
    """The first enabled gamepad entry's `dial_left` / `dial_right` ([[devices]]) are the
    launch readings; a value that is no reading leaves the default."""
    entry = {"role": "pad", "kind": "gamepad", **config._kind_defaults("gamepad"),
             "dial_left": "blend", "dial_right": "nonsense"}
    assert app._dial_launch({"devices": [entry]}) == {"L": "blend", "R": "blend"}
    assert app._dial_launch({}) == gp.DIAL_DEFAULT
    assert config._kind_defaults("gamepad")["dial_left"] == "petal"

    pad = {"role": "pad", "kind": "gamepad", **config._kind_defaults("gamepad")}
    off = {**pad, "role": "off", "enabled": False, "dial_left": "blend"}
    cfg = {"devices": [off, pad]}
    assert app._dial_launch(cfg) == gp.DIAL_DEFAULT and not cfg.get("notes")
    cfg = {"devices": [pad, {**pad, "role": "p2", "dial_left": "blend"}]}
    assert app._dial_launch(cfg) == gp.DIAL_DEFAULT
    assert "p2" in cfg["notes"][0] and "first enabled pad only" in cfg["notes"][0]
